"""Import-Crawler für die kuratierten Markdown-Dateien unter `kuratiert/` (Issue D-21).

Kein Scraping: die Quelle ist das lokale Dateisystem, der Fachbereich pflegt die Dateien.
Damit ist dies der erste Crawler vom Typ `datei`.

Grundsatz aus `kuratiert/FORMAT.md`: **Die Markdown-Datei ist die Quelle, die Datenbank wird
daraus abgeleitet — nie in beide Richtungen pflegen.** Der Import überschreibt darum bei jedem
Lauf, was in der DB steht, und nicht umgekehrt.

Zwei Eigenheiten gegenüber den Web-Crawlern:

  * **Master + Teile.** Der Normalfall ist eine Datei je Programm. Im Ausnahmefall liegt ein
    Ordner mit `_master.md` (wird selbst kein Datensatz) und je Teil eine Datei. Die Teile erben
    Frontmatter und Abschnitte des Masters und überschreiben nur, was abweicht.
  * **Eigener Schreibweg.** `crawler/db_writer.py` kennt weder `manuell_gepflegt` noch
    `ersetzt_durch`, Eigenanteil oder Antragsstatus — der Import benutzt daher
    `crawler/kuratiert_writer.py` (Haken `BaseCrawler.write`).

Dateien mit Fehlern werden **nicht** importiert, sondern am Ende gemeldet. Eine halb
übernommene kuratierte Datei wäre schlimmer als eine fehlende: das Matching filtert hart über
`zielgruppen`, und ein stillschweigend verworfener Taxonomiewert fällt niemandem auf.
"""
import hashlib
import logging
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any

import yaml

from crawler.base import BaseCrawler, QuelleInfo, RawRecord
from utils.taxonomie import (
    ANTRAGSBERECHTIGTE_SET,
    FOERDERARTEN_SET,
    REGIONEN_SET,
    THEMENFELDER_SET,
    ZIELGRUPPEN_DEMOGRAFIE,
)

log = logging.getLogger(__name__)

QUELLE = QuelleInfo(
    name="Kuratiert (Fachbereich)",
    url="file:///kuratiert",
    typ="datei",
)

_ZIELGRUPPEN_DEMOGRAFIE_SET = frozenset(ZIELGRUPPEN_DEMOGRAFIE)
_ANTRAGSSTATUS = frozenset(("offen", "geschlossen", "unbekannt"))
_ANTRAGSMODUS = frozenset(("laufend", "stichtag", "call", "nominierung"))
_DATUM = re.compile(r"\d{4}-\d{2}-\d{2}")

# Dateien, die nie ein Datensatz werden: Formatbeschreibung und Arbeitsliste.
_KEINE_DATENSAETZE = {"FORMAT.md", "_INDEX.md"}

# Frontmatter-Schlüssel, die in den typisierten DB-Spalten landen und darum NICHT
# zusätzlich in `begleitdokumente` gehören.
_SPALTEN_FELDER = {
    "titel", "foerdergeber", "quellen_url", "region", "themenfelder", "foerderarten",
    "zielgruppen", "betrag_min", "betrag_max", "frist", "antragsstatus",
    "eigenanteil_erforderlich", "eigenanteil_quote_prozent", "schema", "kategorie",
    "geprueft_von", "geprueft_am",
}


@dataclass
class _Datei:
    """Eine gelesene Markdown-Datei: Frontmatter, Abschnitte, Rohtext-Hash."""

    pfad: Path
    frontmatter: dict[str, Any]
    abschnitte: dict[str, str]
    datei_hash: str

    @property
    def rolle(self) -> str:
        return str(self.frontmatter.get("rolle") or "datensatz")


@dataclass
class _Befund:
    """Sammelt Fehler und Hinweise einer Datei."""

    datei: str
    fehler: list[str] = field(default_factory=list)
    hinweise: list[str] = field(default_factory=list)


