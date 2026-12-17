"""Crawler für die DSEE-Förderdatenbank (foerderdatenbank.d-s-e-e.de)."""
import logging
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import contextmanager
from datetime import date as _date
from threading import Lock
from typing import Any, Iterator
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup, Tag
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from crawler.base import BaseCrawler, QuelleInfo, RawRecord
from utils.taxonomie import normalisiere_themenfelder

logger = logging.getLogger(__name__)

BASE_URL = "https://foerderdatenbank.d-s-e-e.de"

_BUNDESLAENDER = (
    "Baden-Württemberg",
    "Bayern",
    "Berlin",
    "Brandenburg",
    "Bremen",
    "Hamburg",
    "Hessen",
    "Mecklenburg-Vorpommern",
    "Niedersachsen",
    "Nordrhein-Westfalen",
    "Rheinland-Pfalz",
    "Saarland",
    "Sachsen-Anhalt",
    "Sachsen",
    "Schleswig-Holstein",
    "Thüringen",
    "Thueringen",
    "bundesweit",
)

_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Encoding": "gzip, deflate",
    "Connection": "keep-alive",
}

_EXTRA_FIELDS = frozenset([
    "weitere_infos_links", "hinweise_antragstellung",
    "traeger_email", "traeger_webseite", "traeger_telefon",
    "traeger_url", "foerderfaehige_kosten",
    "max_foerdersumme",  # Rohtext, damit ein leeres betrag_max nachvollziehbar bleibt (C-23)
])

_MONATE = {
    "januar": 1, "februar": 2, "märz": 3, "maerz": 3, "april": 4,
    "mai": 5, "juni": 6, "juli": 7, "august": 8,
    "september": 9, "oktober": 10, "november": 11, "dezember": 12,
}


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
            elapsed = now - self._last_request_at
            wait_time = self.min_interval_sec - elapsed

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
        total=3,
        connect=3,
        read=3,
        backoff_factor=1.0,
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=("GET",),
        raise_on_status=False,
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
    return BeautifulSoup(response.text, "html.parser")


# ---------------------------------------------------------------------------
# HTML-Parsing-Hilfsfunktionen
# ---------------------------------------------------------------------------

def _absolute_url(href: str | None) -> str | None:
    if not href:
        return None
    return urljoin(BASE_URL, href)


def _text_or_none(element: Tag | None, *, separator: str = " ") -> str | None:
    if not element:
        return None
    return element.get_text(separator=separator, strip=True) or None


def _has_classes(tag: Tag, required_classes: set[str]) -> bool:
    classes = set(tag.get("class", []))
    return required_classes.issubset(classes)


def _find_one_with_classes(scope: BeautifulSoup | Tag, tag_name: str, required_classes: set[str]) -> Tag | None:
    return scope.find(
        lambda tag: isinstance(tag, Tag)
        and tag.name == tag_name
        and _has_classes(tag, required_classes)
    )


def _join_li_texts(container: Tag | None) -> str | None:
    if not container:
        return None
    items = [li.get_text(strip=True) for li in container.find_all("li") if li.get_text(strip=True)]
    return ", ".join(items) if items else None


def _find_div_label(scope: Tag, label_text: str) -> Tag | None:
    return scope.find("div", string=lambda t: t and label_text in t)


def _find_label_value_text(scope: Tag, label_text: str) -> str | None:
    label = _find_div_label(scope, label_text)
    return _text_or_none(label.find_next("div")) if label else None


def _find_label_value_list(scope: Tag, label_text: str) -> str | None:
    label = _find_div_label(scope, label_text)
    return _join_li_texts(label.find_next("ul")) if label else None


def _find_heading(scope: Tag, tag_name: str, text: str) -> Tag | None:
    return scope.find(tag_name, string=lambda t: t and text in t)


def _split_csv(text: str | None) -> list[str]:
    if not text:
        return []
    return [item.strip() for item in text.split(",") if item.strip()]


