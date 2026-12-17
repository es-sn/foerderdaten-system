"""Crawler für die Preislandschaft des Deutschen Engagementpreises
(deutscher-engagementpreis.de/preiselandschaft).

Konzeptioneller Grenzfall: Die Einträge sind Engagement-PREISE (Auszeichnungen /
Wettbewerbe mit Preisgeld + Bewerbungsfrist), keine klassischen Förderprogramme.
Sie werden aber im selben `foerderprogramme`-Modell geführt; der KI-Vorfilter
(Stufe 1) entscheidet je Eintrag, ob er als förderrelevant gilt.

Eigenständigkeit (bewusst, kein verfrühtes DRY): Die HTTP-/Parse-Helfer sind hier
kopiert und NICHT aus crawler/dsee.py importiert. Eine spätere Extraktion gemeinsamer
Helfer ist ein eigenes Folge-AP.

Technische Eigenheiten der Quelle:
- Serverseitig gerendert (requests reicht, kein JS/Playwright).
- Paginierung offset-basiert mit TYPO3-`cHash`-Sicherheitstoken — der cHash ist nicht
  berechenbar, daher wird der vom Server gelieferte "nächste Seite"-Link verfolgt.
- Detailseiten nutzen ein konsistentes Label-Muster
  `<li><strong>Label[:]</strong><span>Wert</span></li>` in zwei Listen
  (`awards-detail__info-list`, `awards-detail__application-list`).
"""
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
from utils.taxonomie import normalisiere_themenfelder, normalisiere_zielgruppen

logger = logging.getLogger(__name__)

BASE_URL = "https://www.deutscher-engagementpreis.de"
LIST_PATH = "/preiselandschaft"

# Serverseitiger Regionsfilter der Uebersicht (TYPO3-Extension `tx_epawards_list`). Die
# Werte stammen aus dem `country`-Select der Seite; die Zuordnung ist am 2026-09-10 gegen
# den Bestand geprueft und stimmt datensatzgenau. Welche Regionen aktiv sind, entscheidet
# `dep_region_ids` in `crawler/config.py`.
REGION_FILTER = {
    "Baden-Württemberg": 1, "Bayern": 2, "Berlin": 3, "Brandenburg": 4, "Bremen": 5,
    "bundesweit": 6, "europaweit": 7, "Hamburg": 8, "Hessen": 9,
    "Mecklenburg-Vorpommern": 10, "Niedersachsen": 11, "Nordrhein-Westfalen": 12,
    "Rheinland-Pfalz": 13, "Saarland": 14, "Sachsen": 15, "Sachsen-Anhalt": 16,
    "Schleswig-Holstein": 17, "Thüringen": 18, "weltweit": 19,
}
_REGION_NAME = {v: k for k, v in REGION_FILTER.items()}

# Auswahlwerte des `limit`-Selects. Andere Werte ignoriert die Quelle.
_LIST_LIMITS = (20, 50, 100)
_LIST_LIMIT_DEFAULT = 20

# Geografischer Geltungsbereich: 16 Bundesländer + überregionale Stufen.
# Reihenfolge wichtig: "Sachsen-Anhalt" vor "Sachsen" ist hier irrelevant, weil die
# bindestrich-bewusste Regex (siehe _split_regions) "Sachsen" nicht in "Sachsen-Anhalt"
# matchen lässt; trotzdem analog zu DSEE gepflegt.
_GELTUNGSBEREICHE = (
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
    "europaweit",
    "weltweit",
)

_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Encoding": "gzip, deflate",
    "Connection": "keep-alive",
}

_MONATE = {
    "januar": 1, "februar": 2, "märz": 3, "maerz": 3, "april": 4,
    "mai": 5, "juni": 6, "juli": 7, "august": 8,
    "september": 9, "oktober": 10, "november": 11, "dezember": 12,
}

