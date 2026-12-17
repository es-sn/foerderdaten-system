"""Crawler für den SIGU-Förderfinder (sigu-plattform.de/foerderfinder).

SIGU = „Soziale Innovationen und Gemeinwohlorientierte Unternehmen". Kuratierter Aggregator
(WordPress/Bricks Builder), der ~239 Förderprogramme für gemeinwohlorientierte Akteure listet.

Konzeptioneller Grenzfall (wie crawler/foerderalternativen.py / crawler/dsz.py, CLAUDE.md-Regel
Schritt-0/3-4): Antragsberechtigte sind ein Mix aus Vereinen/Verbänden (149 der 239 Programme)
UND Sozialunternehmen/Social Startups/Genossenschaften. Der KI-Vorfilter (Stufe 1) bleibt aktiv
und entscheidet je Eintrag über Relevanz — daher NICHT in `vorfilter_skip_quellen`.

Eigenständigkeit (bewusst, kein verfrühtes DRY): Die HTTP-/Parse-Helfer sind hier kopiert und
NICHT aus crawler/dsz.py importiert (Architektur-Vertrag).

Technische Eigenheiten der Quelle (Analyse 2026-07-11):
- WordPress/Bricks, serverseitig gerendert — `requests`+`bs4` reichen, KEIN JS, KEIN Bot-Schutz.
  robots.txt sperrt nur /wp-admin/ + Suche, keine KI-Bot-Sperre (interner Aggregations-Nutzen ok).
- Enumeration NICHT über die Übersicht (AJAX-facettiert, nur 2 sichtbare Seiten), sondern über die
  Sitemap `sitemap-post-type-foerderfinder.xml` → exakt 239 Detail-URLs (der Custom Post Type).
- Detailseite: „Steckbrief"-Felder als `<h2|h3 class="steckbrief-kategorie__headline">LABEL</h2>`
  gefolgt von einem `<div>` mit dem Wert. Relevante Labels: Förderberechtigte, Fördergebiet,
  Themenfelder, Förder- / Finanzierungsart, Höhe der Fördersumme, Ansprechpunkt, Kurzzusammenfassung,
  Quelle:, Supportart, Supportthema, Organisationsphase.
- Bewusste Mapping-Entscheidungen (CLAUDE.md-Regel 3):
  * `foerdergeber` = „Ansprechpunkt" (235/239 befüllt); das ist teils die administrierende Stelle,
    aber das einzige strukturierte Geber-Signal. Fallback: Host der „Quelle:"-URL, sonst „Unbekannt".
  * `region` aus „Fördergebiet"; „Bundesweit"/„International" → „bundesweit", Bundesländer 1:1.
  * `zielgruppen` aus „Förderberechtigte", über eine lokale SIGU→kanonisch-Map auf ANTRAGSBERECHTIGTE
    gefaltet (sonst wäre der Hartfilter in Matching-Stufe 1 für SIGU wirkungslos).
  * `themenfelder` bleibt leer — SIGU-Eigentaxonomie ≠ DSEE-14; Rohwerte → `extra["themenfelder_sigu"]`,
    KI-Stufe-2 füllt themenfelder.
  * `foerderarten` bleibt [] (Architektur-Regel); SIGU-Slugs → `extra["foerderart_sigu"]`.
  * `betrag_max` aus „Höhe der Fördersumme" (Freitext-Max-Parser, „Mio."-fähig; 81/239 befüllt).
  * `frist` meist None — die Quelle exponiert kein strukturiertes Fristdatum (nur vereinzelt im
    Fließtext); Rolling-Keywords/erkannte Daten → `extra["bewerbungsfrist_text"]` für db_writer.
"""
import logging
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import contextmanager
from datetime import date
from threading import Lock
from typing import Any, Iterator
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup, Tag
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from crawler.base import BaseCrawler, QuelleInfo, RawRecord
from utils.taxonomie import BUNDESLAENDER, normalisiere_zielgruppen

logger = logging.getLogger(__name__)

BASE_URL = "https://sigu-plattform.de"
FOERDERFINDER_URL = f"{BASE_URL}/foerderfinder/"
SITEMAP_URL = f"{BASE_URL}/sitemap-post-type-foerderfinder.xml"

