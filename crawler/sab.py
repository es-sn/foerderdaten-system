"""Crawler für die Förderprogramme der Sächsischen Aufbaubank (sab.sachsen.de).

Die SAB ist laut Datenquellenliste des Fachbereichs (`EFKOS_Datenquellen_
Foerdermittel_v2.md`, Grundregel 2) **Pflichtcheck Nr. 1 auf Landesebene** — der Ersteinstieg
für jede sächsische Vereinsberatung. Umfang und Abgrenzung sind mit dem Fachbereich abgestimmt,
Auswahl abgestimmt am 2026-08-28 (Themendatei nicht veröffentlicht).

Konzeptioneller Grenzfall (wie crawler/foerderfinder_dias.py, CLAUDE.md-Regel 3/4): Die SAB
sortiert 182 Programme nach vier Kundengruppen; gecrawlt wird der Zweig „Vereine und
Organisationen" (10 Kategorieseiten, ~82 Programme). Auch dort steht Wirtschaftsförderung
(Gründerinnenprämie, InnoTeam, Tourismusmarketing) — der Fachbereich hat entschieden, sie
mitzunehmen. Deshalb bleibt der KI-Vorfilter (Stufe 1) aktiv und entscheidet je Eintrag über
Relevanz → Quelle NICHT in `vorfilter_skip_quellen`.

Eigenständigkeit (bewusst, kein verfrühtes DRY): Die HTTP-/Parse-Helfer sind hier kopiert und
NICHT aus crawler/dsee.py / crawler/foerderfinder_dias.py importiert.

Technische Eigenheiten der Quelle (Analyse 2026-08-28):
- Server-gerendertes HTML (Liferay) — `requests`+`bs4` reichen, KEIN JS, kein Bot-Schutz.
  `robots.txt`: `User-Agent: *` / `Disallow:` ohne Einträge → vollständig erlaubt.
- Enumeration über Kategorieseiten: jede trägt die Programme als `div.sab-forderprogramm-tile`
  (⚠️ Klassenname ohne Umlaut-Umschrift — „forderprogramm", nicht „foerderprogramm").
- Detailseiten sind sehr regelmäßig: Titel `h1`, Untertitel `h2`, Inhalt in Akkordeon-Karten
  `div.sab-foerderprogram-accordion.card` (⚠️ „program" mit EINEM m) — je Karte ein
  `div.card-header > h3` (Label) und als Geschwister ein `div.accordeoncollapse` (Inhalt).
- ⚠️ Intra-Quelle-Duplikation: ein Programm hängt unter bis zu 6 Kategorien → `_dedupe()`
  führt Records gleicher `quellen_url` zusammen. PFLICHT, weil db_writer innerhalb eines
  Laufs NICHT dedupliziert.
- URL-Slugs enthalten Umlaute und typografische Anführungszeichen → `quote()` beim Abruf,
  aber die DEKODIERTE Form ist der Natural Key (stabil, menschenlesbar).

Feld-Mapping-Eigenheiten:
- `foerdergeber`: ⚠️ Die SAB ist **Bewilligungsstelle, nicht Fördergeber**. Der Geber wird aus
  dem Richtlinientitel im Abschnitt „Rechtsgrundlagen" gelesen (Staatsministerium/Staatskanzlei);
  Fallback „Freistaat Sachsen". Die SAB steht nie im Feld.
- `themenfelder`: nur die eindeutig abbildbaren SAB-Kategorien werden gemappt (siehe
  `_KATEGORIE_THEMENFELD`); mehrdeutige („Bildung und Beschäftigung" = Bildung ODER Arbeitsmarkt,
  „Gesellschaftliche und soziale Projekte" = zu breit, „Tourismus" = kein DSEE-Bereich) bleiben
  LEER — ein falsches Themenfeld schadet in Matching-Stufe 2 (Jaccard) mehr als ein fehlendes.
  Die Einstiegskategorie „/soziale-organisationen" ist eine Kundengruppe, kein Thema, und wird
  seit D-20.1 (2026-09-13) ebenfalls NICHT gemappt. Rohwerte immer in `extra["sab_kategorien"]`,
  qwen-Stufe-2 füllt die Lücke.
- `foerderarten` IMMER `[]` (Architektur-Regel, KI-Stufe-2 befüllt).
- `betrag_max` bewusst `None`: „Welche Konditionen…" nennt überwiegend Prozentsätze, und wo
  Beträge stehen, sind es oft **Bagatell-/Mindestgrenzen** („Mindesthöhe 10.000 EUR") — als
  Höchstbetrag gelesen wären sie schlicht falsch. Rohtext in `extra["konditionen"]`.
- `region` immer `["Sachsen"]`: eine Landesförderbank fördert ausschließlich in Sachsen.
- `frist` nur bei vollständigem Datum; wiederkehrende Fristen („bis zum 30.09. des laufenden
  Jahres") tragen kein Jahr → Rohtext nach `extra["bewerbungsfrist_text"]`.

Re-Granting-Programme (Entscheidung Fachbereich vom 2026-08-28):
Fünf Programme aus dem Zweig „Öffentliche Kunden" werden mitgenommen, obwohl dort die **Kommune**
beantragt und der Verein nur Nutznießer ist (`sab_regranting_programme` in der Config). Damit sie
den Hartfilter in Matching-Stufe 1 überhaupt passieren, wird ihren `zielgruppen` „Vereine"
hinzugefügt — ohne das wären sie für jede Vereins-Anfrage unsichtbar und die Entscheidung
wirkungslos. Als Ausgleich trägt die `beschreibung` den Hinweis `_REGRANTING_HINWEIS` als ersten
Satz (sichtbar in der UI, im KI-Reranking und in der Eignungsprüfung) und `extra["antragsweg"]`
den maschinenlesbaren Marker `"ueber_kommune"`. Sobald D-07 das Feld `antragsmodus` bringt,
gehört dieser Marker dorthin — dann kann der Hinweis aus der Beschreibung entfallen.
"""
import logging
import re
import time
from contextlib import contextmanager
from datetime import date
from typing import Any, Iterator
from urllib.parse import quote, unquote, urljoin, urlparse

