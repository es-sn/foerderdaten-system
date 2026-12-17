"""Crawler für das Förderportal der Stiftung Deutsches Hilfswerk
(foerderportal.deutsches-hilfswerk.de/foerderfinderangebote/).

Quellentyp `api`: Die Seite ist eine Vue-SPA, doch dahinter liegt eine saubere
öffentliche JSON-API. Der Listen-Endpoint `/api/ff/v3/foerderangebote/` liefert ALLE
Förderangebote vollständig (Beschreibung, Kategorien, Beträge) in einer einzigen,
unpaginierten Antwort (`next=null`) — daher KEIN Detail-Fetch, KEIN ThreadPool, KEINE
Paginierung. Der Detail-/Katalog-Endpoint verlangt Login und wird nicht benötigt.

Eigenständigkeit (bewusst, kein verfrühtes DRY): HTTP-/Parse-Helfer sind hier eigen
gehalten und NICHT aus anderen Crawler-Modulen importiert.

Mapping-Entscheidungen (Analyse 2026-06-12, siehe CLAUDE.md-Regel „keine stillschweigenden
Änderungen"):
- Alle 7 Angebote stammen vom selben Geber → `foerdergeber` konstant „Stiftung Deutsches
  Hilfswerk" (Override nur, falls `organisation_obj.name` gefüllt ist).
- `themenfelder`: NUR aus der trennscharfen Förderbereich-Achse (`kategorie`-UUID
  `_FOERDERBEREICH_KAT`, 1 Wert je Angebot). Die breite §52-AO-Themenachse ist bei fast
  allen Angeboten identisch mit dem ganzen Katalog befüllt → nicht trennscharf, würde jedes
  Programm gleich taggen → bewusst VERWORFEN (nur als Rohwert in `extra["kategorien_raw"]`).
- `zielgruppen`: LEER. Die Demografie-Achse ist ebenfalls nicht trennscharf (alle Gruppen bei
  allen Angeboten) und die Org-Typ-Achse (`antragstellerorgtypen`) ist leer (keine
  Beschränkung). 16 identische Demografie-Tags je Programm wären Rauschen → Rohwerte in
  `extra`, Feld bleibt leer (qwen-Stufe-2 darf als Lückenfüller ergänzen).
- `region`: Quelle hat kein Region-Feld; die Stiftung fördert bundesweit → `["Bundesweit"]`.
- `frist`: Keine Frist (laufende Antragstellung) → `extra["bewerbungsfrist_text"]` triggert die
  regelbasierte Ableitung `antragsstatus="offen"` in db_writer.
- ⚠️ Encoding: `response.encoding = "utf-8"` vor `.json()`, sonst kaputte Umlaute.
"""
import logging
import re
from contextlib import contextmanager
from html import unescape
from typing import Any, Iterator

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from crawler.base import BaseCrawler, QuelleInfo, RawRecord
from utils.taxonomie import normalisiere_themenfelder

logger = logging.getLogger(__name__)

BASE_URL = "https://foerderportal.deutsches-hilfswerk.de"
LIST_ENDPOINT = f"{BASE_URL}/api/ff/v3/foerderangebote/"
# Frontend-Detailroute — stabiler Natural Key je Angebot (die API-Liste teilt eine URL).
DETAIL_ROUTE = f"{BASE_URL}/foerderfinderangebote/{{pk}}/"

FOERDERGEBER = "Stiftung Deutsches Hilfswerk"

_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "Accept": "application/json",
    "Accept-Encoding": "gzip, deflate",
    "Connection": "keep-alive",
}

# `kategorie`-UUID der trennscharfen Förderbereich-Achse (1 Wert je Angebot, z. B.
# „Soziale Projekte" / „Digitalisierung"). Alle anderen Achsen sind nicht trennscharf.
_FOERDERBEREICH_KAT = "d311058e-ed80-467f-94bb-3af2694ba245"

# Förderbereich-Rohwert → roher Themenbegriff (wird via normalisiere_themenfelder auf die
# DSEE-16-Taxonomie gefaltet). „Soziale Projekte" ≠ kanonisch „Soziales" → explizit mappen.
_FOERDERBEREICH_THEMA: dict[str, str] = {
    "soziale projekte": "Soziales",
    "digitalisierung": "Digitalisierung",
}