_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Encoding": "gzip, deflate",
    "Connection": "keep-alive",
}

# Rollierende Antragstellung — taucht eines dieser Keywords in der Beschreibung auf, wird der
# Kontext als extra["bewerbungsfrist_text"] abgelegt, damit db_writer regelbasiert
# antragsstatus="offen" ableitet (sonst "unbekannt").
_ROLLING_KEYWORDS = (
    "fortlaufend", "jederzeit", "laufend", "kontinuierlich",
    "ganzjährig", "rollierend", "keine frist", "ohne frist", "laufende antragstellung",
)

# SIGU-„Förderberechtigte" → kanonische ANTRAGSBERECHTIGTE (utils/taxonomie.py). Ohne diese
# Faltung blieben die SIGU-Slugs nicht-kanonisch und der Org-Typ-Hartfilter (Matching-Stufe 1)
# würde für SIGU zum No-Op (er greift nur bei kanonischen Org-Typen).
_ZIELGRUPPE_SIGU: dict[str, str] = {
    "Verein / Verband": "Vereine",
    "Wohlfahrtsorganisation": "Gemeinnützige Organisationen",
    "Stiftung": "Stiftungen",
    "Sozialunternehmen": "Unternehmen",
    "Social Startup": "Unternehmen",
    "Gemeinwohlorientiertes Unternehmen": "Unternehmen",
    "Kommunales Unternehmen": "Unternehmen",
    "Unternehmen": "Unternehmen",
    "Personengesellschaft": "Unternehmen",
    "Genossenschaft": "Unternehmen",
    "Intrapreneur:in": "Unternehmen",
    "Existenzgründer:in": "Privatpersonen",
    "Solo-Selbstständige:r": "Privatpersonen",
    "Privatperson": "Privatpersonen",
    "Initiative / Netzwerk": "Initiativen",
    "Kommune / Landkreis": "Kommunen",
    "Öffentliche Einrichtung": "Kommunen",
    "Behörde": "Kommunen",
    "Bildungseinrichtung": "Bildungseinrichtungen",
    "Hochschule": "Bildungseinrichtungen",
    "Forschungseinrichtung": "Forschungseinrichtungen",
}

# SIGU-„Fördergebiet" → kanonische REGIONEN. Bundesland-Labels sind identisch zu BUNDESLAENDER
# (1:1). „International" ist überregional und für sächsische Vereine nutzbar → wie „bundesweit".
_REGION_SIGU: dict[str, str] = {
    "Bundesweit": "bundesweit",
    "International": "bundesweit",
}

# Betrag-Parser: Zahl (dt. Tausenderpunkt/Leerzeichen) + optionaler Mio./Mrd.-Multiplikator +
# unmittelbar folgende Währung. „,-" wird als leere Nachkommastelle toleriert. Zahlen OHNE direkt
# folgende Währung (z. B. „80% Förderquote") matchen bewusst NICHT.
_BETRAG_RE = re.compile(
    r"(\d{1,3}(?:[.\s]\d{3})+|\d+)(?:,(\d{1,2}))?(?:,-)?\s*(mio\.?|mrd\.?)?\s*(?:€|eur\b|euro\b)",
    re.IGNORECASE,
)

# Fristdatum im Fließtext nahe einem Frist-Stichwort (die Quelle hat kein strukturiertes Feld).
_FRIST_RE = re.compile(
    r"(Antragsfrist|Bewerbungsfrist|Einsendeschluss|Bewerbungsschluss|Bewerbungen?\s+bis|Frist)"
    r"[^.]{0,60}?(\d{1,2})\.(\d{1,2})\.(\d{4})",
    re.IGNORECASE,
)


class _RateLimiter:
    def __init__(self, min_interval_sec: float) -> None:
        self.min_interval_sec = max(0.0, min_interval_sec)
        self._lock = Lock()
        self._last_request_at = 0.0

    def wait(self) -> None:
        if self.min_interval_sec <= 0:
            return
        with self._lock:
            now = time.monotonic()
            wait_time = self.min_interval_sec - (now - self._last_request_at)
            if wait_time > 0:
                time.sleep(wait_time)
            self._last_request_at = time.monotonic()


