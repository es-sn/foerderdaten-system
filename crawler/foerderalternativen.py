"""Crawler für die DSEE-Sammelseite „Förderalternativen"
(deutsche-stiftung-engagement-und-ehrenamt.de/foerderalternativen/).

Konzeptioneller Grenzfall (wie crawler/engagementpreis.py, CLAUDE.md-Regel 3/4):
Die Einträge sind großteils externe **Förderer/Stiftungen** (Pointer auf deren Seiten),
keine strukturierten Einzelprogramme; viele ohne Betrag/Frist. Sie werden trotzdem im
`foerderprogramme`-Modell geführt; der KI-Vorfilter (Stufe 1) bleibt aktiv und entscheidet
je Eintrag über Relevanz (daher NICHT in `vorfilter_skip_quellen`). Es besteht bewusst in
Kauf genommene Überlappung mit der DSEE-Förderdatenbank und dem Engagementpreis.

Eigenständigkeit (bewusst, kein verfrühtes DRY): Die HTTP-/Parse-Helfer sind hier kopiert
und NICHT aus crawler/dsee.py / crawler/engagementpreis.py importiert.

Technische Eigenheiten der Quelle (Analyse 2026-06-10):
- Eine einzelne, serverseitig gerenderte WordPress-Seite (Enfold-Theme) — `requests`+`bs4`
  reichen, KEIN JS, KEINE Paginierung, KEINE Detailseiten.
- ⚠️ Encoding: ohne `response.encoding = "utf-8"` rät requests latin-1 → kaputte Umlaute.
- Jeder Eintrag = `p.toggler` (Name) direkt gefolgt von `div.toggle_wrap > div.toggle_content`
  (Beschreibung + Link). Die Seite enthält ZWEI sich überlappende Auflistungen (obere
  beschreibende + untere nummerierte Hälfte) → starke Intra-Seiten-Duplikation, die hier per
  `_dedupe()` über die `quellen_url` (= externer Link) zusammengeführt wird.
- Zwei Toggle-Typen: Einzelförderer (Titel = Förderername) vs. Bundesland-Sammeltoggle
  (Titel = z. B. „Sachsen", mehrere Programm-Link-Paare) → letztere werden in Einzelprogramme
  gesplittet (Sub-Titel/Geber sind dann Heuristik-Näherungen, in `extra` markiert).
"""
import logging
import re
from contextlib import contextmanager
from typing import Any, Iterator
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup, Tag
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from crawler.base import BaseCrawler, QuelleInfo, RawRecord
from utils.taxonomie import normalisiere_themenfelder

logger = logging.getLogger(__name__)

BASE_URL = "https://www.deutsche-stiftung-engagement-und-ehrenamt.de"
PAGE_PATH = "/foerderalternativen/"
PAGE_URL = f"{BASE_URL}{PAGE_PATH}"

_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Encoding": "gzip, deflate",
    "Connection": "keep-alive",
}

# Die 16 Bundesländer — Reihenfolge bindestrich-irrelevant (siehe _split_regions),
# aber zur Sammeltoggle-Erkennung als Menge genutzt.
_BUNDESLAENDER = (
    "Baden-Württemberg", "Bayern", "Berlin", "Brandenburg", "Bremen", "Hamburg",
    "Hessen", "Mecklenburg-Vorpommern", "Niedersachsen", "Nordrhein-Westfalen",
    "Rheinland-Pfalz", "Saarland", "Sachsen-Anhalt", "Sachsen", "Schleswig-Holstein",
    "Thüringen",
)
_BUNDESLAENDER_LOWER = {b.lower(): b for b in _BUNDESLAENDER}

# Geltungsbereiche für bindestrich-bewusstes Region-Parsing (Sachsen ≠ Sachsen-Anhalt).
_GELTUNGSBEREICHE = (*_BUNDESLAENDER, "bundesweit", "überregional", "europaweit", "weltweit")

# Sektions-Überschrift → roher Themenbegriff (wird via normalisiere_themenfelder auf die
# DSEE-16-Taxonomie gefaltet). Substring-Treffer auf der kleingeschriebenen Überschrift;
# erster Treffer gewinnt. „mehrere Themenschwerpunkte"/„Landesebene" → kein Thema (leer).
_SECTION_THEME_KEYWORDS: tuple[tuple[str, str], ...] = (
    ("digitalisierung", "Digitalisierung"),
    ("klimawandel", "Klimaschutz"),
    ("klima", "Klimaschutz"),
    ("naturschutz", "Umwelt"),
    ("umwelt", "Umwelt"),
    ("gesellschaftlicher zusammenhalt", "gesellschaftlicher zusammenhalt"),
    ("zusammenhalt", "gesellschaftlicher zusammenhalt"),
)