def _split_regions(text: str | None) -> list[str]:
    if not text:
        return []

    normalized = " ".join(text.split())
    found: list[str] = []

    for region in _BUNDESLAENDER:
        # Bindestrich-bewusste Wortgrenze: "Sachsen" darf NICHT in "Sachsen-Anhalt" matchen.
        # `\w` allein behandelt "-" als Grenze → nacktes "Sachsen" träfe fälschlich; daher [\w-].
        if re.search(rf"(?<![\w-]){re.escape(region)}(?![\w-])", normalized, flags=re.IGNORECASE):
            value = "Thüringen" if region == "Thueringen" else region
            found.append(value)

    if found:
        return list(dict.fromkeys(found))

    logger.warning("Konnte Regionen nicht zuverlässig parsen: %r", text)
    return [normalized]


def _parse_german_date(text: str | None) -> str | None:
    """Konvertiert deutsches Datum 'TT. Monat JJJJ' oder 'TT.MM.JJJJ' → ISO 'JJJJ-MM-TT'.

    Bei mehreren Fristen wird die nächste künftige gewählt, sonst die letzte.
    Gibt None zurück wenn kein Datum erkannt wird, z.B. bei 'Fortlaufende Förderung'.
    """
    if not text:
        return None

    today = _date.today()
    found: list[_date] = []

    named_month_matches = re.findall(r"(\d{1,2})\.\s*([A-Za-zÄÖÜäöüß]+),?\s+(\d{4})", text)
    for day_s, month_s, year_s in named_month_matches:
        month = _MONATE.get(month_s.lower())
        if month:
            try:
                found.append(_date(int(year_s), month, int(day_s)))
            except ValueError:
                logger.debug("Ungültiges deutsches Datum ignoriert: %s %s %s", day_s, month_s, year_s)

    numeric_matches = re.findall(r"(\d{1,2})\.(\d{1,2})\.(\d{4})", text)
    for day_s, month_s, year_s in numeric_matches:
        try:
            found.append(_date(int(year_s), int(month_s), int(day_s)))
        except ValueError:
            logger.debug("Ungültiges numerisches Datum ignoriert: %s.%s.%s", day_s, month_s, year_s)

    if not found:
        return None

    future = [d for d in found if d >= today]
    return (min(future) if future else max(found)).isoformat()


def _extract_section_after_h3(h3_tag: Tag) -> str | None:
    """Extrahiert den Text aller Elemente nach einem H3 bis zum nächsten H3."""
    parts: list[str] = []
    for el in h3_tag.find_next_siblings():
        if getattr(el, "name", None) == "h3":
            break
        if hasattr(el, "get_text"):
            text = el.get_text(separator=" ", strip=True)
            if text:
                parts.append(text)
    return "\n".join(parts) or None


_ZAHL = r"\d+(?:\.\d{3})*(?:,\d+)?"
_BETRAG_MIT_WAEHRUNG = re.compile(
    rf"({_ZAHL})\s*(?:,-\s*)?(?:€|euro\b|eur\b)|(?:€|eur\b)\s*({_ZAHL})", re.IGNORECASE
)
_JAHRESZAHL = re.compile(r"^(?:19|20)\d\d$")
# Ein Monatssatz ist kein Höchstbetrag: als betrag_max würde er Matching und Eignungsprüfung
# in die Irre führen (C-23: „630 € pro Projektmonat“). Dann lieber leer, Rohtext bleibt in extra.
_ZEITSATZ = re.compile(r"\b(?:pro|je)\s+(?:projekt)?(?:monat|tag)\b|\bmonatlich|\btäglich", re.IGNORECASE)


def _als_zahl(text: str) -> float | None:
    try:
        return float(text.replace(".", "").replace(",", "."))
    except ValueError:
        return None