# ---------------------------------------------------------------------------
# HTTP-Hilfsfunktionen
# ---------------------------------------------------------------------------

def _create_session() -> requests.Session:
    session = requests.Session()
    session.headers.update(_HEADERS)
    retry = Retry(
        total=3, connect=3, read=3, backoff_factor=1.0,
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=("GET",), raise_on_status=False,
    )
    adapter = HTTPAdapter(max_retries=retry, pool_connections=20, pool_maxsize=20)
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


def _get_text(session: requests.Session, url: str, timeout: int,
              rate_limiter: _RateLimiter | None = None) -> str:
    if rate_limiter:
        rate_limiter.wait()
    response = session.get(url, timeout=timeout)
    response.raise_for_status()
    response.encoding = "utf-8"  # Header ist UTF-8; defensiv gegen latin-1-Raten von requests
    return response.text


def _get_page(session: requests.Session, url: str, timeout: int,
              rate_limiter: _RateLimiter | None = None) -> BeautifulSoup:
    return BeautifulSoup(_get_text(session, url, timeout, rate_limiter), "html.parser")


# ---------------------------------------------------------------------------
# Parsing-Hilfsfunktionen
# ---------------------------------------------------------------------------

def _clean(text: str | None) -> str | None:
    if not text:
        return None
    collapsed = " ".join(text.split())
    return collapsed or None


def _steckbrief(soup: BeautifulSoup) -> dict[str, tuple[str, str | None]]:
    """Liest die Steckbrief-Felder: {Label: (Text, erster Link-href|None)}.

    Struktur je Feld: `<h2|h3 class="…steckbrief-kategorie__headline">Label</h2>` + folgendes
    Geschwister-`<div>` mit dem Wert.
    """
    result: dict[str, tuple[str, str | None]] = {}
    for headline in soup.find_all(["h2", "h3"]):
        classes = headline.get("class") or []
        if "steckbrief-kategorie__headline" not in classes:
            continue
        label = _clean(headline.get_text())
        if not label:
            continue
        value_node = headline.find_next_sibling()
        if value_node is None:
            result[label] = ("", None)
            continue
        link = value_node.find("a", href=True)
        result[label] = (
            _clean(value_node.get_text(" ", strip=True)) or "",
            link["href"] if link else None,
        )
    return result


def _split_tags(value: str | None) -> list[str]:
    if not value:
        return []
    return [tok.strip() for tok in value.split(",") if tok.strip()]


def _map_zielgruppen(foerderberechtigte: str | None) -> list[str]:
    roh = [_ZIELGRUPPE_SIGU.get(tok, tok) for tok in _split_tags(foerderberechtigte)]
    return normalisiere_zielgruppen(roh)


def _map_region(foerdergebiet: str | None) -> list[str]:
    ergebnis: list[str] = []
    for tok in _split_tags(foerdergebiet):
        kanonisch = _REGION_SIGU.get(tok)
        if kanonisch is None and tok in BUNDESLAENDER:
            kanonisch = tok
        if kanonisch is None:
            logger.debug("SIGU: unbekanntes Fördergebiet ignoriert: %r", tok)
            continue
        if kanonisch not in ergebnis:
            ergebnis.append(kanonisch)
    return ergebnis


def _parse_betrag_max(text: str | None) -> float | None:
    """Höchsten Euro-Betrag aus Freitext („Bis zu 20.000€", „max. 2 Mio. EUR", „50.000,- EUR")."""
    if not text:
        return None
    best: float | None = None
    for m in _BETRAG_RE.finditer(text):
        wert = float(m.group(1).replace(".", "").replace(" ", ""))
        if m.group(2):
            wert += float("0." + m.group(2))
        mult = (m.group(3) or "").lower()
        if mult.startswith("mio"):
            wert *= 1_000_000
        elif mult.startswith("mrd"):
            wert *= 1_000_000_000
        best = wert if best is None else max(best, wert)
    return best


def _parse_frist(beschreibung: str | None) -> date | None:
    if not beschreibung:
        return None
    m = _FRIST_RE.search(beschreibung)
    if not m:
        return None
    tag, monat, jahr = int(m.group(2)), int(m.group(3)), int(m.group(4))
    try:
        return date(jahr, monat, tag)
    except ValueError:
        logger.debug("SIGU: unplausibles Fristdatum %s.%s.%s ignoriert", tag, monat, jahr)
        return None


