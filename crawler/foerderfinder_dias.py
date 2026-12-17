"""Crawler für den „Förderfinder" der Digitalagentur Sachsen (DiAS)
(digitalagentur.sachsen.de/foerderfinder.html).

Konzeptioneller Grenzfall (wie crawler/engagementpreis.py / crawler/foerderalternativen.py,
CLAUDE.md-Regel 3/4): Der Förderfinder ist eine **kuratierte Themen-Hub-Seite** für „Lokale
Innovationsräume für Digitalisierung" (LIfD), keine durchsuchbare Datenbank. Die ~21 Programme
sind stark wirtschafts-/digitalisierungslastig (Cluster, Akzeleratoren, Startups) — nicht alle
sind für Vereine/Stiftungen relevant. Sie werden trotzdem im `foerderprogramme`-Modell geführt;
der KI-Vorfilter (Stufe 1) bleibt aktiv und entscheidet je Eintrag über Relevanz (daher NICHT in
`vorfilter_skip_quellen`).

Eigenständigkeit (bewusst, kein verfrühtes DRY): Die HTTP-/Parse-Helfer sind hier kopiert und
NICHT aus crawler/dsee.py / crawler/foerderalternativen.py importiert.

Technische Eigenheiten der Quelle (Analyse 2026-06-12):
- Server-gerendertes HTML (sachsen.de-Styleguide / glohea) — `requests`+`bs4` reichen, KEIN JS.
  Die JS-Komponenten (`sn_linklist`, Akkordeon) sind reine UI-Enhancements; alle Programmdaten
  stehen vollständig im Roh-HTML. Es gibt KEINE Daten-API (geprüft).
- ⚠️ Encoding: defensiv `response.encoding = "utf-8"` (Konvention aller Sachsen-Crawler hier).
- Struktur: Die Startseite verlinkt 9 Kategorieseiten `foerderfinder-<bedarf>.html` ("Auswahl
  nach Förderbedarf"). Jede Kategorieseite enthält eine `div.panel-group` mit Akkordeon-Panels
  (`div.panel.panel-default`), ein Panel je Programm. Jedes Panel: Titel in `h2.panel-title > a`,
  Details als Label→Wert-Tabelle (Ebene, Zuständigkeit, Gegenstand der Förderung, Förderbedarf,
  Zuwendungsempfänger, Art der Förderung, Höhe der Förderung, Ablauffrist, Link).
- KEINE Paginierung, KEINE eigenen Detailseiten (Inhalt inline im Akkordeon).
- ⚠️ Starke Intra-Quelle-Duplikation: ein Programm steht in bis zu 9 Kategorien (99 Panels →
  21 eindeutige Programme). `_dedupe()` führt Records gleicher `quellen_url` zusammen — PFLICHT,
  weil db_writer innerhalb eines Laufs NICHT dedupliziert.
- Natural Key = externer „Link zum Programm" (revosax/sab/bund/eu). ⚠️ Mind. ein Link trägt eine
  `;jsessionid=…`-Matrix (Session-spezifisch) → wird gestrippt, sonst bricht die Idempotenz.

Feld-Mapping-Eigenheiten:
- `themenfelder` bleibt LEER: "Förderbedarf" (Raumkosten, Ausstattung …) ist KEIN DSEE-Themen-
  vokabular → Rohwert nach `extra["foerderbedarf"]`, qwen-Stufe-2 füllt die Lücke.
- `foerderarten` IMMER `[]`; "Art der Förderung" (Zuschuss …) → `extra["art_der_foerderung"]`.
- `region` aus "Ebene": Landes-/Kommunalförderung→Sachsen, Bundesförderung→bundesweit, EU→europaweit.
- `betrag_max` aus "Höhe der Förderung": meist Prozent (→ None); explizite €-Beträge werden
  konservativ extrahiert, Rohwert immer in `extra["hoehe_der_foerderung"]`.
- `zielgruppen` aus "Zuwendungsempfänger" (Freitext, meist >60 Z.) via Keyword-Extraktion auf die
  Org-Typ-Achse; Rohtext in `extra["zuwendungsempfaenger"]`.
- "Ablauffrist: keine" → `bewerbungsfrist_text="keine Frist"` (db_writer → antragsstatus="offen").
"""
import logging
import re
from contextlib import contextmanager
from datetime import date
from typing import Any, Iterator
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup, Tag
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from crawler.base import BaseCrawler, QuelleInfo, RawRecord
from utils.taxonomie import normalisiere_zielgruppen

logger = logging.getLogger(__name__)

BASE_URL = "https://www.digitalagentur.sachsen.de"
START_PATH = "/foerderfinder.html"
START_URL = f"{BASE_URL}{START_PATH}"

_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Encoding": "gzip, deflate",
    "Connection": "keep-alive",
}