def _parse_betrag_max(text: str | None) -> float | None:
    """Extrahiert den höchsten Euro-Betrag aus deutschem Freitext.

    "5.000 Euro" → 5000.0 | "3.000 bis 5.000 €" → 5000.0
    Zahlen mit Währungszeichen haben Vorrang; ohne Währung zählen Jahreszahlen nicht
    („Fördersatz 2024“ war als 2024 € gelesen worden, C-23). Monats- oder Tagessätze → None.
    """
    if not text or text.strip().lower() in ("nan", ""):
        return None
    if _ZEITSATZ.search(text):
        return None
    mit_waehrung = [z for m in _BETRAG_MIT_WAEHRUNG.finditer(text) if (z := _als_zahl(m.group(1) or m.group(2)))]
    if mit_waehrung:
        return max(mit_waehrung)
    ohne = [z for t in re.findall(_ZAHL, text) if not _JAHRESZAHL.match(t) and (z := _als_zahl(t))]
    return max(ohne) if ohne else None


# ---------------------------------------------------------------------------
# Parsing der Detailseite — gibt direkt RawRecord zurück
# ---------------------------------------------------------------------------

def _parse_description_block(desc_block: Tag) -> dict[str, Any]:
    result: dict[str, Any] = {
        "beschreibung": _text_or_none(desc_block, separator="\n"),
    }
    ziel_h3 = _find_heading(desc_block, "h3", "Zielgruppen")
    if ziel_h3:
        result["zielgruppen_bedingungen"] = _extract_section_after_h3(ziel_h3)

    hinweis_h3 = _find_heading(desc_block, "h3", "Hinweise zur Antragstellung")
    if hinweis_h3:
        result["hinweise_antragstellung"] = _extract_section_after_h3(hinweis_h3)

    weitere_h3 = _find_heading(desc_block, "h3", "Weitere Informationen")
    if weitere_h3:
        next_ul = weitere_h3.find_next("ul")
        if next_ul:
            links = [
                absolute
                for a in next_ul.find_all("a", href=True)
                if (absolute := _absolute_url(a.get("href")))
            ]
            result["weitere_infos_links"] = ", ".join(links) if links else None

    return result


def _parse_aside_block(aside: Tag) -> dict[str, Any]:
    return {
        "regionen": _find_label_value_text(aside, "Regionen"),
        "engagementbereiche": _find_label_value_list(aside, "Engagementbereiche"),
        "foerderfaehige_kosten": _find_label_value_list(aside, "Förderfähige Kosten"),
        "max_foerdersumme": _find_label_value_text(aside, "Max. Fördersumme"),
        "bewerbungsfrist": _find_label_value_text(aside, "Bewerbungsfrist"),
    }


def _parse_traeger_block(inst_block: Tag) -> dict[str, Any]:
    result: dict[str, Any] = {}
    h2 = inst_block.find("h2", class_="mb-8 font-bold text-2xl")
    inst_link = h2.find("a", href=True) if h2 else None
    if inst_link:
        result["traeger_name"] = _text_or_none(inst_link)
        result["traeger_url"] = _absolute_url(inst_link.get("href"))

    grid = inst_block.find("div", class_="grid")
    if not grid:
        return result

    for label, key, tag in [
        ("E-Mail", "traeger_email", "a"),
        ("Webseite", "traeger_webseite", "a"),
        ("Telefon", "traeger_telefon", "p"),
    ]:
        h3 = _find_heading(grid, "h3", label)
        if h3:
            result[key] = _text_or_none(h3.find_next(tag, href=True) if tag == "a" else h3.find_next(tag))

    return result