import requests
from bs4 import BeautifulSoup, Tag
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from crawler.base import BaseCrawler, QuelleInfo, RawRecord
from utils.taxonomie import normalisiere_themenfelder, normalisiere_zielgruppen

logger = logging.getLogger(__name__)

BASE_URL = "https://www.sab.sachsen.de"
START_URL = f"{BASE_URL}/soziale-organisationen"

_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Encoding": "gzip, deflate",
    "Connection": "keep-alive",
}

# Programmkacheln auf den Kategorieseiten. ⚠️ Klassenname der Quelle ohne Umlaut-Umschrift.
_TILE_SELECTOR = "div.sab-forderprogramm-tile a[href]"

# Detailseite: Wurzelcontainer und Akkordeon-Karten. ⚠️ "program" mit EINEM m (Quelle).
_DETAIL_SCOPE = "div.sab-foerderprogramm"
_CARD_HEADER_SELECTOR = "div.card-header"

# Abschnitts-Labels der Detailseiten (exakt wie in der Quelle, inkl. Fragezeichen).
_A_GEGENSTAND = "Was wird gefördert?"
_A_EMPFAENGER = "Wer wird gefördert?"
_A_VORAUSSETZUNGEN = "Welche Voraussetzungen sind zu beachten?"
_A_KONDITIONEN = "Welche Konditionen bietet das Förderprogramm?"
_A_ANTRAGSTELLUNG = "Wie funktioniert die Antragstellung?"
_A_RECHTSGRUNDLAGEN = "Rechtsgrundlagen"

_ABSCHNITTE = (
    _A_GEGENSTAND, _A_EMPFAENGER, _A_VORAUSSETZUNGEN,
    _A_KONDITIONEN, _A_ANTRAGSTELLUNG, _A_RECHTSGRUNDLAGEN,
)

# Hinweis für Programme, die die Kommune für den Verein beantragt (Entscheidung Fachbereich).
_REGRANTING_HINWEIS = (
    "Hinweis zum Antragsweg: Antragsberechtigt ist die Kommune (Gebietskörperschaft). "
    "Ein Verein kann dieses Programm nicht selbst beantragen — die Kommune muss den Antrag "
    "zugunsten des Vereins stellen. Frühzeitig das Gespräch mit der Gemeinde suchen."
)

# SAB-Kategorie → DSEE-Themenfeld. Bewusst nur die EINDEUTIGEN Zuordnungen (siehe Modul-Docstring);
# mehrdeutige Kategorien fehlen hier absichtlich und lassen `themenfelder` leer.
# ⚠️ `/soziale-organisationen` steht hier NICHT (D-20.1, 2026-09-13): Die Kategorie benennt die
# Kundengruppe der Bank (wer beantragt), nicht das Thema des Programms. Als „Soziales" gemappt
# bekamen 27 Programme dieses eine Themenfeld als einziges — darunter ein Energiespeicher-Kredit —
# und `run.py` ließ qwen nie mehr an die Liste (füllt nur leere). Leer lassen → qwen beurteilt neu.
_KATEGORIE_THEMENFELD: dict[str, str] = {
    "/sport": "Sport und Bewegung",
    "/schulische-infrastruktur": "Bildung",
    "/energie-umwelt-und-landwirtschaft": "Umwelt-/Naturschutz, Klimaschutz und Tierschutz",
    "/vereine-forschung-innovation-und-technologie": "Wissenschaft und Forschung",
    "/vereine-krisen-bewältigen": "Bevölkerungs- und Katastrophenschutz",
}