def _lies_datei(pfad: Path) -> _Datei:
    """Zerlegt eine Markdown-Datei in YAML-Frontmatter und `## `-Abschnitte."""
    roh = pfad.read_text(encoding="utf-8")
    datei_hash = hashlib.sha256(roh.encode("utf-8")).hexdigest()

    if not roh.startswith("---"):
        raise ValueError("kein YAML-Frontmatter (Datei beginnt nicht mit ---)")
    _, kopf, koerper = roh.split("---", 2)

    frontmatter = yaml.safe_load(kopf) or {}
    if not isinstance(frontmatter, dict):
        raise ValueError("Frontmatter ist kein YAML-Mapping")

    abschnitte: dict[str, str] = {}
    titel: str | None = None
    zeilen: list[str] = []
    for zeile in koerper.splitlines():
        if zeile.startswith("## "):
            if titel is not None:
                abschnitte[titel] = "\n".join(zeilen).strip()
            titel = zeile[3:].strip()
            zeilen = []
        elif titel is not None:
            zeilen.append(zeile)
    if titel is not None:
        abschnitte[titel] = "\n".join(zeilen).strip()

    return _Datei(pfad=pfad, frontmatter=frontmatter, abschnitte=abschnitte, datei_hash=datei_hash)


def _erbe(master: _Datei | None, teil: _Datei) -> _Datei:
    """Master-Werte als Vorgabe, Teil-Werte gewinnen (FORMAT.md, Ausnahmefall Master + Teile).

    Verschachtelte Mappings werden feldweise gemischt: ein Teil, der unter `zielgruppen` nur
    die Demografie abweichend führt, erbt die Antragsberechtigten weiter aus dem Master.
    """
    if master is None:
        return teil
    frontmatter = {**master.frontmatter, **teil.frontmatter}
    for schluessel, master_wert in master.frontmatter.items():
        teil_wert = teil.frontmatter.get(schluessel)
        if isinstance(master_wert, dict) and isinstance(teil_wert, dict):
            frontmatter[schluessel] = {**master_wert, **teil_wert}
    return _Datei(
        pfad=teil.pfad,
        frontmatter=frontmatter,
        abschnitte={**master.abschnitte, **teil.abschnitte},
        # Der Hash trägt beide Dateien: eine Änderung im Master muss den Teil neu schreiben.
        datei_hash=hashlib.sha256((master.datei_hash + teil.datei_hash).encode()).hexdigest(),
    )


def _pruefe_taxonomie(werte: Any, erlaubt: frozenset[str], feld: str, befund: _Befund) -> list[str]:
    """Nimmt nur kanonische Werte an — unbekannte sind ein Fehler, keine stille Korrektur."""
    if werte is None:
        return []
    if not isinstance(werte, list):
        befund.fehler.append(f"{feld}: keine Liste")
        return []
    unbekannt = [w for w in werte if w not in erlaubt]
    if unbekannt:
        befund.fehler.append(f"{feld}: nicht in der Taxonomie: {unbekannt}")
    return [str(w) for w in werte]


def _json_tauglich(wert: Any) -> Any:
    """Macht YAML-Werte JSONB-fähig: unquotierte Daten kommen als `date` aus dem Parser."""
    if isinstance(wert, dict):
        return {str(k): _json_tauglich(v) for k, v in wert.items()}
    if isinstance(wert, list):
        return [_json_tauglich(v) for v in wert]
    if isinstance(wert, (date, datetime)):
        return wert.isoformat()
    if isinstance(wert, (str, int, float, bool)) or wert is None:
        return wert
    return str(wert)


def _als_datum(wert: Any) -> date | None:
    """YAML liefert `frist: 2026-09-30` als date, `frist: "2026-09-30"` als str — beides gilt."""
    if isinstance(wert, datetime):
        return wert.date()
    if isinstance(wert, date):
        return wert
    if isinstance(wert, str):
        try:
            return date.fromisoformat(wert.strip())
        except ValueError:
            return None
    return None


def _zuletzt_geprueft(fm: dict[str, Any]) -> date | None:
    """`geprueft_am` des Fachbereichs, sonst das Kurationsdatum aus `kuratiert_von`.

    Der Fachbereich hat den SAB-Bestand noch nicht gegengeprüft; der Nutzer nimmt den
    Kurationsstand vorläufig als geprüft an (Entscheidung 2026-09-16). `geprueft_von`
    bleibt davon unberührt — das ist die Signatur, nicht das Datum.
    """
    geprueft_am = _als_datum(fm.get("geprueft_am"))
    if geprueft_am is not None:
        return geprueft_am
    treffer = _DATUM.search(str(fm.get("kuratiert_von") or ""))
    return date.fromisoformat(treffer.group()) if treffer else None