def _parse_detail_page(
        session: requests.Session,
        url: str,
        timeout: int,
        rate_limiter: _RateLimiter | None = None,
) -> RawRecord:
    soup = _get_page(session, url, timeout=timeout, rate_limiter=rate_limiter)
    data: dict[str, Any] = {}

    title = _find_one_with_classes(soup, "h1", {"font-bold", "text-2xl"})
    data["titel"] = _text_or_none(title)

    desc_block = _find_one_with_classes(soup, "div", {"prose", "text-lg"})
    if desc_block:
        data.update(_parse_description_block(desc_block))

    aside = soup.find("aside")
    if aside:
        data.update(_parse_aside_block(aside))

    inst_block = _find_one_with_classes(soup, "div", {"border-2", "rounded-lg", "border-gray"})
    if inst_block:
        data.update(_parse_traeger_block(inst_block))

    if not data.get("titel"):
        logger.warning("DSEE-Detailseite ohne erkannten Titel: %s", url)

    if not data.get("traeger_name"):
        logger.warning("DSEE-Detailseite ohne erkannten Fördergeber/Träger: %s", url)

    betrag_max = _parse_betrag_max(data.get("max_foerdersumme"))

    frist_iso = _parse_german_date(data.get("bewerbungsfrist"))
    frist = _date.fromisoformat(frist_iso) if frist_iso else None

    zielgruppen_text = data.get("zielgruppen_bedingungen")

    extra = {k: data[k] for k in _EXTRA_FIELDS if data.get(k)}
    # C4: Frist-Rohtext erhalten. Der geparste `frist`-Wert ist None sowohl bei
    # rollierenden Programmen ("Fortlaufende Förderung", "jederzeit") als auch wenn
    # gar kein Datum erkannt wurde — der Rohtext lässt diese Fälle später regelbasiert
    # unterscheiden (antragsstatus-Ableitung, S3) ohne LLM.
    if data.get("bewerbungsfrist"):
        extra["bewerbungsfrist_text"] = data["bewerbungsfrist"]

    return RawRecord(
        titel=data.get("titel") or "Unbekannt",
        foerdergeber=data.get("traeger_name") or "Unbekannt",
        quellen_url=url,
        beschreibung=data.get("beschreibung"),
        region=_split_regions(data.get("regionen")),
        # DSEE-Engagementbereiche sind das kontrollierte Themenfeld-Vokabular — direkt
        # normieren ("Sonstiges"/Unbekanntes raus). Keine qwen-Extraktion mehr nötig.
        themenfelder=normalisiere_themenfelder(_split_csv(data.get("engagementbereiche"))),
        foerderarten=[],  # KI (Stufe 2) befüllt — DSEE liefert hier nur förderfähige Kosten
        zielgruppen=[zielgruppen_text] if zielgruppen_text else [],
        betrag_max=betrag_max,
        frist=frist,
        extra=extra,
    )


def _detect_max_page(soup: BeautifulSoup) -> int:
    """Liest die höchste Seitenzahl aus den Pagination-Links aus.

    Sucht alle <a href="/p{n}">-Links und gibt das Maximum zurück.
    Gibt 1 zurück wenn keine Pagination vorhanden ist.
    """
    max_page = 1
    for a in soup.find_all("a", href=True):
        match = re.search(r"/p(\d+)", str(a["href"]))
        if match:
            max_page = max(max_page, int(match.group(1)))
    return max_page


def _collect_urls_from_soup(soup: BeautifulSoup) -> list[str]:
    urls: list[str] = []
    for link in soup.find_all("a", href=True):
        link_text = link.get_text(" ", strip=True)
        if "Mehr Informationen" not in link_text:
            continue

        full_url = _absolute_url(link.get("href"))
        if full_url:
            urls.append(full_url)

    return urls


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