# Zuwendungsempfänger-Freitext → kanonische Org-Typen (ANTRAGSBERECHTIGTE-Achse, utils/taxonomie).
# Substring-Treffer auf kleingeschriebenem Text; alle Treffer werden gesammelt. Bewusst konservativ —
# die Org-Typ-Achse ist die EINZIGE filternde, falsche Treffer dürfen niemanden ausschließen.
_ORGTYP_KEYWORDS: tuple[tuple[str, str], ...] = (
    ("gemeinnützig", "Gemeinnützige Organisationen"),
    ("juristische personen des privatrechts", "Gemeinnützige Organisationen"),
    ("freie träger", "Gemeinnützige Organisationen"),
    ("träger der freien", "Gemeinnützige Organisationen"),
    ("sportverein", "Vereine"),
    ("verein", "Vereine"),
    ("verband", "Verbände"),
    ("verbände", "Verbände"),
    ("stiftung", "Stiftungen"),
    ("religionsgemeinschaft", "Religionsgemeinschaften"),
    ("kirchlich", "Religionsgemeinschaften"),
    ("hochschul", "Forschungseinrichtungen"),
    ("forschungseinrichtung", "Forschungseinrichtungen"),
    ("wissenschaftliche einrichtung", "Forschungseinrichtungen"),
    ("schulträger", "Schulen"),
    ("schule", "Schulen"),
    ("bildungseinrichtung", "Bildungseinrichtungen"),
    ("bildungsträger", "Bildungseinrichtungen"),
    ("kommun", "Kommunen"),
    ("gemeinde", "Kommunen"),
    ("landkreis", "Kommunen"),
    ("gebietskörperschaft", "Kommunen"),
    ("juristische personen des öffentlichen rechts", "Kommunen"),
    ("kmu", "Unternehmen"),
    ("unternehmen", "Unternehmen"),
    ("gewerbliche wirtschaft", "Unternehmen"),
    ("natürliche person", "Privatpersonen"),
    ("privatperson", "Privatpersonen"),
)

# Ressort-Stichwort → kanonischer Fördergeber. Die Stichworte sind bewusst MEHRWORTIG und
# damit trennscharf genug, um im ganzen Rechtsgrundlagen-Text gesucht zu werden (ein bloßes
# „Justiz" oder „Regionalentwicklung" träfe auch in Programmnamen). Historische Ressort-
# zuschnitte sind mitaufgeführt: die SAB verlinkt Richtlinien aus mehreren Legislaturperioden,
# in denen dieselbe Aufgabe bei anders benannten Ministerien lag.
_RESSORT_GEBER: tuple[tuple[str, str], ...] = (
    ("soziales und gesellschaftlich",
     "Sächsisches Staatsministerium für Soziales und Gesellschaftlichen Zusammenhalt"),
    ("soziales und verbraucherschutz",  # Ressortname bis 2019
     "Sächsisches Staatsministerium für Soziales und Gesellschaftlichen Zusammenhalt"),
    ("staatsministeriums des innern", "Sächsisches Staatsministerium des Innern"),
    ("staatsministeriums für kultus", "Sächsisches Staatsministerium für Kultus"),
    ("wissenschaft, kultur und tourismus",
     "Sächsisches Staatsministerium für Wissenschaft, Kultur und Tourismus"),
    ("wissenschaft und kunst",  # Ressortname bis 2019
     "Sächsisches Staatsministerium für Wissenschaft, Kultur und Tourismus"),
    ("wirtschaft, arbeit und verkehr",
     "Sächsisches Staatsministerium für Wirtschaft, Arbeit und Verkehr"),
    ("energie, klimaschutz, umwelt und landwirtschaft",
     "Sächsisches Staatsministerium für Energie, Klimaschutz, Umwelt und Landwirtschaft"),
    ("umwelt und landwirtschaft",  # Ressortname bis 2019
     "Sächsisches Staatsministerium für Energie, Klimaschutz, Umwelt und Landwirtschaft"),
    ("staatsministeriums für regionalentwicklung",
     "Sächsisches Staatsministerium für Regionalentwicklung"),
    ("infrastruktur und landesentwicklung",  # SMIL, Ressortname bis 2019 → heute SMR
     "Sächsisches Staatsministerium für Regionalentwicklung"),
    ("justiz und für demokratie",
     "Sächsisches Staatsministerium der Justiz und für Demokratie, Europa und Gleichstellung"),
    ("staatsministeriums der finanzen", "Sächsisches Staatsministerium der Finanzen"),
    ("staatskanzlei", "Sächsische Staatskanzlei"),
)