# Erkennt die Kategorie-Unterseiten auf der Startseite (z. B. /foerderfinder-raumkosten.html).
# Die Startseite selbst (/foerderfinder.html) wird bewusst ausgeschlossen.
_CATEGORY_HREF_RE = re.compile(r"/foerderfinder-[a-z0-9-]+\.html$", re.IGNORECASE)

# Tabellen-Labels (ohne Doppelpunkt) → werden gegen die linke Tabellenspalte gematcht.
_LABEL_EBENE = "Ebene"
_LABEL_GEBER = "Zuständigkeit"
_LABEL_GEGENSTAND = "Gegenstand der Förderung"
_LABEL_BEDARF = "Förderbedarf"
_LABEL_EMPFAENGER = "Zuwendungsempfänger"
_LABEL_ART = "Art der Förderung"
_LABEL_HOEHE = "Höhe der Förderung"
_LABEL_FRIST = "Ablauffrist"
_LABEL_LINK = "Link"

# "Ebene" → kanonische Region (Geltungsbereich-Vokabular wie in den anderen Sachsen-Crawlern).
_EBENE_REGION: dict[str, str] = {
    "landesförderung": "Sachsen",
    "kommunalförderung": "Sachsen",
    "bundesförderung": "bundesweit",
    "eu-förderung": "europaweit",
}

# Zuwendungsempfänger-Freitext → kanonische Org-Typen (ANTRAGSBERECHTIGTE-Achse, utils/taxonomie).
# Substring-Treffer auf dem kleingeschriebenen Text; alle Treffer werden gesammelt. Bewusst
# konservativ — die Org-Typ-Achse ist die EINZIGE filternde, falsche Treffer dürfen nicht
# ausschließen. (Kopiert, kein DRY-Import: jede Quelle formuliert Empfänger anders.)
_ORGTYP_KEYWORDS: tuple[tuple[str, str], ...] = (
    ("gemeinnützig", "Gemeinnützige Organisationen"),
    ("ggmbh", "Unternehmen"),
    ("verein", "Vereine"),
    ("verband", "Verbände"),
    ("verbände", "Verbände"),
    ("vereinigung", "Verbände"),
    ("stiftung", "Stiftungen"),
    ("religionsgemeinschaft", "Religionsgemeinschaften"),
    ("kirche", "Religionsgemeinschaften"),
    ("hochschul", "Forschungseinrichtungen"),
    ("forschungseinrichtung", "Forschungseinrichtungen"),
    ("wissenschaftliche einrichtung", "Forschungseinrichtungen"),
    ("schule", "Schulen"),
    ("bildungseinrichtung", "Bildungseinrichtungen"),
    ("kommun", "Kommunen"),
    ("gemeinde", "Kommunen"),
    ("gebietskörperschaft", "Kommunen"),
    ("körperschaften des öffentlichen rechts", "Kommunen"),
    ("kmu", "Unternehmen"),
    ("startup", "Unternehmen"),
    ("unternehmen", "Unternehmen"),
    ("firmen", "Unternehmen"),
    ("gewerbliche wirtschaft", "Unternehmen"),
    ("freiberuf", "Privatpersonen"),
    ("natürliche person", "Privatpersonen"),
    ("privatperson", "Privatpersonen"),
)

_DATE_RE = re.compile(r"\b(\d{2})\.(\d{2})\.(\d{4})\b")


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


def _get_page(session: requests.Session, url: str, timeout: int) -> BeautifulSoup:
    response = session.get(url, timeout=timeout)
    response.raise_for_status()
    # Defensiv: ohne charset-Header rät requests latin-1 → Umlaute kaputt. UTF-8 ist korrekt.
    response.encoding = "utf-8"
    return BeautifulSoup(response.text, "html.parser")


# ---------------------------------------------------------------------------
# Parsing-Hilfsfunktionen
# ---------------------------------------------------------------------------

def _clean(text: str | None) -> str | None:
    if not text:
        return None
    collapsed = " ".join(text.split())
    return collapsed or None


def _strip_jsessionid(url: str) -> str:
    """Entfernt die Session-spezifische `;jsessionid=…`-Matrix aus einer URL (Idempotenz)."""
    return re.sub(r";jsessionid=[^?]*", "", url, flags=re.IGNORECASE)