# Rollierende Antragstellung — taucht eines dieser Keywords in der Beschreibung auf, wird die
# Beschreibung als `extra["bewerbungsfrist_text"]` abgelegt, damit db_writer regelbasiert
# antragsstatus="offen" ableitet (statt "unbekannt").
_ROLLING_KEYWORDS = (
    "fortlaufend", "jederzeit", "laufend", "kontinuierlich",
    "ganzjährig", "rollierend", "keine frist", "ohne frist",
)


class _Eintrag:
    """Zwischenform: ein Toggle mit aufgelöstem Titel, Inhalt und Sektions-Kontext."""

    __slots__ = ("titel", "content", "toggle_id", "section")

    def __init__(self, titel: str, content: Tag, toggle_id: str | None, section: str | None) -> None:
        self.titel = titel
        self.content = content
        self.toggle_id = toggle_id
        self.section = section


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


def _looks_like_url(text: str | None) -> bool:
    return bool(text) and text.lower().startswith(("http://", "https://", "www."))


def _parse_betrag_max(text: str | None) -> float | None:
    """Extrahiert den höchsten Euro-Betrag aus deutschem Freitext.

    "bis zu 20.000 Euro" → 20000.0 | "3.000 bis 5.000 €" → 5000.0
    Begrenzt auf Zahlen mit Euro-/€-Bezug, um Jahreszahlen (z. B. „2025") nicht als Betrag
    zu deuten.
    """
    if not text:
        return None
    values: list[float] = []
    # Zahl gefolgt (in der Nähe) von Euro/€ — vermeidet, dass Jahreszahlen mitgezählt werden.
    for m in re.finditer(r"(\d+(?:\.\d{3})*(?:,\d+)?)\s*(?:€|euro|eur)\b", text, flags=re.IGNORECASE):
        try:
            values.append(float(m.group(1).replace(".", "").replace(",", ".")))
        except ValueError:
            pass
    return max(values) if values else None


def _section_themenfelder(section: str | None) -> list[str]:
    if not section:
        return []
    low = section.lower()
    for keyword, roh_thema in _SECTION_THEME_KEYWORDS:
        if keyword in low:
            return normalisiere_themenfelder([roh_thema])
    return []


def _section_region_default(section: str | None) -> list[str]:
    if not section:
        return []
    low = section.lower()
    if "bundesweit" in low or "überregional" in low:
        return ["bundesweit"]
    return []


def _snippet(text: str, *, max_len: int = 90) -> str:
    """Erste Aussage einer Beschreibung als Titel-Heuristik (Satzgrenze, sonst hart gekürzt)."""
    text = text.strip()
    sentence_end = re.search(r"[.!?]", text[:max_len + 1])
    if sentence_end:
        return text[: sentence_end.start()].strip()
    if len(text) <= max_len:
        return text
    return text[:max_len].rsplit(" ", 1)[0].strip() + "…"


def _content_bloecke(content: Tag) -> list[Tag]:
    """Flache Liste der Text-/Link-Blöcke (p, li) ohne verschachtelte Doppelzählung."""
    bloecke: list[Tag] = []
    for el in content.find_all(["p", "li"]):
        if el.find(["p", "li"]):  # Container — Inhalt kommt über die Kinder
            continue
        bloecke.append(el)
    return bloecke


def _extract_pairs(content: Tag) -> list[tuple[str | None, str | None]]:
    """Bildet (Beschreibung, Link)-Paare aus aufeinanderfolgenden Blöcken.

    Beschreibungs-Blöcke werden gepuffert, bis ein Block mit Link den Puffer abschließt.
    Reiner URL-Text im Link-Block wird als Beschreibung verworfen. Ein Rest-Puffer ohne Link
    wird als letztes Paar (Beschreibung, None) angehängt.
    """
    pairs: list[tuple[str | None, str | None]] = []
    buffer: list[str] = []
    for block in _content_bloecke(content):
        a = block.find("a", href=True)
        text = _clean(block.get_text(" ", strip=True))
        if a:
            href = a.get("href")
            anchor = _clean(a.get_text(strip=True))
            # Beschreibungsanteil = Blocktext ohne den (oft url-gleichen) Anker.
            desc_part = text
            if desc_part and anchor and (anchor in desc_part):
                desc_part = desc_part.replace(anchor, "").strip()
            if _looks_like_url(desc_part):
                desc_part = None
            desc = " ".join([*buffer, desc_part]).strip() if desc_part else " ".join(buffer).strip()
            pairs.append((desc or None, href))
            buffer = []
        elif text and not _looks_like_url(text):
            buffer.append(text)
    if buffer:
        pairs.append((" ".join(buffer).strip() or None, None))
    return pairs