# Ressort-Kürzel. Die SAB kürzt in Richtlinientiteln häufig ab („Richtlinie des SMWA zur
# Förderung von …") — dann fehlt jeder ausgeschriebene Ressortname. Wortgrenzen sind Pflicht,
# sonst trifft „SMS" in „…programmSMSchiene" o. ä.
_RESSORT_KUERZEL: tuple[tuple[str, str], ...] = (
    ("SMS", "Sächsisches Staatsministerium für Soziales und Gesellschaftlichen Zusammenhalt"),
    ("SMWA", "Sächsisches Staatsministerium für Wirtschaft, Arbeit und Verkehr"),
    ("SMWK", "Sächsisches Staatsministerium für Wissenschaft, Kultur und Tourismus"),
    ("SMK", "Sächsisches Staatsministerium für Kultus"),
    ("SMI", "Sächsisches Staatsministerium des Innern"),
    ("SMEKUL", "Sächsisches Staatsministerium für Energie, Klimaschutz, Umwelt und Landwirtschaft"),
    ("SMR", "Sächsisches Staatsministerium für Regionalentwicklung"),
    ("SMF", "Sächsisches Staatsministerium der Finanzen"),
)
_KUERZEL_RE: dict[str, re.Pattern[str]] = {
    kuerzel: re.compile(rf"\b{kuerzel}\b") for kuerzel, _ in _RESSORT_KUERZEL
}

# Bundesprogramme, die über die SAB abgewickelt werden (z. B. Investitionspakte). Ohne diese
# Einträge stünde fälschlich „Freistaat Sachsen" als Geber. Explizite Liste statt Regex-Capture:
# eine geratene Ministeriumsbezeichnung wäre schlechter als der ehrliche Fallback.
_BUNDES_GEBER: tuple[tuple[str, str], ...] = (
    ("bundesministeriums für familie, senioren, frauen und jugend",
     "Bundesministerium für Familie, Senioren, Frauen und Jugend"),
    ("bundesministeriums für wohnen, stadtentwicklung und bauwesen",
     "Bundesministerium für Wohnen, Stadtentwicklung und Bauwesen"),
    ("bundesministeriums des innern", "Bundesministerium des Innern"),
    ("bundesministeriums für bildung und forschung",
     "Bundesministerium für Bildung und Forschung"),
    ("bundesministeriums für arbeit und soziales",
     "Bundesministerium für Arbeit und Soziales"),
)

_GEBER_FALLBACK = "Freistaat Sachsen"

_DATE_RE = re.compile(r"\b(\d{1,2})\.(\d{1,2})\.(\d{4})\b")

# Fristsignale im Antragstellungs-Abschnitt. ⚠️ Ein Datum wird NUR übernommen, wenn es kurz
# hinter einem dieser Signalworte steht. Der Abschnitt ist bei der SAB 1.000–3.000 Zeichen
# Verfahrensbeschreibung und enthält Richtliniendaten, Stichtage abgelaufener Runden und
# Veröffentlichungsdaten — das erstbeste Datum daraus wäre schlicht geraten (Messung
# 2026-08-28: alle drei so gewonnenen „Fristen" waren falsch).
_FRIST_SIGNALE = (
    "antragsfrist", "antragsfristen", "antragsschluss", "einreichungsfrist",
    "ausschlussfrist", "stichtag", "stichtage", "einzureichen bis", "frist zur antragstellung",
)
_FRIST_FENSTER = 120

# Rollierende Förderung → db_writer leitet antragsstatus="offen" ab.
_ROLLING_HINTS = ("laufend", "fortlaufend", "jederzeit", "ganzjährig", "keine frist")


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
    # Defensiv (Konvention aller Sachsen-Crawler hier): ohne charset-Header rät requests latin-1.
    response.encoding = "utf-8"
    return BeautifulSoup(response.text, "html.parser")


def _pfad_zu_url(pfad: str) -> str:
    """Baut aus einem (dekodierten) Pfad die abrufbare URL — Umlaute/Sonderzeichen kodiert."""
    return BASE_URL + quote(pfad, safe="/")


class _RateLimiter:
    """Hält einen Mindestabstand zwischen zwei Requests ein (~90 Seiten je Lauf)."""

    def __init__(self, mindestabstand_sec: float) -> None:
        self.mindestabstand_sec = max(0.0, mindestabstand_sec)
        self._letzter: float = 0.0

    def warte(self) -> None:
        if self.mindestabstand_sec <= 0:
            return
        verstrichen = time.monotonic() - self._letzter
        if (rest := self.mindestabstand_sec - verstrichen) > 0:
            time.sleep(rest)
        self._letzter = time.monotonic()