def _parse_frist(ablauffrist: str | None) -> tuple[date | None, str | None]:
    """Leitet (frist, bewerbungsfrist_text) aus dem "Ablauffrist"-Rohwert ab.

    - vollständiges Datum dd.mm.yyyy → (date, None)
    - "keine"/"ohne frist" → (None, "keine Frist") → db_writer leitet antragsstatus="offen" ab
    - Jahres- oder Fuzzy-Werte ("2027", "jährliche Anpassungen") → (None, None) → "unbekannt"
      (konservativ: kein präzises Datum; Rohwert bleibt in extra["ablauffrist_text"])
    """
    if not ablauffrist:
        return None, None
    m = _DATE_RE.search(ablauffrist)
    if m:
        try:
            return date(int(m.group(3)), int(m.group(2)), int(m.group(1))), None
        except ValueError:
            pass
    low = ablauffrist.lower()
    if "keine" in low or "ohne frist" in low:
        return None, "keine Frist"
    return None, None


def _ebene_region(ebene: str | None) -> list[str]:
    if not ebene:
        return []
    return [region] if (region := _EBENE_REGION.get(ebene.strip().lower())) else []


def _extract_org_typen(empfaenger: str | None) -> list[str]:
    """Liest kanonische Org-Typen aus dem Zuwendungsempfänger-Freitext (Org-Typ-Achse).

    Der Rohtext ist meist ein ganzer Satz (>60 Z.) und würde von normalisiere_zielgruppen
    komplett verworfen → hier per Substring-Keyword-Scan auf kanonische Werte abgebildet.
    """
    if not empfaenger:
        return []
    low = empfaenger.lower()
    roh = [kanonisch for keyword, kanonisch in _ORGTYP_KEYWORDS if keyword in low]
    return normalisiere_zielgruppen(roh)


# ---------------------------------------------------------------------------
# Panel-Parsing
# ---------------------------------------------------------------------------

def _panel_felder(panel: Tag) -> dict[str, Any]:
    """Liest die Label→Wert-Tabelle eines Panels in ein Dict.

    Werte werden mit erhaltenen Zeilenumbrüchen (<br>→Leerzeichen) als Text gelesen; für "Link"
    wird zusätzlich der href unter dem Schlüssel "__link" abgelegt.
    """
    felder: dict[str, Any] = {}
    for tr in panel.select("table tr"):
        tds = tr.find_all("td")
        if len(tds) != 2:
            continue
        label = tds[0].get_text(strip=True).rstrip(":").strip()
        felder[label] = _clean(tds[1].get_text(" ", strip=True))
        if label == _LABEL_LINK:
            a = tds[1].find("a", href=True)
            felder["__link"] = a["href"] if a else None
    return felder


def _parse_panel(panel: Tag, category_url: str) -> RawRecord | None:
    titel_el = panel.select_one("h2.panel-title a, h3.panel-title a, .panel-title a")
    titel = _clean(titel_el.get_text(" ", strip=True)) if titel_el else None
    if not titel:
        return None

    felder = _panel_felder(panel)

    link = felder.get("__link")
    if link:
        quellen_url = _strip_jsessionid(urljoin(BASE_URL, link))
    else:
        # Fallback: kein externer Link → Kategorieseite + Panel-Anker als Natural Key.
        panel_id = panel.get("id") or re.sub(r"\W+", "-", titel.lower())
        quellen_url = f"{category_url}#{panel_id}"

    ablauffrist_raw = felder.get(_LABEL_FRIST)
    frist, frist_text = _parse_frist(ablauffrist_raw)

    extra: dict[str, Any] = {}
    if (ebene := felder.get(_LABEL_EBENE)):
        extra["ebene"] = ebene
    if (bedarf := felder.get(_LABEL_BEDARF)):
        extra["foerderbedarf"] = bedarf  # Rohstring (Kategorie "Beratung, Prozessbegleitung"
        #                                    enthält selbst ein Komma → kein Split)
    if (art := felder.get(_LABEL_ART)):
        extra["art_der_foerderung"] = art
    # "Höhe der Förderung" ist hier überwiegend Prozent/Modulbudget → kein sauberer Höchstbetrag.
    # betrag_max bewusst nicht abgeleitet; Rohwert bleibt für Beraterin/KI erhalten.
    if (hoehe_raw := felder.get(_LABEL_HOEHE)):
        extra["hoehe_der_foerderung"] = hoehe_raw
    if (empf := felder.get(_LABEL_EMPFAENGER)):
        extra["zuwendungsempfaenger"] = empf
    if ablauffrist_raw:
        extra["ablauffrist_text"] = ablauffrist_raw
    if frist_text:
        extra["bewerbungsfrist_text"] = frist_text

    return RawRecord(
        titel=titel,
        foerdergeber=felder.get(_LABEL_GEBER) or "Freistaat Sachsen",
        quellen_url=quellen_url,
        beschreibung=felder.get(_LABEL_GEGENSTAND),
        region=_ebene_region(felder.get(_LABEL_EBENE)),
        themenfelder=[],  # "Förderbedarf" ist kein DSEE-Themenvokabular → qwen-Stufe-2 füllt
        foerderarten=[],  # Architektur-Regel: KI-Stufe-2 befüllt dieses Feld
        zielgruppen=_extract_org_typen(felder.get(_LABEL_EMPFAENGER)),
        betrag_max=None,
        frist=frist,
        extra=extra,
    )


