"""Crawler für das Deutsche Stiftungszentrum (deutsches-stiftungszentrum.de/foerderung).

Konzeptioneller Grenzfall (wie crawler/foerderalternativen.py / crawler/engagementpreis.py,
CLAUDE.md-Regel 3/4): Die Einträge sind **Stiftungen** (Förderer), die das DSZ treuhänderisch
administriert — keine strukturierten Einzel-Förderprogramme. Viele Stiftungen sind rein operativ
tätig und nehmen gar keine Anträge entgegen. Sie werden trotzdem im `foerderprogramme`-Modell
geführt; der KI-Vorfilter (Stufe 1) bleibt aktiv und entscheidet je Eintrag über Relevanz (daher
NICHT in `vorfilter_skip_quellen`).

Eigenständigkeit (bewusst, kein verfrühtes DRY): Die HTTP-/Parse-Helfer sind hier kopiert und
NICHT aus crawler/dsee.py importiert.

Technische Eigenheiten der Quelle (Analyse 2026-06-12):
- Drupal-10-Seite, serverseitig gerendert — `requests`+`bs4` reichen, KEIN JS, KEIN Bot-Schutz.
- Übersicht `/foerderung`: EINE A-Z-Seite ohne Paginierung mit ~518 Einträgen, jeder ein Link auf
  eine Detailseite `/stiftungen/<slug>` (`ul.list > li.item > a`).
- Detailseite: Abschnitte als `div.grid-container`, je mit einer Headline-Zeile
  (`h3.headline`) + Inhaltszeilen (`div.row.wide-text`). Relevante Sektionen:
  „Förderschwerpunkte" (Hauptbeschreibung), „Antragstellung", „Mehr Info" (Website-Link),
  „Download". Seitenvermögen/-volumen liegen separat in `.volume__item`.
- Bewusste Mapping-Abweichungen (CLAUDE.md-Regel 3): `foerdergeber` = die Stiftung selbst (DSZ ist
  nur administrierende Stelle); `betrag_max` bleibt None, weil „Fördervolumen" das jährliche
  Gesamtvolumen der Stiftung ist, NICHT die maximale Einzelförderung (→ `extra["foerdervolumen"]`);
  `region`/`themenfelder`/`zielgruppen` bleiben leer (kein strukturiertes Quellfeld) — KI-Stufe-2
  füllt themenfelder.
"""
import logging
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import contextmanager
from threading import Lock
from typing import Any, Iterator
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup, Tag
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from crawler.base import BaseCrawler, QuelleInfo, RawRecord

logger = logging.getLogger(__name__)

BASE_URL = "https://www.deutsches-stiftungszentrum.de"
FOERDERUNG_URL = f"{BASE_URL}/foerderung"

_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Encoding": "gzip, deflate",
    "Connection": "keep-alive",
}