# ---------------------------------------------------------------------------
# Parsing-Hilfsfunktionen
# ---------------------------------------------------------------------------

# Unsichtbare Zeichen aus dem Redaktionssystem: `\xa0` (geschütztes Leerzeichen) steht überall
# in den SAB-Texten, `​`/`﻿`/`\xad` stammen aus dem WYSIWYG-Editor. Sie zählen für
# `str.split()` nicht als Whitespace — ohne diesen Schritt gilt ein optisch leerer Abschnitt als
# befüllt: Die Interreg-Seite lieferte so 15 Zeichen reine Nullbreiten-Leerzeichen als
# „Rechtsgrundlagen" (D-15).
_UNSICHTBAR = str.maketrans({"\xa0": " ", "​": "", "﻿": "", "\xad": ""})


def _clean(text: str | None) -> str | None:
    if not text:
        return None
    collapsed = " ".join(text.translate(_UNSICHTBAR).split())
    return collapsed or None


# Redaktionelle Platzhalter: Auf noch nicht befüllten Seiten steht in der Akkordeon-Karte
# statt des Inhalts eine rote Notiz an die Redaktion plus der Standard-Blindtext des
# Redaktionssystems. Beides ist für Besucher unsichtbar, weil die Karte zugeklappt ist —
# der Crawler liest sie trotzdem und hat sie als Programmbeschreibung gespeichert (D-15).
_REDAKTIONSHINWEIS_SELEKTOR = "span.text-danger"
_REDAKTIONSHINWEIS_MARKER = "hinweise zum befüllen des templates"
_BLINDTEXT_MARKER = "a paragraph is a self-contained unit of a discourse"
# Unaufgeloeste Vorlagen-Variablen des Redaktionssystems, z. B. „{{Vordruck Titel | 12345}}".
_VORLAGEN_VARIABLE = re.compile(r"\{\{[^{}]{0,120}\}\}")


def _ohne_redaktionsplatzhalter(body: Tag) -> str | None:
    """Gibt den Kartentext ohne Redaktionsnotiz und Blindtext zurück, sonst None.

    Arbeitet auf einer Kopie, damit derselbe Knoten für andere Auswertungen unberührt bleibt.
    """
    kopie = BeautifulSoup(str(body), "html.parser")
    for hinweis in kopie.select(_REDAKTIONSHINWEIS_SELEKTOR):
        if _REDAKTIONSHINWEIS_MARKER in hinweis.get_text(" ", strip=True).lower():
            hinweis.decompose()

    text = _clean(kopie.get_text(" ", strip=True))
    if not text:
        return None

    ohne_blindtext = re.sub(
        re.escape(_BLINDTEXT_MARKER) + r".*?(?:longer prose\.|$)",
        "",
        text,
        flags=re.IGNORECASE | re.DOTALL,
    )
    return _clean(_VORLAGEN_VARIABLE.sub("", ohne_blindtext))


def _abschnitte(scope: Tag) -> dict[str, str]:
    """Liest die Akkordeon-Karten der Detailseite als {Label: Text}.

    Aufbau je Karte: `div.card-header > h3` trägt das Label, der folgende Geschwisterknoten
    (`div.accordeoncollapse`) den Inhalt. Nur die in `_ABSCHNITTE` gelisteten Labels werden
    übernommen — die Seiten führen daneben FAQ-Karten mit freien Überschriften.

    Karten, die nur Redaktionsplatzhalter enthalten, gelten als leer: Die Seite ist dann
    schlicht noch nicht befüllt, und ein leerer Abschnitt ist ehrlicher als Blindtext.
    """
    ergebnis: dict[str, str] = {}
    for header in scope.select(_CARD_HEADER_SELECTOR):
        ueberschrift = header.find(["h2", "h3", "h4"])
        if ueberschrift is None:
            continue
        label = _clean(ueberschrift.get_text(" ", strip=True))
        if label not in _ABSCHNITTE:
            continue
        body = header.find_next_sibling()
        if body is None:
            continue
        if (text := _ohne_redaktionsplatzhalter(body)):
            ergebnis.setdefault(label, text)
    return ergebnis