# ---------------------------------------------------------------------------
# HTTP
# ---------------------------------------------------------------------------

def _create_session() -> requests.Session:
    session = requests.Session()
    session.headers.update(_HEADERS)
    retry = Retry(
        total=3, connect=3, read=3, backoff_factor=1.0,
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=("GET",), raise_on_status=False,
    )
    adapter = HTTPAdapter(max_retries=retry, pool_connections=10, pool_maxsize=10)
    session.mount("http://", adapter)
    session.mount("https://", adapter)
    return session


@contextmanager
def _session_scope() -> Iterator[requests.Session]:
    session = _create_session()
    try:
        yield session
    finally:
        session.close()


def _get_json(session: requests.Session, url: str, timeout: int) -> dict[str, Any]:
    response = session.get(url, timeout=timeout)
    response.raise_for_status()
    # Defensiv: ohne sauberen charset rät requests latin-1 → Umlaute im JSON kaputt.
    response.encoding = "utf-8"
    return response.json()


# ---------------------------------------------------------------------------
# Parsing-Hilfsfunktionen
# ---------------------------------------------------------------------------

_TAG_RE = re.compile(r"<[^>]+>")


def _html_to_text(html: str | None) -> str | None:
    """Strippt HTML-Tags zu Fließtext (Listen/Absätze → Leerzeichen), entity-decodiert."""
    if not html:
        return None
    # Block-/Listen-Tags durch Leerzeichen ersetzen, damit Worte nicht verkleben.
    text = re.sub(r"</(p|li|ul|ol|div|br)\s*>|<br\s*/?>", " ", html, flags=re.IGNORECASE)
    text = _TAG_RE.sub(" ", text)
    text = unescape(text)
    collapsed = " ".join(text.split())
    return collapsed or None


def _betrag_max(zuschuss: list[dict[str, Any]] | None) -> float | None:
    """Höchster fester Euro-Cap aus `zuschuss[*].max_betrag`. 0/leer → None (nur Prozent-Cap)."""
    if not zuschuss:
        return None
    werte: list[float] = []
    for z in zuschuss:
        roh = z.get("max_betrag")
        if roh in (None, "", 0, "0", "0.00"):
            continue
        try:
            wert = float(roh)
        except (TypeError, ValueError):
            continue
        if wert > 0:
            werte.append(wert)
    return max(werte) if werte else None


def _kategorien_nach_achse(kategoriewerte: list[dict[str, Any]] | None) -> dict[str, list[str]]:
    """Gruppiert die Kategorie-Bezeichnungen nach `kategorie`-UUID (Achse)."""
    achsen: dict[str, list[str]] = {}
    for kw in kategoriewerte or []:
        kat = kw.get("kategorie")
        bez = kw.get("kbez")
        if not kat or not bez:
            continue
        achsen.setdefault(kat, []).append(bez)
    return achsen


def _themenfelder(achsen: dict[str, list[str]]) -> list[str]:
    """Themenfelder NUR aus der trennscharfen Förderbereich-Achse, DSEE-16-normiert."""
    roh_themen: list[str] = []
    for bez in achsen.get(_FOERDERBEREICH_KAT, []):
        thema = _FOERDERBEREICH_THEMA.get(bez.strip().lower())
        roh_themen.append(thema if thema else bez)
    return normalisiere_themenfelder(roh_themen)


def _foerdergeber(angebot: dict[str, Any]) -> str:
    org = angebot.get("organisation_obj")
    if isinstance(org, dict):
        name = org.get("name")
        if isinstance(name, str) and name.strip():
            return name.strip()
    return FOERDERGEBER


# ---------------------------------------------------------------------------
# RawRecord-Bau
# ---------------------------------------------------------------------------