def _frist_text(beschreibung: str | None) -> str | None:
    """Kontext für db_writer: rollierende Antragstellung oder eine erkannte Frist-Textstelle."""
    if not beschreibung:
        return None
    low = beschreibung.lower()
    if any(kw in low for kw in _ROLLING_KEYWORDS):
        return "laufende Antragstellung"
    m = _FRIST_RE.search(beschreibung)
    return _clean(m.group(0)) if m else None


def _foerdergeber(steckbrief: dict[str, tuple[str, str | None]]) -> str:
    # „Ansprechpunkt" ist meist ein sauberer Org-Name; einige Seiten füllen es aber mit ganzen
    # Beschreibungsabsätzen (bis ~700 Zeichen) → als Geber unbrauchbar, daher Längen-Cap.
    ansprechpunkt = steckbrief.get("Ansprechpunkt", ("", None))[0]
    if ansprechpunkt and len(ansprechpunkt) <= 120:
        return ansprechpunkt
    quelle_link = steckbrief.get("Quelle:", ("", None))[1]
    if quelle_link:
        host = urlparse(quelle_link).netloc
        if host:
            return host[4:] if host.startswith("www.") else host
    return "Unbekannt"


# ---------------------------------------------------------------------------
# Detailseite → RawRecord
# ---------------------------------------------------------------------------

def _parse_detail_page(session: requests.Session, url: str, timeout: int,
                       rate_limiter: _RateLimiter | None = None) -> RawRecord:
    soup = _get_page(session, url, timeout=timeout, rate_limiter=rate_limiter)

    h1 = soup.find("h1")
    titel = _clean(h1.get_text()) if h1 else None
    if not titel:
        logger.warning("SIGU-Detailseite ohne erkannten Titel: %s", url)

    sb = _steckbrief(soup)
    beschreibung = sb.get("Kurzzusammenfassung", ("", None))[0] or None

    extra: dict[str, Any] = {}
    for label, key in (
        ("Themenfelder", "themenfelder_sigu"),
        ("Förder- / Finanzierungsart", "foerderart_sigu"),
        ("Supportart", "supportart"),
        ("Supportthema", "supportthema"),
        ("Organisationsphase", "organisationsphase"),
    ):
        werte = _split_tags(sb.get(label, ("", None))[0])
        if werte:
            extra[key] = werte

    hoehe = sb.get("Höhe der Fördersumme", ("", None))[0]
    if hoehe:
        extra["hoehe_foerdersumme"] = hoehe
    quelle_link = sb.get("Quelle:", ("", None))[1]
    if quelle_link:
        extra["quelle_original"] = quelle_link
    ansprechpunkt = sb.get("Ansprechpunkt", ("", None))[0]
    if ansprechpunkt:
        extra["ansprechpunkt"] = ansprechpunkt
    frist_text = _frist_text(beschreibung)
    if frist_text:
        extra["bewerbungsfrist_text"] = frist_text

    return RawRecord(
        titel=titel or "Unbekannt",
        foerdergeber=_foerdergeber(sb),
        quellen_url=url,
        beschreibung=beschreibung,
        region=_map_region(sb.get("Fördergebiet", ("", None))[0]),
        themenfelder=[],    # SIGU-Eigentaxonomie ≠ DSEE-14 → KI-Stufe-2 füllt (Roh in extra)
        foerderarten=[],    # Architektur-Regel: KI-Stufe-2 befüllt dieses Feld
        zielgruppen=_map_zielgruppen(sb.get("Förderberechtigte", ("", None))[0]),
        betrag_max=_parse_betrag_max(hoehe),
        frist=_parse_frist(beschreibung),
        extra=extra,
    )


# ---------------------------------------------------------------------------
# Sitemap → Detail-URLs
# ---------------------------------------------------------------------------