def _extrahiere_foerdergeber(rechtsgrundlagen: str | None) -> str:
    """Liest den Fördergeber aus dem Richtlinientitel („Richtlinie des SMWA zur Förderung …").

    Die SAB ist nur Bewilligungsstelle, nie Geber. Der Abschnitt „Rechtsgrundlagen" listet oft
    MEHRERE Vorschriften (Richtlinie + Bekanntmachungen + Nebenbestimmungen anderer Ressorts);
    der Titel der erlassenden Stelle steht dabei zuverlässig zuerst. Deshalb gewinnt der Treffer
    mit der KLEINSTEN Textposition, nicht der erste Listeneintrag — sonst entschiede die
    Reihenfolge in `_RESSORT_GEBER` darüber, welches Ministerium gewinnt.

    Ohne Treffer: `_GEBER_FALLBACK`. Das ist der ehrliche Wert für Verordnungen, die gar kein
    Ressort nennen („Sächsische Ganztagsangebotsverordnung").
    """
    if not rechtsgrundlagen:
        return _GEBER_FALLBACK

    low = rechtsgrundlagen.lower()
    bester: tuple[int, str] | None = None

    for stichwort, geber in (*_RESSORT_GEBER, *_BUNDES_GEBER):
        pos = low.find(stichwort)
        if pos >= 0 and (bester is None or pos < bester[0]):
            bester = (pos, geber)

    for kuerzel, geber in _RESSORT_KUERZEL:
        if (treffer := _KUERZEL_RE[kuerzel].search(rechtsgrundlagen)):
            pos = treffer.start()
            if bester is None or pos < bester[0]:
                bester = (pos, geber)

    return bester[1] if bester else _GEBER_FALLBACK


def _extrahiere_org_typen(empfaenger: str | None) -> list[str]:
    """Liest kanonische Org-Typen aus dem „Wer wird gefördert?"-Freitext (Org-Typ-Achse).

    Der Rohtext ist ein ganzer Satz (>60 Z.) und würde von normalisiere_zielgruppen komplett
    verworfen → hier per Substring-Keyword-Scan auf kanonische Werte abgebildet.
    """
    if not empfaenger:
        return []
    low = empfaenger.lower()
    roh = [kanonisch for stichwort, kanonisch in _ORGTYP_KEYWORDS if stichwort in low]
    return normalisiere_zielgruppen(roh)


def _parse_frist(antragstellung: str | None) -> tuple[date | None, str | None]:
    """Leitet (frist, bewerbungsfrist_text) aus dem Antragstellungs-Abschnitt ab.

    Ein Datum gilt nur als Frist, wenn es kurz HINTER einem Fristsignal steht
    (`_FRIST_SIGNALE`) — sonst bliebe es geraten (siehe Kommentar dort). Wiederkehrende
    Fristen der SAB tragen ohnehin kein Jahr („bis zum 30.09. des laufenden Jahres für das
    Folgejahr") und werden bewusst NICHT zu einem Datum ergänzt; der Rohtext bleibt in
    `extra["antragstellung"]` erhalten. Erkannte Rolling-Formulierungen liefern das Keyword,
    aus dem db_writer `antragsstatus="offen"` ableitet.
    """
    if not antragstellung:
        return None, None

    low = antragstellung.lower()

    for signal in _FRIST_SIGNALE:
        start = low.find(signal)
        while start >= 0:
            fenster = antragstellung[start:start + _FRIST_FENSTER]
            if (treffer := _DATE_RE.search(fenster)):
                try:
                    return date(int(treffer.group(3)), int(treffer.group(2)),
                                int(treffer.group(1))), None
                except ValueError:
                    pass  # unplausibles Datum (z. B. 31.02.) → weitersuchen
            start = low.find(signal, start + 1)

    if any(hinweis in low for hinweis in _ROLLING_HINTS):
        return None, "laufend"
    return None, None


# ---------------------------------------------------------------------------
# Detailseiten-Parsing
# ---------------------------------------------------------------------------