# Application-Liste: Label → extra-Schlüssel (nur Freitext-/Zusatzfelder, die nicht
# direkt auf ein RawRecord-Kernfeld gemappt werden). Diese landen in begleitdokumente.
_APP_EXTRA_LABELS = {
    "Erläuterungen zum Geltungsbereich": "geltungsbereich_erlaeuterung",
    "Erläuterungen zu Preisgeld und Anerkennung": "preisgeld_erlaeuterung",
    "Teilnahmevoraussetzungen": "teilnahmevoraussetzungen",
    "Bewerbungsprozess": "bewerbungsprozess",
    "Formen der Anerkennung": "formen_der_anerkennung",
    "Start der Bewerbungsphase (Bewerbungsfrist)": "start_bewerbungsphase",
    "Nächste Preisverleihung": "naechste_preisverleihung",
    "Bekanntgabe der Preistragenden": "bekanntgabe_preistragende",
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
    # Defensiv: Falls eine Antwort ausnahmsweise keinen charset-Header liefert, rät
    # requests latin-1 → Umlaute kaputt. UTF-8 ist hier immer korrekt.
    response.encoding = "utf-8"
    return BeautifulSoup(response.text, "html.parser")


# ---------------------------------------------------------------------------
# HTML-Parsing-Hilfsfunktionen
# ---------------------------------------------------------------------------

def _absolute_url(href: str | None) -> str | None:
    if not href:
        return None
    return urljoin(BASE_URL, href)


def _clean(text: str | None) -> str | None:
    """Kollabiert Whitespace (die Spans enthalten viele Zeilenumbrüche/Einrückungen)."""
    if not text:
        return None
    collapsed = " ".join(text.split())
    return collapsed or None


def _text_or_none(element: Tag | None, *, separator: str = " ") -> str | None:
    if not element:
        return None
    return element.get_text(separator=separator, strip=True) or None


def _find_ul(soup: BeautifulSoup | Tag, css_class: str) -> Tag | None:
    return soup.find("ul", class_=lambda c, cl=css_class: bool(c) and cl in c)


def _build_label_dict(ul: Tag | None) -> dict[str, str]:
    """Baut aus <li><strong>Label[:]</strong><Wert></li> ein Label→Wert-Dict.

    Der Doppelpunkt am Label-Ende (info-list: "Ausrichter:in:") wird abgeschnitten,
    application-list-Labels haben keinen.

    Zwei Eigenheiten der Quelle, die beide zu falschen Werten geführt haben (D-13):

    1. **Datumswerte stehen in `<strong class="ep-badge">`, nicht in `<span>`.**
       Wurde nur `<span>` als Wertträger akzeptiert, fiel der Parser auf den
       li-Gesamttext zurück — das Label landete mit im Wert ("Start der
       Bewerbungsphase (Bewerbungsfrist) 30. Januar 2026").
    2. **Die `<li>` sind teilweise nicht geschlossen.** Der Parser verschachtelt sie
       dann, und ein rekursives `find("span")` holt den Wert des KIND-Elements:
       „Ende der Bewerbungsphase" bekam so das Datum der „Bekanntgabe der
       Preistragenden". Deshalb wird ausschließlich unter den direkten Geschwistern
       des Labels gesucht und bei einem verschachtelten `<li>` abgebrochen.
    """
    result: dict[str, str] = {}
    if not ul:
        return result

    for li in ul.find_all("li"):
        strong = li.find("strong", recursive=False)
        if not strong:
            continue
        label = strong.get_text(strip=True).rstrip(":").strip()

        # Alles einsammeln, was NACH dem Label und VOR einem verschachtelten <li> steht.
        # Deckt beide Schreibweisen der Quelle ab: Wert in <span>/<strong class="ep-badge">
        # und Wert als blanker Text ("Noch nicht bekannt").
        teile: list[str] = []
        for geschwister in strong.next_siblings:
            name = getattr(geschwister, "name", None)
            if name == "li":
                break
            text = geschwister.get_text(" ", strip=True) if name else str(geschwister).strip()
            if text:
                teile.append(text)
        value = _clean(" ".join(teile))

        if label and value and label not in result:
            result[label] = value
    return result


def _split_csv(text: str | None) -> list[str]:
    if not text:
        return []
    return [item.strip() for item in text.split(",") if item.strip()]


# Das Quellfeld „Zielgruppe" ist ein freies Textfeld: Manche Redaktionen tragen dort eine
# Aufzählung ein („Vereine, Verbände"), andere ganze Absätze mit Teilnahmebedingungen.
# Ungefiltert landeten so 137 Prosa-Einträge im Bestand, teils über 2.000 Zeichen (C-11).
_ZIELGRUPPE_MAX_AUFZAEHLUNG = 120
# „Engagierte Bürgerinnen und Bürger" ist mit vier Wörtern der längste echte Wert im Bestand.
_ZIELGRUPPE_MAX_WOERTER = 4
# Ein finites Verb verrät den Satz auch dort, wo er kurz ist und ohne Punkt endet
# („Teilnehmen können Vereine, Verbände sowie Kindergärten"). Wortgrenzen sind Pflicht,
# sonst trifft „ist" mitten in einem Zielgruppennamen.
_SATZ_MARKER = re.compile(
    r"\b(kann|können|ist|sind|wird|werden|muss|müssen|richtet|richten|"
    r"bewerben|teilnehmen|vorgeschlagen|vergeben|ausgezeichnet)\b",
    re.IGNORECASE,
)


def _ist_zielgruppen_fragment(teil: str) -> bool:
    """Sieht das Komma-Fragment nach einer Zielgruppe aus statt nach einem Satzteil?

    Zwei Merkmale reichen im Deutschen: Eine Zielgruppe ist ein Substantiv, beginnt also
    groß („Vereine"), und sie ist kurz. Ein angehängter Nebensatz verrät sich durch beides
    („die die Kulturlandschaft bereichern", „sowie Projekte oder Initiativen").
    """
    if not teil or not teil[0].isupper():
        return False
    return len(teil.split()) <= _ZIELGRUPPE_MAX_WOERTER


def _zielgruppen_aus_freitext(text: str | None) -> list[str]:
    """Übernimmt das Feld nur, wenn es eine Aufzählung ist — sonst gar nicht.

    ⚠️ Aus Fließtext die bekannten Begriffe herauszufischen wurde gemessen und **verworfen**:
    Bei „Bewerben können sich Kommunen, die gemeinsam mit Migrantenorganisationen …" entstünde
    daraus `Vereine, Verbände`, obwohl Kommunen gemeint sind. Ein erfundener Org-Typ ist teuer,
    weil die Org-Typ-Achse in Matching-Stufe 1 **ausschließt**. Lieber leer lassen: Die
    KI ergänzt das Feld in Stufe 2 aus der Beschreibung.

    Ebenso wenig wird an „und"/„oder" getrennt — sonst zerfällt „Bürgerinnen und Bürger"
    (70-mal im Bestand) in zwei Fragmente.
    """
    if not text:
        return []
    if len(text) > _ZIELGRUPPE_MAX_AUFZAEHLUNG or ". " in text or _SATZ_MARKER.search(text):
        return []
    return normalisiere_zielgruppen(t for t in _split_csv(text) if _ist_zielgruppen_fragment(t))


def _split_regions(text: str | None) -> list[str]:
    if not text:
        return []

    normalized = " ".join(text.split())
    found: list[str] = []

    for region in _GELTUNGSBEREICHE:
        # Bindestrich-bewusste Wortgrenze: "Sachsen" darf NICHT in "Sachsen-Anhalt" matchen.
        if re.search(rf"(?<![\w-]){re.escape(region)}(?![\w-])", normalized, flags=re.IGNORECASE):
            value = "Thüringen" if region == "Thueringen" else region
            found.append(value)

    if found:
        return list(dict.fromkeys(found))

    logger.warning("Konnte Geltungsbereich nicht zuverlässig parsen: %r", text)
    return [normalized]


def _parse_german_date(text: str | None) -> str | None:
    """Konvertiert deutsches Datum 'TT. Monat JJJJ' oder 'TT.MM.JJJJ' → ISO 'JJJJ-MM-TT'.

    Bei mehreren Fristen wird die nächste künftige gewählt, sonst die letzte.
    Gibt None zurück wenn kein Datum erkannt wird (z.B. rollierende/dauerhafte Preise).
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


def _parse_betrag_max(text: str | None) -> float | None:
    """Extrahiert den höchsten Euro-Betrag aus deutschem Freitext.

    "5.000 Euro" → 5000.0 | "3.000 bis 5.000 €" → 5000.0
    """
    if not text or text.strip().lower() in ("nan", ""):
        return None
    matches = re.findall(r"\d+(?:\.\d{3})*(?:,\d+)?", text)
    values: list[float] = []
    for m in matches:
        try:
            values.append(float(m.replace(".", "").replace(",", ".")))
        except ValueError:
            pass
    return max(values) if values else None


# Unterhalb dieser Grenze ist „Gesamthöhe der Preisgelder" keine Summe: Etliche Redaktionen
# tragen dort die ANZAHL der Preise ein. „GO! Engagementpreis Göttingen" stand mit 4 € im
# Bestand, während die Erläuterung 1.000 € je Kategorie nennt — 22 Fälle im Bestand (C-11).
_PREISGELD_PLAUSIBEL_AB = 100.0


def _preisgeld(gesamthoehe: str | None, erlaeuterung: str | None) -> float | None:
    """Nimmt die strukturierte Gesamthöhe, sofern sie plausibel ist — sonst die Erläuterung.

    Bleibt beides unplausibel, wird **None** zurückgegeben statt des kleinen Werts. Ein
    falsches `betrag_max` ist teurer als ein leeres: In Matching-Stufe 1 fliegt ein Programm
    mit `betrag_max = 4` aus jeder Anfrage, die einen Mindestbetrag nennt.
    """
    strukturiert = _parse_betrag_max(gesamthoehe)
    if strukturiert is not None and strukturiert >= _PREISGELD_PLAUSIBEL_AB:
        return strukturiert
    aus_text = _parse_betrag_max(erlaeuterung)
    if aus_text is not None and aus_text >= _PREISGELD_PLAUSIBEL_AB:
        return aus_text
    return None


def _extract_website(soup: BeautifulSoup) -> str | None:
    """Liest die Website-URL aus der Social-Liste (li mit Label 'Website')."""
    social = _find_ul(soup, "awards-detail__social-list")
    if not social:
        return None
    for li in social.find_all("li"):
        strong = li.find("strong")
        a = li.find("a", href=True)
        if a and strong and strong.get_text(strip=True).lower().startswith("website"):
            return a.get("href")
    return None


# ---------------------------------------------------------------------------
# Parsing der Detailseite — gibt direkt RawRecord zurück
# ---------------------------------------------------------------------------

def _parse_detail_page(
        session: requests.Session,
        url: str,
        timeout: int,
        rate_limiter: _RateLimiter | None = None,
) -> RawRecord:
    soup = _get_page(session, url, timeout=timeout, rate_limiter=rate_limiter)

    title = soup.find("h1", class_=lambda c: bool(c) and "awards-detail__header" in c)
    titel = _text_or_none(title)

    desc_block = soup.find("div", class_=lambda c: bool(c) and "awards-detail__short-description" in c)
    beschreibung = _text_or_none(desc_block, separator="\n")

    info = _build_label_dict(_find_ul(soup, "awards-detail__info-list"))
    app = _build_label_dict(_find_ul(soup, "awards-detail__application-list"))

    foerdergeber = info.get("Ausrichter:in") or info.get("Ausrichter")

    if not titel:
        logger.warning("Engagementpreis-Detailseite ohne erkannten Titel: %s", url)
    if not foerdergeber:
        logger.warning("Engagementpreis-Detailseite ohne erkannten Ausrichter: %s", url)

    betrag_max = _preisgeld(
        app.get("Gesamthöhe der Preisgelder"),
        app.get("Erläuterungen zu Preisgeld und Anerkennung"),
    )

    # Bewerbungsfrist: Datum geparst, Rohtext bleibt erhalten (C4 — regelbasierte
    # antragsstatus-Ableitung in db_writer unterscheidet später Datum vs. rollierend).
    frist_text = app.get("Ende der Bewerbungsphase (Bewerbungsfrist)")
    frist_iso = _parse_german_date(frist_text)
    frist = _date.fromisoformat(frist_iso) if frist_iso else None

    zielgruppe_text = app.get("Zielgruppe")

    extra: dict[str, Any] = {}
    if info.get("Vergabe-Rhythmus"):
        extra["vergabe_rhythmus"] = info["Vergabe-Rhythmus"]
    if info.get("Kontakt"):
        extra["kontakt"] = info["Kontakt"]
    for label, key in _APP_EXTRA_LABELS.items():
        if app.get(label):
            extra[key] = app[label]
    website = _extract_website(soup)
    if website:
        extra["website"] = website
    if frist_text:
        extra["bewerbungsfrist_text"] = frist_text

    return RawRecord(
        titel=titel or "Unbekannt",
        foerdergeber=foerdergeber or "Unbekannt",
        quellen_url=url,
        beschreibung=beschreibung,
        region=_split_regions(app.get("Geografischer Geltungsbereich")),
        # Engagementfelder = Freitext-Vokabular der Quelle → auf DSEE-16-Taxonomie
        # normieren (nicht-mappbare wie Gesundheit/Wirtschaft fallen bewusst weg).
        themenfelder=normalisiere_themenfelder(_split_csv(app.get("Engagementfelder"))),
        foerderarten=[],  # Architektur-Regel: KI (Stufe 2) befüllt dieses Feld
        zielgruppen=_zielgruppen_aus_freitext(zielgruppe_text),
        betrag_max=betrag_max,
        frist=frist,
        extra=extra,
    )


# ---------------------------------------------------------------------------
# Sammeln der Detail-URLs (Next-Link-Verfolgung)
# ---------------------------------------------------------------------------

def _collect_detail_links(soup: BeautifulSoup) -> list[str]:
    urls: list[str] = []
    for a in soup.find_all("a", href=True):
        href = a.get("href", "")
        if "preisdetail" in href.lower():
            full = _absolute_url(href)
            if full:
                urls.append(full)
    return urls


def _next_page_url(soup: BeautifulSoup) -> str | None:
    link = soup.select_one("li.page__item--next a.page__link")
    if not link:
        return None
    return _absolute_url(link.get("href"))


def _offset_of(url: str | None) -> int | None:
    """Liest den TYPO3-Offset aus dem (url-codierten) Paginierungs-Link."""
    if not url:
        return None
    match = re.search(r"offset(?:%5D|\])=(\d+)", url, flags=re.IGNORECASE)
    return int(match.group(1)) if match else None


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

class EngagementpreisCrawler(BaseCrawler):

    @property
    def quelle_info(self) -> QuelleInfo:
        return QuelleInfo(
            name="Deutscher Engagementpreis – Preislandschaft",
            url=BASE_URL,
            typ="static",
        )

    def __init__(
            self,
            timeout: int,
            rate_limit_sec: float,
            workers: int,
            max_pages: int,
            region_ids: list[int] | None = None,
            list_limit: int = _LIST_LIMIT_DEFAULT,
    ) -> None:
        self.timeout = max(1, timeout)
        self.rate_limit_sec = max(0.0, rate_limit_sec)
        self.workers = min(max(1, workers), 8)
        self.max_pages = max(1, max_pages)
        self.region_ids = list(region_ids or [])
        self.list_limit = list_limit if list_limit in _LIST_LIMITS else _LIST_LIMIT_DEFAULT
        self._rate_limiter = _RateLimiter(self.rate_limit_sec)

    def crawl(self) -> list[RawRecord]:
        with _session_scope() as session:
            detail_urls = self._collect_urls(session)

        if not detail_urls:
            logger.warning(
                "Engagementpreis-Crawler hat keine Detail-URLs gefunden. "
                "Mögliche Ursache: HTML-Struktur der Sammelseite geändert."
            )
            return []

        records, errors = self._fetch_details(detail_urls)

        if errors:
            error_ratio = len(errors) / len(detail_urls)
            logger.warning(
                "%s von %s Engagementpreis-URLs konnten nicht gescrapt werden (Fehlerquote: %.1f%%)",
                len(errors), len(detail_urls), error_ratio * 100,
            )
            for url, err in errors[:5]:
                logger.warning("Engagementpreis-Fehlerbeispiel: %s — %s", url, err)
            for url, err in errors[5:]:
                logger.debug("Engagementpreis-Fehlerdetails: %s — %s", url, err)
            if not records:
                logger.error(
                    "Engagementpreis-Crawler hat trotz %s gefundener URLs keinen Datensatz erzeugt.",
                    len(detail_urls),
                )

        logger.info(
            "Engagementpreis-Crawl abgeschlossen: %s Detail-URLs, %s Datensätze, %s Fehler",
            len(detail_urls), len(records), len(errors),
        )
        return records

    def _startseite(self, region_id: int | None) -> str:
        """Baut die Uebersichts-URL — ohne `region_id` die ungefilterte Gesamtliste."""
        params = [f"tx_epawards_list%5Blimit%5D={self.list_limit}"]
        if region_id is not None:
            params.insert(0, f"tx_epawards_list%5Bcountry%5D={region_id}")
        return f"{BASE_URL}{LIST_PATH}?" + "&".join(params)

    def _collect_urls(self, session: requests.Session) -> list[str]:
        """Sammelt die Detail-URLs — je aktiver Region eine eigene Next-Link-Kette.

        Ohne konfigurierte Regionen wird wie zuvor die ungefilterte Gesamtliste gecrawlt.
        Jedes Programm der Quelle traegt genau EINE Region, Ueberschneidungen zwischen den
        Ketten sind also nicht zu erwarten; der Dedup am Ende ist trotzdem gemeinsam.
        """
        bereiche: list[int | None] = list(self.region_ids) or [None]
        alle: list[str] = []

        for region_id in bereiche:
            name = _REGION_NAME.get(region_id, "alle Regionen") if region_id is not None else "alle Regionen"
            gefunden = self._collect_urls_einer_region(session, region_id)
            logger.info("Engagementpreis %s: %s Detail-URLs", name, len(gefunden))
            alle.extend(gefunden)

        unique = list(dict.fromkeys(alle))
        logger.info(
            "Detail-URLs gesammelt: %s (vor Dedup: %s) über %s Region(en)",
            len(unique), len(alle), len(bereiche),
        )
        return unique

    def _collect_urls_einer_region(
            self, session: requests.Session, region_id: int | None
    ) -> list[str]:
        """Verfolgt die Next-Link-Kette einer Region.

        Der TYPO3-`cHash` ist nicht selbst berechenbar → jede Seite liefert den gültigen
        Link zur nächsten; der Filter wird darin mitgeführt. Abbruch bei: kein Next-Link
        mehr, Offset steigt nicht streng (Loop-/Endlosschutz), Offset bereits besucht oder
        max_pages erreicht.
        """
        first_url = self._startseite(region_id)
        logger.info("Lade Engagementpreis-Übersicht: %s", first_url)

        try:
            soup = _get_page(session, first_url, self.timeout, self._rate_limiter)
        except requests.RequestException:
            logger.exception("Engagementpreis-Übersicht konnte nicht geladen werden: %s", first_url)
            raise

        urls: list[str] = _collect_detail_links(soup)
        visited_offsets: set[int] = {0}
        last_offset = 0
        page = 1

        while page < self.max_pages:
            next_url = _next_page_url(soup)
            next_offset = _offset_of(next_url)

            if not next_url or next_offset is None:
                logger.info("Kein weiterer Next-Link — Paginierung beendet nach Seite %s", page)
                break
            if next_offset <= last_offset or next_offset in visited_offsets:
                logger.warning(
                    "Paginierung bricht ab: Offset steigt nicht streng (last=%s, next=%s) — Loop-Schutz.",
                    last_offset, next_offset,
                )
                break

            page += 1
            logger.info("Engagementpreis-Übersichtsseite %s (offset=%s): %s", page, next_offset, next_url)
            try:
                soup = _get_page(session, next_url, self.timeout, self._rate_limiter)
            except requests.RequestException as exc:
                logger.warning("Übersichtsseite konnte nicht geladen werden: %s — %s", next_url, exc)
                break

            visited_offsets.add(next_offset)
            last_offset = next_offset
            urls.extend(_collect_detail_links(soup))

        return urls

    def _fetch_details(
            self, urls: list[str]
    ) -> tuple[list[RawRecord], list[tuple[str, str]]]:
        records: list[RawRecord] = []
        errors: list[tuple[str, str]] = []
        total = len(urls)

        if total == 0:
            logger.warning("Keine Engagementpreis-Detail-URLs zum Parsen vorhanden.")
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