def _full_description(content: Tag) -> str | None:
    """Beschreibung eines Einzelförderers: alle Nicht-URL-Blöcke zusammengefügt."""
    teile: list[str] = []
    for block in _content_bloecke(content):
        text = _clean(block.get_text(" ", strip=True))
        if text and not _looks_like_url(text):
            teile.append(text)
    return " ".join(teile).strip() or None


# ---------------------------------------------------------------------------
# RawRecord-Bau
# ---------------------------------------------------------------------------

def _frist_extra(beschreibung: str | None) -> dict[str, Any]:
    """Legt die Beschreibung als bewerbungsfrist_text ab, wenn sie rollierende Antragstellung
    signalisiert → db_writer leitet daraus antragsstatus='offen' ab."""
    if beschreibung and any(kw in beschreibung.lower() for kw in _ROLLING_KEYWORDS):
        return {"bewerbungsfrist_text": beschreibung}
    return {}


def _record_einzelfoerderer(eintrag: _Eintrag) -> RawRecord | None:
    links = [a.get("href") for a in eintrag.content.find_all("a", href=True)]
    beschreibung = _full_description(eintrag.content)
    quellen_url = links[0] if links else f"{PAGE_URL}#{eintrag.toggle_id or eintrag.titel}"

    extra: dict[str, Any] = _frist_extra(beschreibung)
    if len(links) > 1:
        extra["weitere_links"] = links[1:]
    if eintrag.section:
        extra["quell_sektion"] = eintrag.section

    return RawRecord(
        titel=eintrag.titel,
        foerdergeber=eintrag.titel,
        quellen_url=quellen_url,
        beschreibung=beschreibung,
        region=_section_region_default(eintrag.section),
        themenfelder=_section_themenfelder(eintrag.section),
        foerderarten=[],  # Architektur-Regel: KI-Stufe-2 befüllt dieses Feld
        zielgruppen=[],   # Quelle hat kein strukturiertes Zielgruppen-Feld
        betrag_max=_parse_betrag_max(beschreibung),
        frist=None,
        extra=extra,
    )


def _records_sammeltoggle(eintrag: _Eintrag, bundesland: str | None) -> list[RawRecord]:
    """Splittet einen Sammeltoggle in ein RawRecord je (Beschreibung, Link)-Paar.

    Titel/Fördergeber der Sub-Programme sind Heuristik-Näherungen (die Quelle liefert keine
    Einzeltitel) und in `extra` als unsicher markiert.
    """
    records: list[RawRecord] = []
    region = [bundesland] if bundesland else _section_region_default(eintrag.section)
    geber = f"Land {bundesland}" if bundesland else eintrag.titel
    themenfelder = _section_themenfelder(eintrag.section)

    for desc, link in _extract_pairs(eintrag.content):
        if not link:  # ohne Link kein eindeutiger Natural Key → überspringen
            continue
        if desc:
            titel = f"{bundesland or eintrag.titel}: {_snippet(desc)}"
        else:
            titel = f"{bundesland or eintrag.titel} (Förderprogramm)"

        extra: dict[str, Any] = _frist_extra(desc)
        extra["foerdergeber_unsicher"] = True
        extra["sammeltoggle_quelle"] = eintrag.titel
        if eintrag.section:
            extra["quell_sektion"] = eintrag.section

        records.append(RawRecord(
            titel=titel,
            foerdergeber=geber,
            quellen_url=link,
            beschreibung=desc,
            region=list(region),
            themenfelder=themenfelder,
            foerderarten=[],
            zielgruppen=[],
            betrag_max=_parse_betrag_max(desc),
            frist=None,
            extra=extra,
        ))
    return records


# ---------------------------------------------------------------------------
# Seiten-Parsing
# ---------------------------------------------------------------------------

def _section_of(toggler: Tag) -> str | None:
    """Letzte Sektions-Überschrift (h2/h3) vor dem Toggler, die NICHT in einem Toggle liegt."""
    node = toggler
    while True:
        node = node.find_previous(["h2", "h3"])
        if node is None:
            return None
        if not node.find_parent("div", class_="toggle_content"):
            return _clean(node.get_text(" ", strip=True))