def _parse_detail_page(
    soup: BeautifulSoup, pfad: str, kategorien: list[str], ist_regranting: bool,
) -> RawRecord | None:
    scope = soup.select_one(_DETAIL_SCOPE) or soup

    titel_el = scope.find("h1")
    titel = _clean(titel_el.get_text(" ", strip=True)) if titel_el else None
    if not titel:
        return None

    untertitel = None
    if titel_el is not None and (h2 := titel_el.find_next("h2")) is not None:
        untertitel = _clean(h2.get_text(" ", strip=True))

    abschnitte = _abschnitte(scope)

    # Beschreibung: Untertitel (Einzeiler mit dem Förderzweck) + „Was wird gefördert?".
    teile = [t for t in (untertitel, abschnitte.get(_A_GEGENSTAND)) if t]
    if ist_regranting:
        teile.insert(0, _REGRANTING_HINWEIS)
    beschreibung = " ".join(teile) or None

    frist, frist_text = _parse_frist(abschnitte.get(_A_ANTRAGSTELLUNG))

    zielgruppen = _extrahiere_org_typen(abschnitte.get(_A_EMPFAENGER))
    if ist_regranting and "Vereine" not in zielgruppen:
        # Ohne einen vereinskompatiblen Org-Typ fiele das Programm in Matching-Stufe 1 für
        # JEDE Vereins-Anfrage raus — die Aufnahme wäre wirkungslos (siehe Modul-Docstring).
        zielgruppen.append("Vereine")

    themenfelder = normalisiere_themenfelder(
        [t for k in kategorien if (t := _KATEGORIE_THEMENFELD.get(k))]
    )

    extra: dict[str, Any] = {"sab_kategorien": kategorien}
    if untertitel:
        extra["untertitel"] = untertitel
    for label, schluessel in (
        (_A_EMPFAENGER, "zuwendungsempfaenger"),
        (_A_VORAUSSETZUNGEN, "voraussetzungen"),
        (_A_KONDITIONEN, "konditionen"),
        (_A_ANTRAGSTELLUNG, "antragstellung"),
        (_A_RECHTSGRUNDLAGEN, "rechtsgrundlagen"),
    ):
        if (wert := abschnitte.get(label)):
            extra[schluessel] = wert
    if (richtlinien := _richtlinien_links(scope)):
        extra["richtlinien_links"] = richtlinien
    if frist_text:
        extra["bewerbungsfrist_text"] = frist_text
    if ist_regranting:
        extra["antragsweg"] = "ueber_kommune"
        extra["antragsweg_hinweis"] = _REGRANTING_HINWEIS

    return RawRecord(
        titel=titel,
        foerdergeber=_extrahiere_foerdergeber(abschnitte.get(_A_RECHTSGRUNDLAGEN)),
        quellen_url=BASE_URL + pfad,
        beschreibung=beschreibung,
        region=["Sachsen"],  # Landesförderbank — fördert ausschließlich in Sachsen
        themenfelder=themenfelder,
        foerderarten=[],  # Architektur-Regel: KI-Stufe-2 befüllt dieses Feld
        zielgruppen=zielgruppen,
        betrag_max=None,  # Konditionen nennen Prozente/Bagatellgrenzen → siehe Modul-Docstring
        frist=frist,
        extra=extra,
    )


def _richtlinien_links(scope: Tag) -> list[str]:
    """Sammelt die revosax-Links aus „Rechtsgrundlagen" (Richtlinientext im Wortlaut)."""
    links: list[str] = []
    for header in scope.select(_CARD_HEADER_SELECTOR):
        ueberschrift = header.find(["h2", "h3", "h4"])
        if ueberschrift is None:
            continue
        if _clean(ueberschrift.get_text(" ", strip=True)) != _A_RECHTSGRUNDLAGEN:
            continue
        body = header.find_next_sibling()
        if body is None:
            continue
        for a in body.find_all("a", href=True):
            if "revosax" in a["href"] and a["href"] not in links:
                links.append(a["href"])
    return links


# ---------------------------------------------------------------------------
# Enumeration
# ---------------------------------------------------------------------------

def _programm_pfade(soup: BeautifulSoup) -> list[str]:
    """Liest die Programmpfade einer Kategorieseite aus den Programmkacheln.

    Rückgabe in DEKODIERTER Form ("/integrative-maßnahmen1") — das ist der Natural Key.
    Fremd-Hosts und Tiefenpfade (Dokumente, Portal) werden verworfen.
    """
    pfade: list[str] = []
    for a in soup.select(_TILE_SELECTOR):
        href = a["href"]
        zerlegt = urlparse(urljoin(BASE_URL, href))
        if zerlegt.netloc and zerlegt.netloc not in urlparse(BASE_URL).netloc:
            continue
        pfad = unquote(zerlegt.path).rstrip("/")
        if pfad.count("/") != 1 or len(pfad) < 4 or "." in pfad:
            continue
        if pfad not in pfade:
            pfade.append(pfad)
    return pfade