def _parse_angebot(angebot: dict[str, Any]) -> RawRecord | None:
    pk = angebot.get("pk")
    titel = (angebot.get("kbez") or "").strip()
    if not pk or not titel:
        logger.warning("Angebot ohne pk/kbez übersprungen: %s", angebot.get("pk"))
        return None

    achsen = _kategorien_nach_achse(angebot.get("kategoriewerte"))
    zuschuss = angebot.get("zuschuss") or []

    extra: dict[str, Any] = {
        # Laufende Antragstellung (keine Frist) → db_writer leitet antragsstatus="offen" ab.
        "bewerbungsfrist_text": "Laufende Antragstellung",
        "foerderfaehige_kosten": angebot.get("foerderfaehigekosten_bez"),
        "foerderhoehe_bez": angebot.get("foerderhoehe_bez"),
        "eigenmittel_bez": angebot.get("eigenmittel_bez"),
        "zeitraum_bez": angebot.get("zeitraum_bez"),
        "durchfuehrungszeitraum": angebot.get("durchfuehrungszeitraum"),
        "suchbegriffe": angebot.get("suchbegriffe"),
        "gueltig_ab": angebot.get("gueltig_ab"),
        # Rohe Kategorie-Achsen (Transparenz; nicht-trennscharfe Achsen werden NICHT auf
        # themenfelder/zielgruppen gemappt — siehe Modul-Docstring).
        "kategorien_raw": achsen,
    }
    if zuschuss:
        extra["foerderhoehe_prozent"] = zuschuss[0].get("max_prozent")
    # Leere Werte aussortieren, damit begleitdokumente nicht mit None zugemüllt wird.
    extra = {k: v for k, v in extra.items() if v not in (None, "", [])}

    return RawRecord(
        titel=titel,
        foerdergeber=_foerdergeber(angebot),
        quellen_url=DETAIL_ROUTE.format(pk=pk),
        beschreibung=_html_to_text(angebot.get("foerderfinder_lang")),
        region=["Bundesweit"],  # bundesweit fördernde Stiftung; Quelle hat kein Region-Feld
        themenfelder=_themenfelder(achsen),
        foerderarten=[],  # Architektur-Regel: KI-Stufe-2 befüllt dieses Feld
        zielgruppen=[],   # Demografie-Achse nicht trennscharf, Org-Typ-Achse leer → Rohwerte in extra
        betrag_max=_betrag_max(zuschuss),
        frist=None,
        extra=extra,
    )


# ---------------------------------------------------------------------------
# Hauptklasse
# ---------------------------------------------------------------------------

class DeutschesHilfswerkCrawler(BaseCrawler):

    @property
    def quelle_info(self) -> QuelleInfo:
        return QuelleInfo(
            name="Stiftung Deutsches Hilfswerk – Förderfinder",
            url=f"{BASE_URL}/foerderfinderangebote/",
            typ="api",
        )

    def __init__(self, timeout: int, rate_limit_sec: float) -> None:
        # rate_limit_sec nur der Schnittstellen-Konsistenz halber (eine einzige API-Abfrage).
        self.timeout = max(1, timeout)
        self.rate_limit_sec = max(0.0, rate_limit_sec)

    def crawl(self) -> list[RawRecord]:
        logger.info("Lade Förderangebote-API: %s", LIST_ENDPOINT)
        try:
            with _session_scope() as session:
                data = _get_json(session, LIST_ENDPOINT, self.timeout)
        except requests.RequestException:
            logger.exception("Förderangebote-API konnte nicht geladen werden: %s", LIST_ENDPOINT)
            raise

        if data.get("next"):
            # Die Liste war bisher unpaginiert (count=7). Tritt das auf, fehlen Datensätze.
            logger.warning(
                "Förderangebote-API liefert eine Folgeseite (next=%s) — Paginierung nicht "
                "implementiert, evtl. unvollständig. Crawler anpassen.", data.get("next"),
            )

        results = data.get("results") or []
        records: list[RawRecord] = []
        fehler = 0
        for angebot in results:
            try:
                rec = _parse_angebot(angebot)
                if rec is not None:
                    records.append(rec)
            except Exception:
                fehler += 1
                logger.exception(
                    "Förderangebot konnte nicht geparst werden: %s", angebot.get("pk"),
                )

        if not records:
            logger.warning(
                "Deutsches-Hilfswerk-Crawler hat keine Datensätze erzeugt. "
                "Mögliche Ursache: API-Antwortstruktur (ff/v3/foerderangebote) geändert."
            )
            return []

        logger.info(
            "Deutsches-Hilfswerk-Crawl abgeschlossen: %s Angebote (count=%s), %s Records, %s Fehler",
            len(results), data.get("count"), len(records), fehler,
        )
        return records