def _iter_eintraege(soup: BeautifulSoup) -> Iterator[_Eintrag]:
    for toggler in soup.find_all("p", class_="toggler"):
        titel = _clean(toggler.get_text(" ", strip=True))
        wrap = toggler.find_next_sibling("div", class_="toggle_wrap")
        if not titel or wrap is None:
            continue
        content = wrap.find("div", class_="toggle_content")
        if content is None:
            continue
        if not _clean(content.get_text(" ", strip=True)):  # leerer Toggle (z. B. „Saarland")
            continue
        yield _Eintrag(titel, content, wrap.get("id"), _section_of(toggler))


def _is_sammeltoggle(titel: str) -> str | None:
    """Gibt den Bundesland-Namen zurück, wenn der Titel exakt ein Bundesland ist; sonst None.

    Nur echte Bundesland-Aggregate werden gesplittet. „…der Bundesländer"-Verzeichnisse
    (kein einzelnes Land) laufen über den Einzelförderer-Pfad (siehe crawl()).
    """
    return _BUNDESLAENDER_LOWER.get(titel.strip().lower())


def _dedupe(records: list[RawRecord]) -> list[RawRecord]:
    """Führt Records gleicher quellen_url zusammen (Intra-Seiten-Duplikation der beiden
    Auflistungshälften). region + themenfelder werden vereinigt; sonst gewinnt der erste."""
    by_url: dict[str, RawRecord] = {}
    for rec in records:
        vorhanden = by_url.get(rec.quellen_url)
        if vorhanden is None:
            by_url[rec.quellen_url] = rec
            continue
        for r in rec.region:
            if r not in vorhanden.region:
                vorhanden.region.append(r)
        for t in rec.themenfelder:
            if t not in vorhanden.themenfelder:
                vorhanden.themenfelder.append(t)
    return list(by_url.values())


# ---------------------------------------------------------------------------
# Hauptklasse
# ---------------------------------------------------------------------------

class FoerderalternativenCrawler(BaseCrawler):

    @property
    def quelle_info(self) -> QuelleInfo:
        return QuelleInfo(
            name="DSEE – Förderalternativen",
            url=PAGE_URL,
            typ="static",
        )

    def __init__(self, timeout: int, rate_limit_sec: float) -> None:
        # rate_limit_sec nur der Schnittstellen-Konsistenz halber (eine einzige Seitenabfrage).
        self.timeout = max(1, timeout)
        self.rate_limit_sec = max(0.0, rate_limit_sec)

    def crawl(self) -> list[RawRecord]:
        logger.info("Lade Förderalternativen-Seite: %s", PAGE_URL)
        try:
            with _session_scope() as session:
                soup = _get_page(session, PAGE_URL, self.timeout)
        except requests.RequestException:
            logger.exception("Förderalternativen-Seite konnte nicht geladen werden: %s", PAGE_URL)
            raise

        records: list[RawRecord] = []
        eintraege = 0
        fehler = 0
        for eintrag in _iter_eintraege(soup):
            eintraege += 1
            try:
                bundesland = _is_sammeltoggle(eintrag.titel)
                if bundesland:
                    # Echtes Bundesland-Aggregat (Titel = ein Land) → in Einzelprogramme splitten.
                    records.extend(_records_sammeltoggle(eintrag, bundesland))
                else:
                    # Einzelförderer ODER „…der Bundesländer"-Verzeichnis (kein einzelnes Land,
                    # Links liegen oft gebündelt im selben Block) → als ein Record mit
                    # weitere_links erfassen, statt verlustbehaftet zu splitten.
                    rec = _record_einzelfoerderer(eintrag)
                    if rec is not None:
                        records.append(rec)
            except Exception:
                fehler += 1
                logger.exception("Förderalternativen-Eintrag konnte nicht geparst werden: %s", eintrag.titel)

        if not records:
            logger.warning(
                "Förderalternativen-Crawler hat keine Datensätze erzeugt. "
                "Mögliche Ursache: HTML-/Toggle-Struktur der Seite geändert."
            )
            return []

        dedupliziert = _dedupe(records)
        logger.info(
            "Förderalternativen-Crawl abgeschlossen: %s Toggles, %s Records (vor Dedup: %s), %s Fehler",
            eintraege, len(dedupliziert), len(records), fehler,
        )
        return dedupliziert