def _dedupe(records: list[RawRecord]) -> list[RawRecord]:
    """Führt Records gleicher quellen_url zusammen (ein Programm hängt unter mehreren Kategorien).

    Die Detailseite ist kategorie-unabhängig identisch, daher gewinnt der erste Record;
    region/themenfelder/zielgruppen und die Kategorienliste in `extra` werden vereinigt.
    PFLICHT, weil db_writer innerhalb eines Laufs NICHT dedupliziert.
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
        _vereinige(vorhanden.extra.setdefault("sab_kategorien", []),
                   rec.extra.get("sab_kategorien", []))
    return list(by_url.values())


# ---------------------------------------------------------------------------
# Hauptklasse
# ---------------------------------------------------------------------------

class SabCrawler(BaseCrawler):

    @property
    def quelle_info(self) -> QuelleInfo:
        return QuelleInfo(
            name="Sächsische Aufbaubank – Förderprogramme",
            url=START_URL,
            typ="static",
        )

    def __init__(
        self,
        kategorien: list[str],
        regranting_programme: list[str],
        timeout: int,
        rate_limit_sec: float,
        workers: int,
    ) -> None:
        # workers nur der Schnittstellen-Konsistenz halber: die Detailseiten werden sequenziell
        # mit Rate-Limit geladen (~90 Seiten, höflich gegenüber einer Landesbank).
        self.kategorien = list(kategorien)
        self.regranting_programme = list(regranting_programme)
        self.timeout = max(1, timeout)
        self.rate_limit_sec = max(0.0, rate_limit_sec)
        self.workers = max(1, workers)

    def crawl(self) -> list[RawRecord]:
        if not self.kategorien and not self.regranting_programme:
            logger.warning("SAB-Crawler ohne konfigurierte Kategorien/Programme — nichts zu tun.")
            return []

        logger.info(
            "SAB-Crawl startet: %s Kategorieseiten + %s Einzelprogramme (Re-Granting).",
            len(self.kategorien), len(self.regranting_programme),
        )

        # pfad -> Kategorien, unter denen er gefunden wurde (Reihenfolge stabil)
        gefunden: dict[str, list[str]] = {}
        fehler = 0
        tote_links = 0
        limiter = _RateLimiter(self.rate_limit_sec)

        try:
            with _session_scope() as session:
                for kategorie in self.kategorien:
                    url = _pfad_zu_url(kategorie)
                    try:
                        limiter.warte()
                        soup = _get_page(session, url, self.timeout)
                    except requests.RequestException:
                        fehler += 1
                        logger.exception("Kategorieseite konnte nicht geladen werden: %s", url)
                        continue
                    pfade = _programm_pfade(soup)
                    if not pfade:
                        logger.warning(
                            "Keine Programmkacheln auf %s — Selektor %r prüfen "
                            "(Seitenstruktur möglicherweise geändert).", url, _TILE_SELECTOR,
                        )
                    for pfad in pfade:
                        gefunden.setdefault(pfad, []).append(kategorie)

                # Re-Granting-Programme sind Einzelseiten aus dem Zweig „Öffentliche Kunden";
                # sie stehen auf keiner der Vereins-Kategorieseiten.
                for pfad in self.regranting_programme:
                    gefunden.setdefault(pfad, [])

                logger.info("%s eindeutige Programmseiten gefunden.", len(gefunden))

                regranting = set(self.regranting_programme)
                records: list[RawRecord] = []
                for pfad, kategorien in gefunden.items():
                    url = _pfad_zu_url(pfad)
                    try:
                        limiter.warte()
                        soup = _get_page(session, url, self.timeout)
                        rec = _parse_detail_page(soup, pfad, kategorien, pfad in regranting)
                    except requests.HTTPError as exc:
                        # 404 = verwaiste Kachel auf der Kategorieseite (Quellenfehler der SAB,
                        # kein Crawler-Fehler) → knapp warnen statt Traceback, Lauf fortsetzen.
                        if exc.response is not None and exc.response.status_code == 404:
                            tote_links += 1
                            logger.warning("Toter Kachel-Link auf der Quelle (404): %s", url)
                            continue
                        fehler += 1
                        logger.exception("Detailseite konnte nicht geladen werden: %s", url)
                        continue
                    except requests.RequestException:
                        fehler += 1
                        logger.exception("Detailseite konnte nicht geladen werden: %s", url)
                        continue
                    except Exception:
                        fehler += 1
                        logger.exception("Detailseite konnte nicht geparst werden: %s", url)
                        continue
                    if rec is None:
                        fehler += 1
                        logger.warning("Kein Titel (h1) auf Detailseite: %s", url)
                        continue
                    records.append(rec)
        except requests.RequestException:
            logger.exception("SAB-Crawl abgebrochen (Netzwerkfehler).")
            raise

        if not records:
            logger.warning(
                "SAB-Crawler hat keine Datensätze erzeugt. Mögliche Ursache: Kachel- oder "
                "Akkordeon-Struktur der Seite geändert."
            )
            return []

        dedupliziert = _dedupe(records)
        ohne_geber = sum(1 for r in dedupliziert if r.foerdergeber == _GEBER_FALLBACK)
        mit_frist = sum(1 for r in dedupliziert if r.frist is not None)
        logger.info(
            "SAB-Crawl abgeschlossen: %s Records (vor Dedup: %s) aus %s Kategorieseiten, "
            "%s tote Kachel-Links (404, Quellenfehler), %s Fehler, "
            "%s ohne erkanntes Ressort (Fallback %r), %s mit hartem Fristdatum",
            len(dedupliziert), len(records), len(self.kategorien),
            tote_links, fehler, ohne_geber, _GEBER_FALLBACK, mit_frist,
        )
        return dedupliziert