def _baue_record(datei: _Datei, befund: _Befund) -> RawRecord | None:
    """Bildet eine gelesene Datei auf einen RawRecord ab. None, wenn sie Fehler hat."""
    fm = datei.frontmatter

    titel = fm.get("titel")
    foerdergeber = fm.get("foerdergeber")
    quellen_url = fm.get("quellen_url")
    for name, wert in (("titel", titel), ("foerdergeber", foerdergeber), ("quellen_url", quellen_url)):
        if not wert:
            befund.fehler.append(f"{name} fehlt")

    zielgruppen_roh = fm.get("zielgruppen") or {}
    if not isinstance(zielgruppen_roh, dict):
        befund.fehler.append("zielgruppen: erwartet wird ein Mapping mit antragsberechtigte/demografie")
        zielgruppen_roh = {}
    antragsberechtigte = _pruefe_taxonomie(
        zielgruppen_roh.get("antragsberechtigte"), ANTRAGSBERECHTIGTE_SET,
        "zielgruppen.antragsberechtigte", befund,
    )
    demografie = _pruefe_taxonomie(
        zielgruppen_roh.get("demografie"), _ZIELGRUPPEN_DEMOGRAFIE_SET,
        "zielgruppen.demografie", befund,
    )
    if not antragsberechtigte:
        befund.fehler.append("zielgruppen.antragsberechtigte fehlt — Matching-Stufe 1 filtert darüber")

    region = _pruefe_taxonomie(fm.get("region"), REGIONEN_SET, "region", befund)
    themenfelder = _pruefe_taxonomie(fm.get("themenfelder"), THEMENFELDER_SET, "themenfelder", befund)
    foerderarten = _pruefe_taxonomie(fm.get("foerderarten"), FOERDERARTEN_SET, "foerderarten", befund)
    if not region:
        befund.fehler.append("region fehlt — der Regionsfilter in Stufe 1 würde das Programm nie finden")
    # Leere Liste mit Begründung ist ein zulässiges Kurationsergebnis (kein Taxonomiewert trifft
    # zu, z. B. Tourismusmarketing). Nur der Tag-Abgleich in Stufe 2 wird dadurch schwächer.
    for name, werte in (("themenfelder", themenfelder), ("foerderarten", foerderarten)):
        if not werte:
            befund.hinweise.append(f"{name} ist leer")

    antragsstatus = str(fm.get("antragsstatus") or "")
    if antragsstatus not in _ANTRAGSSTATUS:
        befund.fehler.append(f"antragsstatus: {antragsstatus!r} ist kein gültiger Wert")

    beschreibung = datei.abschnitte.get("Angebotstext")
    if not beschreibung:
        befund.fehler.append("Abschnitt Angebotstext fehlt — er ist der einzige Text im Embedding")

    antragsmodus = fm.get("antragsmodus")
    if antragsmodus is not None and str(antragsmodus) not in _ANTRAGSMODUS:
        befund.hinweise.append(f"antragsmodus: unbekannter Wert {antragsmodus!r}")
    if not fm.get("ebene"):
        befund.hinweise.append("ebene fehlt")
    if not fm.get("belege"):
        befund.hinweise.append("belege fehlen")

    frist = _als_datum(fm.get("frist"))
    if fm.get("frist") is not None and frist is None:
        befund.hinweise.append(f"frist: {fm['frist']!r} ist kein Datum — wird ignoriert")
    # D-23: Ohne diese Regel setzte jeder Re-Import den nachgerechneten Status wieder auf „offen".
    if frist is not None and frist < date.today() and antragsstatus in ("offen", "unbekannt"):
        befund.hinweise.append(f"frist {frist} abgelaufen, antragsstatus {antragsstatus!r} → 'geschlossen'")
        antragsstatus = "geschlossen"

    if befund.fehler:
        return None

    # Alles, was keine eigene Spalte hat, geht nach `begleitdokumente` — inklusive der
    # belegten Abschnitte, die im Frontend die Herkunft jeder Aussage zeigen.
    extra: dict[str, Any] = {
        schluessel: _json_tauglich(wert) for schluessel, wert in fm.items()
        if schluessel not in _SPALTEN_FELDER and wert is not None
    }
    extra["abschnitte"] = {
        name: text for name, text in datei.abschnitte.items() if name != "Angebotstext"
    }
    extra["quelldatei"] = datei.pfad.as_posix()

    return RawRecord(
        titel=str(titel),
        foerdergeber=str(foerdergeber),
        quellen_url=str(quellen_url),
        beschreibung=beschreibung,
        region=region,
        themenfelder=themenfelder,
        foerderarten=foerderarten,
        # Beide Achsen landen in derselben Spalte; nur der Org-Typ filtert (utils/taxonomie.py).
        zielgruppen=[*antragsberechtigte, *demografie],
        betrag_max=fm.get("betrag_max"),
        frist=frist,
        extra=extra | {"_db": {
            "betrag_min": fm.get("betrag_min"),
            "antragsstatus": antragsstatus,
            "eigenanteil_erforderlich": fm.get("eigenanteil_erforderlich"),
            "eigenanteil_quote_prozent": fm.get("eigenanteil_quote_prozent"),
            "zuletzt_geprueft": _zuletzt_geprueft(fm),
            "datei_hash": datei.datei_hash,
            # Adressen der Datensätze, die dieser hier vertritt (Sensor + bestätigte Dubletten).
            "vertritt_urls": _vertritt_urls(fm),
        }},
    )