def _discover_category_urls(start_soup: BeautifulSoup) -> list[str]:
    """Findet die Kategorie-Unterseiten (foerderfinder-<bedarf>.html) auf der Startseite.

    Dynamisch statt hartkodiert — robust gegen neue/entfernte Förderbedarfe.
    """
    urls: list[str] = []
    for a in start_soup.find_all("a", href=True):
        href = a["href"]
        if _CATEGORY_HREF_RE.search(href):
            full = urljoin(BASE_URL, href)
            if full not in urls:
                urls.append(full)
    return urls


def _dedupe(records: list[RawRecord]) -> list[RawRecord]:
    """Führt Records gleicher quellen_url zusammen (ein Programm steht in mehreren Kategorien).

    Die Programmtabelle ist seiten-unabhängig identisch (das "Förderbedarf"-Feld listet stets
    alle Bedarfe), daher gewinnt der erste Record; region/themenfelder/zielgruppen werden defensiv
    vereinigt. PFLICHT, weil db_writer innerhalb eines Laufs NICHT dedupliziert.
    """
    def _vereinige(ziel: list[str], quelle: list[str]) -> None:
        for wert in quelle:
            if wert not in ziel:
                ziel.append(wert)

    by_url: dict[str, RawRecord] = {}
    for rec in records:
        vorhanden = by_url.get(rec.quellen_url)
        if vorhanden is None:
            by_url[rec.quellen_url] = rec
            continue
        _vereinige(vorhanden.region, rec.region)
        _vereinige(vorhanden.themenfelder, rec.themenfelder)
        _vereinige(vorhanden.zielgruppen, rec.zielgruppen)
    return list(by_url.values())


# ---------------------------------------------------------------------------
# Hauptklasse
# ---------------------------------------------------------------------------

class FoerderfinderDiasCrawler(BaseCrawler):

    @property
    def quelle_info(self) -> QuelleInfo:
        return QuelleInfo(
            name="DiAS – Förderfinder (Digitalagentur Sachsen)",
            url=START_URL,
            typ="static",
        )

    def __init__(self, timeout: int, rate_limit_sec: float, workers: int) -> None:
        # workers nur der Schnittstellen-Konsistenz halber (9 Seiten, sequenziell mit Rate-Limit).
        self.timeout = max(1, timeout)
        self.rate_limit_sec = max(0.0, rate_limit_sec)
        self.workers = max(1, workers)

    def crawl(self) -> list[RawRecord]:
        logger.info("Lade DiAS-Förderfinder-Startseite: %s", START_URL)
        try:
            with _session_scope() as session:
                start_soup = _get_page(session, START_URL, self.timeout)
                category_urls = _discover_category_urls(start_soup)
                if not category_urls:
                    logger.warning(
                        "Keine Kategorie-Unterseiten gefunden — HTML-Struktur der Startseite "
                        "möglicherweise geändert (%s).", START_URL,
                    )
                    return []
                logger.info("%s Förderbedarf-Kategorieseiten gefunden.", len(category_urls))

                records: list[RawRecord] = []
                panels_gesamt = 0
                fehler = 0
                for url in category_urls:
                    try:
                        soup = _get_page(session, url, self.timeout)
                    except requests.RequestException:
                        fehler += 1
                        logger.exception("Kategorieseite konnte nicht geladen werden: %s", url)
                        continue
                    # Auf den Inhaltsbereich beschränken — der Footer ist ebenfalls eine
                    # panel-group (Akkordeon) und würde sonst miterfasst.
                    panels = soup.select("main#main-content div.panel.panel-default")
                    for panel in panels:
                        panels_gesamt += 1
                        try:
                            rec = _parse_panel(panel, url)
                            if rec is not None:
                                records.append(rec)
                        except Exception:
                            fehler += 1
                            logger.exception("Panel konnte nicht geparst werden (Seite %s).", url)
        except requests.RequestException:
            logger.exception("DiAS-Förderfinder konnte nicht geladen werden: %s", START_URL)
            raise

        if not records:
            logger.warning(
                "DiAS-Förderfinder-Crawler hat keine Datensätze erzeugt. "
                "Mögliche Ursache: Akkordeon-/Tabellenstruktur der Seite geändert."
            )
            return []

        dedupliziert = _dedupe(records)
        logger.info(
            "DiAS-Förderfinder-Crawl abgeschlossen: %s Panels über %s Seiten, %s Records "
            "(vor Dedup: %s), %s Fehler",
            panels_gesamt, len(category_urls), len(dedupliziert), len(records), fehler,
        )
        return dedupliziert