class DseeCrawler(BaseCrawler):

    @property
    def quelle_info(self) -> QuelleInfo:
        return QuelleInfo(name="DSEE Förderdatenbank", url=BASE_URL, typ="static")

    def __init__(
            self,
            region_ids: list[int],
            pages: int,
            timeout: int,
            rate_limit_sec: float,
            workers: int,
    ) -> None:
        if not region_ids:
            raise ValueError("DseeCrawler braucht mindestens eine region_id (siehe crawler/config.py)")
        self.region_ids = list(region_ids)
        self.pages = max(1, pages)
        self.timeout = max(1, timeout)
        self.rate_limit_sec = max(0.0, rate_limit_sec)
        self.workers = min(max(1, workers), 8)
        self._rate_limiter = _RateLimiter(self.rate_limit_sec)

    def crawl(self) -> list[RawRecord]:
        with _session_scope() as session:
            detail_urls = self._collect_urls(session)

        if not detail_urls:
            logger.warning(
                "DSEE-Crawler hat keine Detail-URLs gefunden. "
                "Mögliche Ursache: HTML-Struktur geändert oder Region(en) ohne Ergebnisse (region_ids=%s).",
                self.region_ids,
            )
            return []

        records, errors = self._fetch_details(detail_urls)

        if errors:
            error_ratio = len(errors) / len(detail_urls)
            logger.warning(
                "%s von %s DSEE-URLs konnten nicht gescrapt werden (Fehlerquote: %.1f%%)",
                len(errors),
                len(detail_urls),
                error_ratio * 100,
            )

            for url, err in errors[:5]:
                logger.warning("DSEE-Fehlerbeispiel: %s — %s", url, err)

            for url, err in errors[5:]:
                logger.debug("DSEE-Fehlerdetails: %s — %s", url, err)

            if not records:
                logger.error(
                    "DSEE-Crawler hat trotz %s gefundener URLs keinen einzigen Datensatz erzeugt.",
                    len(detail_urls),
                )

        logger.info(
            "DSEE-Crawl abgeschlossen: %s Detail-URLs, %s Datensätze, %s Fehler",
            len(detail_urls),
            len(records),
            len(errors),
        )

        return records

    def _collect_urls(self, session: requests.Session) -> list[str]:
        """Sammelt Detail-URLs über ALLE konfigurierten Regionen und dedupliziert.

        Wichtig für das Single-System-für-mehrere-Regionen-Modell (Option B): Die
        Vereinigung aller Regionen bildet die Basis — so deaktiviert die inaktiv-Logik
        in db_writer nur Programme, die in KEINER konfigurierten Region mehr vorkommen.
        Bundesweite Programme erscheinen in mehreren Regionen und werden hier per URL
        dedupliziert (eine Zeile).
        """
        alle_urls: list[str] = []
        for region_id in self.region_ids:
            alle_urls.extend(self._collect_urls_for_region(session, region_id))

        unique = list(dict.fromkeys(alle_urls))
        logger.info(
            "Detail-URLs gesamt über %s Region(en) %s: %s (vor Dedup: %s)",
            len(self.region_ids), self.region_ids, len(unique), len(alle_urls),
        )
        return unique

    def _collect_urls_for_region(self, session: requests.Session, region_id: int) -> list[str]:
        # Seite 1 laden und maximale Seitenzahl aus Pagination auslesen
        first_url = f"{BASE_URL}?q=&regionen[]={region_id}"
        logger.info("Lade DSEE-Startseite für Region %s: %s", region_id, first_url)

        try:
            first_soup = _get_page(session, first_url, self.timeout, self._rate_limiter)
        except requests.RequestException:
            logger.exception("DSEE-Startseite konnte nicht geladen werden: %s", first_url)
            raise

        total_pages = _detect_max_page(first_soup)
        pages_to_crawl = min(self.pages, total_pages)
        logger.info("Region %s: %s Seiten gefunden — crawle %s", region_id, total_pages, pages_to_crawl)

        urls: list[str] = _collect_urls_from_soup(first_soup)

        for page in range(2, pages_to_crawl + 1):
            url = f"{BASE_URL}/p{page}?q=&regionen[]={region_id}"
            logger.info("Region %s — Übersichtsseite %s/%s: %s", region_id, page, pages_to_crawl, url)

            try:
                soup = _get_page(session, url, self.timeout, self._rate_limiter)
            except requests.RequestException as exc:
                logger.warning("DSEE-Übersichtsseite konnte nicht geladen werden: %s — %s", url, exc)
                continue

            urls.extend(_collect_urls_from_soup(soup))

        logger.info("Region %s: %s Detail-URLs gesammelt", region_id, len(urls))
        return urls

    def _fetch_details(
            self, urls: list[str]
    ) -> tuple[list[RawRecord], list[tuple[str, str]]]:
        records: list[RawRecord] = []
        errors: list[tuple[str, str]] = []
        total = len(urls)

        if total == 0:
            logger.warning("Keine DSEE-Detail-URLs zum Parsen vorhanden.")
            return records, errors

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