def _vertritt_urls(fm: dict[str, Any]) -> list[str]:
    """Sensor-URL und die Adressen der bestätigten Dubletten — Ziele für `ersetzt_durch`."""
    urls: list[str] = []
    sensor = fm.get("sensor") or {}
    if isinstance(sensor, dict) and sensor.get("url"):
        urls.append(str(sensor["url"]))
    for dublette in fm.get("dubletten") or []:
        if isinstance(dublette, dict) and dublette.get("url"):
            urls.append(str(dublette["url"]))
    return urls


class KuratiertCrawler(BaseCrawler):
    """Liest die kuratierten Markdown-Dateien und gibt sie als RawRecords zurück."""

    def __init__(self, wurzel: str) -> None:
        self.wurzel = Path(wurzel)

    @property
    def quelle_info(self) -> QuelleInfo:
        return QUELLE

    def crawl(self) -> list[RawRecord]:
        if not self.wurzel.is_dir():
            raise SystemExit(f"Kuratierte Dateien nicht gefunden: {self.wurzel.resolve()}")

        records: list[RawRecord] = []
        befunde: list[_Befund] = []
        gesehen: dict[str, str] = {}

        for pfad in sorted(self.wurzel.rglob("*.md")):
            if pfad.name in _KEINE_DATENSAETZE:
                continue

            befund = _Befund(datei=pfad.as_posix())
            try:
                datei = _lies_datei(pfad)
            except Exception as fehler:            # noqa: BLE001 — Datei einzeln melden, Lauf weiterführen
                befund.fehler.append(str(fehler))
                befunde.append(befund)
                continue

            if datei.rolle == "master":
                continue   # Master-Dateien werden selbst kein Datensatz (FORMAT.md Grundsatz 2)

            if datei.rolle == "teil":
                datei = _erbe(self._master(pfad), datei)

            record = _baue_record(datei, befund)
            if record is not None:
                voriger = gesehen.get(record.quellen_url)
                if voriger:
                    befund.fehler.append(f"quellen_url doppelt, schon in {voriger}")
                else:
                    gesehen[record.quellen_url] = pfad.as_posix()
                    records.append(record)

            if befund.fehler or befund.hinweise:
                befunde.append(befund)

        self._melde(befunde, len(records))
        return records

    def _master(self, teil_pfad: Path) -> _Datei | None:
        master_pfad = teil_pfad.parent / "_master.md"
        if not master_pfad.is_file():
            log.warning("Teil ohne Master: %s", teil_pfad.as_posix())
            return None
        return _lies_datei(master_pfad)

    @staticmethod
    def _melde(befunde: list[_Befund], anzahl: int) -> None:
        mit_fehler = [b for b in befunde if b.fehler]
        for befund in befunde:
            for hinweis in befund.hinweise:
                log.warning("%s: %s", befund.datei, hinweis)
            for fehler in befund.fehler:
                log.error("%s: %s", befund.datei, fehler)
        log.info(
            "Kuratierte Dateien gelesen: %s Datensätze, %s Dateien mit Fehlern (nicht importiert)",
            anzahl, len(mit_fehler),
        )

    def write(self, db, records: list[RawRecord], vorfilter_skip: bool = False) -> tuple[int, int, int, int]:
        from crawler.kuratiert_writer import write_kuratiert

        return write_kuratiert(db, records, self.quelle_info)