# Rollierende Antragstellung — taucht eines dieser Keywords im Antragstellungs-Text auf, wird er
# als extra["bewerbungsfrist_text"] abgelegt, damit db_writer regelbasiert antragsstatus="offen"
# ableitet (sonst "unbekannt").
_ROLLING_KEYWORDS = (
    "fortlaufend", "jederzeit", "laufend", "kontinuierlich",
    "ganzjährig", "rollierend", "keine frist", "ohne frist",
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


def _get_page(
        session: requests.Session,
        url: str,
        timeout: int,
        rate_limiter: _RateLimiter | None = None,
) -> BeautifulSoup:
    if rate_limiter:
        rate_limiter.wait()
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


def _section_grid(soup: BeautifulSoup, label: str) -> Tag | None:
    """Findet den `div.grid-container` einer Sektion anhand ihrer `h3.headline`-Überschrift."""
    for h3 in soup.select("h3.headline"):
        if _clean(h3.get_text()) == label:
            return h3.find_parent("div", class_="grid-container")
    return None


def _section_text(soup: BeautifulSoup, label: str) -> str | None:
    """Inhaltstext einer Sektion (ohne die Überschriften-Zeile selbst)."""
    grid = _section_grid(soup, label)
    if grid is None:
        return None
    parts: list[str] = []
    for row in grid.find_all("div", class_="row", recursive=False):
        if row.find("h3", class_="headline"):  # Überschriften-Zeile überspringen
            continue
        text = _clean(row.get_text(" ", strip=True))
        if text:
            parts.append(text)
    return " ".join(parts) or None


def _intro_text(soup: BeautifulSoup) -> str | None:
    """Einleitender Stiftungs-Text: der erste `grid-container` MIT Text vor der ersten Sektion
    (`h3.headline`).

    Seit dem Seitenumbau (Crawl 2026-11-03, D-27) steht ganz oben ein leerer grid-container; vorher
    war der erste Container die Einleitung. Der letzte headline-lose Container ist der Footer
    (Datenschutz/Impressum). Ohne jede Sektion (Stub-Seiten) wird er darum ausgenommen."""
    container = soup.select("div.grid-container")
    vor_sektionen: list[Tag] = []
    for grid in container:
        if grid.select_one("h3.headline"):
            break
        vor_sektionen.append(grid)
    else:
        vor_sektionen = vor_sektionen[:-1]
    for grid in vor_sektionen:
        text = _clean(grid.get_text(" ", strip=True))
        if text:
            return text
    return None


def _volume_items(soup: BeautifulSoup) -> dict[str, str]:
    """Liest die Kennzahl-Kacheln (`.volume__item`): Stiftungsvermögen, Fördervolumen, …"""
    result: dict[str, str] = {}
    for item in soup.select(".volume__item"):
        label = _clean(_label_text(item.select_one("h3")))
        body = _clean(_label_text(item.select_one(".volume__body")))
        if label and body:
            result[label] = body
    return result


def _label_text(el: Tag | None) -> str | None:
    return el.get_text(" ", strip=True) if el is not None else None


def _kontakt_text(soup: BeautifulSoup) -> str | None:
    """Volltext des Kontakt-Blocks (Stiftungsmanager:in, DSZ-Regionalbüro, Telefon)."""
    for h2 in soup.find_all("h2"):
        if _clean(h2.get_text()) == "Kontakt":
            block = h2.find_parent("div", class_="grid-container") or h2.parent
            return _clean(block.get_text(" ", strip=True))
    return None


def _mehr_info_links(soup: BeautifulSoup) -> list[dict[str, str]]:
    """Externe Links aus „Mehr Info"/„Download" (Stiftungs-Website, Programm-/Award-Seiten)."""
    links: list[dict[str, str]] = []
    seen: set[str] = set()
    for label in ("Mehr Info", "Download"):
        grid = _section_grid(soup, label)
        if grid is None:
            continue
        for a in grid.select("a[href]"):
            href = a.get("href")
            if not href or href in seen:
                continue
            seen.add(href)
            links.append({"url": href, "text": _clean(a.get_text(" ", strip=True)) or ""})
    return links


def _title_tag_name(soup: BeautifulSoup) -> str | None:
    """Stiftungsname aus dem `<title>` ('<Name> | Deutsches Stiftungszentrum') — Fallback für
    Stub-Detailseiten ohne `h1`."""
    raw = _clean(soup.title.get_text()) if soup.title else None
    if not raw:
        return None
    return _clean(raw.split("|", 1)[0])


def _frist_extra(antragstellung: str | None) -> dict[str, Any]:
    """Legt den Antragstellungs-Text als bewerbungsfrist_text ab, wenn er rollierende
    Antragstellung signalisiert → db_writer leitet daraus antragsstatus='offen' ab."""
    if antragstellung and any(kw in antragstellung.lower() for kw in _ROLLING_KEYWORDS):
        return {"bewerbungsfrist_text": antragstellung}
    return {}


# ---------------------------------------------------------------------------
# Detailseite → RawRecord
# ---------------------------------------------------------------------------

def _parse_detail_page(
        session: requests.Session,
        url: str,
        timeout: int,
        rate_limiter: _RateLimiter | None = None,
) -> RawRecord:
    soup = _get_page(session, url, timeout=timeout, rate_limiter=rate_limiter)

    h1s = soup.find_all("h1")
    titel = _clean(_label_text(h1s[-1])) if h1s else None
    if not titel:
        # Stub-Seiten ohne h1: Name steht im <title> ("<Name> | Deutsches Stiftungszentrum").
        titel = _title_tag_name(soup)
    if not titel:
        logger.warning("DSZ-Detailseite ohne erkannten Titel: %s", url)

    intro = _intro_text(soup)
    schwerpunkte = _section_text(soup, "Förderschwerpunkte")
    beschreibung = " ".join(p for p in (intro, schwerpunkte) if p) or None

    antragstellung = _section_text(soup, "Antragstellung")

    extra: dict[str, Any] = _frist_extra(antragstellung)
    if antragstellung:
        extra["antragstellung"] = antragstellung
    volumen = _volume_items(soup)
    for label, key in (("Stiftungsvermögen", "stiftungsvermoegen"), ("Fördervolumen", "foerdervolumen")):
        if volumen.get(label):
            extra[key] = volumen[label]
    kontakt = _kontakt_text(soup)
    if kontakt:
        extra["kontakt"] = kontakt
    links = _mehr_info_links(soup)
    if links:
        extra["weitere_links"] = links

    return RawRecord(
        titel=titel or "Unbekannt",
        # Die Stiftung selbst ist der Geber; das DSZ ist nur administrierende Stelle.
        foerdergeber=titel or "Unbekannt",
        quellen_url=url,
        beschreibung=beschreibung,
        region=[],          # Quelle nennt keine Förderregion (Regionalbüro = DSZ-Verwaltung)
        themenfelder=[],    # kein kontrolliertes Quellvokabular → KI-Stufe-2 füllt
        foerderarten=[],    # Architektur-Regel: KI-Stufe-2 befüllt dieses Feld
        zielgruppen=[],     # kein strukturiertes Quellfeld
        betrag_max=None,    # „Fördervolumen" ≠ max. Einzelförderung → extra["foerdervolumen"]
        frist=None,         # kein strukturiertes Fristdatum auf der Quelle
        extra=extra,
    )


# ---------------------------------------------------------------------------
# Übersichtsseite → Detail-URLs
# ---------------------------------------------------------------------------

def _collect_detail_urls(soup: BeautifulSoup) -> list[str]:
    """Sammelt die Detail-URLs der A-Z-Liste (`ul.list > li.item > a`) und dedupliziert."""
    urls: list[str] = []
    for a in soup.select("ul.list li.item a[href]"):
        href = a.get("href")
        if not href:
            continue
        absolute = urljoin(BASE_URL, href)
        # Nur Stiftungs-Detailseiten (defensiv gegen fremde Links in der Liste).
        if urlparse(absolute).path.startswith("/stiftungen/"):
            urls.append(absolute)
    return list(dict.fromkeys(urls))


def _fetch_one(
        url: str,
        timeout: int,
        rate_limiter: _RateLimiter,
) -> tuple[str, RawRecord | None, str | None]:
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

class DszCrawler(BaseCrawler):

    @property
    def quelle_info(self) -> QuelleInfo:
        return QuelleInfo(name="Deutsches Stiftungszentrum", url=FOERDERUNG_URL, typ="static")

    def __init__(self, timeout: int, rate_limit_sec: float, workers: int) -> None:
        self.timeout = max(1, timeout)
        self.rate_limit_sec = max(0.0, rate_limit_sec)
        self.workers = min(max(1, workers), 8)
        self._rate_limiter = _RateLimiter(self.rate_limit_sec)

    def crawl(self) -> list[RawRecord]:
        logger.info("Lade DSZ-Übersichtsseite: %s", FOERDERUNG_URL)
        try:
            with _session_scope() as session:
                soup = _get_page(session, FOERDERUNG_URL, self.timeout, self._rate_limiter)
        except requests.RequestException:
            logger.exception("DSZ-Übersichtsseite konnte nicht geladen werden: %s", FOERDERUNG_URL)
            raise

        detail_urls = _collect_detail_urls(soup)
        if not detail_urls:
            logger.warning(
                "DSZ-Crawler hat keine Detail-URLs gefunden. "
                "Mögliche Ursache: A-Z-Liste (ul.list li.item) hat sich geändert."
            )
            return []

        logger.info("DSZ: %s Detail-URLs gesammelt", len(detail_urls))
        records, errors = self._fetch_details(detail_urls)

        if errors:
            error_ratio = len(errors) / len(detail_urls)
            logger.warning(
                "%s von %s DSZ-URLs konnten nicht gescrapt werden (Fehlerquote: %.1f%%)",
                len(errors), len(detail_urls), error_ratio * 100,
            )
            for url, err in errors[:5]:
                logger.warning("DSZ-Fehlerbeispiel: %s — %s", url, err)
            for url, err in errors[5:]:
                logger.debug("DSZ-Fehlerdetails: %s — %s", url, err)

        logger.info(
            "DSZ-Crawl abgeschlossen: %s Detail-URLs, %s Datensätze, %s Fehler",
            len(detail_urls), len(records), len(errors),
        )
        return records

    def _fetch_details(
            self, urls: list[str]
    ) -> tuple[list[RawRecord], list[tuple[str, str]]]:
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