def _collect_detail_urls(sitemap_xml: str) -> list[str]:
    """Programm-URLs aus der foerderfinder-Sitemap (ohne die Archiv-URL /foerderfinder selbst)."""
    urls: list[str] = []
    for loc in re.findall(r"<loc>(.*?)</loc>", sitemap_xml):
        loc = loc.strip()
        if "/foerderfinder/" not in loc:
            continue
        if loc.rstrip("/").endswith("/foerderfinder"):
            continue
        urls.append(loc)
    return list(dict.fromkeys(urls))


def _fetch_one(url: str, timeout: int,
               rate_limiter: _RateLimiter) -> tuple[str, RawRecord | None, str | None]:
    try:
        with _session_scope() as session:
            record = _parse_detail_page(session, url, timeout, rate_limiter)
        return url, record, None
    except requests.RequestException as exc:
        return url, None, f"HTTP-Fehler: {exc}"
    except Exception as exc:
        return url, None, f"Unerwarteter Fehler: {exc}"


# ---------------------------------------------------------------------------
# Hauptklasse
# ---------------------------------------------------------------------------

class SiguCrawler(BaseCrawler):

    @property
    def quelle_info(self) -> QuelleInfo:
        return QuelleInfo(name="SIGU – Förderfinder", url=FOERDERFINDER_URL, typ="static")

    def __init__(self, timeout: int, rate_limit_sec: float, workers: int) -> None:
        self.timeout = max(1, timeout)
        self.rate_limit_sec = max(0.0, rate_limit_sec)
        self.workers = min(max(1, workers), 8)
        self._rate_limiter = _RateLimiter(self.rate_limit_sec)

    def crawl(self) -> list[RawRecord]:
        logger.info("Lade SIGU-Sitemap: %s", SITEMAP_URL)
        try:
            with _session_scope() as session:
                sitemap_xml = _get_text(session, SITEMAP_URL, self.timeout, self._rate_limiter)
        except requests.RequestException:
            logger.exception("SIGU-Sitemap konnte nicht geladen werden: %s", SITEMAP_URL)
            raise

        detail_urls = _collect_detail_urls(sitemap_xml)
        if not detail_urls:
            logger.warning(
                "SIGU-Crawler hat keine Detail-URLs gefunden. "
                "Mögliche Ursache: Sitemap-Struktur (sitemap-post-type-foerderfinder.xml) geändert."
            )
            return []

        logger.info("SIGU: %s Detail-URLs aus Sitemap gesammelt", len(detail_urls))
        records, errors = self._fetch_details(detail_urls)

        if errors:
            error_ratio = len(errors) / len(detail_urls)
            logger.warning(
                "%s von %s SIGU-URLs konnten nicht gescrapt werden (Fehlerquote: %.1f%%)",
                len(errors), len(detail_urls), error_ratio * 100,
            )
            for url, err in errors[:5]:
                logger.warning("SIGU-Fehlerbeispiel: %s — %s", url, err)
            for url, err in errors[5:]:
                logger.debug("SIGU-Fehlerdetails: %s — %s", url, err)

        logger.info(
            "SIGU-Crawl abgeschlossen: %s Detail-URLs, %s Datensätze, %s Fehler",
            len(detail_urls), len(records), len(errors),
        )
        return records

    def _fetch_details(self, urls: list[str]) -> tuple[list[RawRecord], list[tuple[str, str]]]:
        records: list[RawRecord] = []
        errors: list[tuple[str, str]] = []
        total = len(urls)

        logger.info("Starte paralleles Parsen mit %s Worker(s) für %s URLs", self.workers, total)
        with ThreadPoolExecutor(max_workers=self.workers) as executor:
            future_map = {
                executor.submit(_fetch_one, url, self.timeout, self._rate_limiter): url
                for url in urls
            }
            for index, future in enumerate(as_completed(future_map), start=1):
                original_url = future_map[future]
                try:
                    url, record, error = future.result()
                except Exception as exc:
                    errors.append((original_url, f"Thread-Fehler: {exc}"))
                    logger.exception("[%s/%s] THREAD-FEHLER: %s", index, total, original_url)
                    continue

                if record is not None:
                    records.append(record)
                    logger.info("[%s/%s] OK: %s", index, total, url)
                else:
                    errors.append((url, error or "Unbekannter Fehler"))
                    logger.warning("[%s/%s] FEHLER: %s — %s", index, total, url, error)

        return records, errors
