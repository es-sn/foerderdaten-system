"""Belegprüfung für KI-extrahierte Zahlen, Fristen und Regionen (E-14 Maßnahme 5, Review Befunde 2, 3, 13; C-27).

Ein Sprachmodell erfindet gelegentlich Beträge, Fristen oder Quoten, auch wenn der Prompt es
verbietet (belegt in C-11: KMU-innovativ 20 Mio., BBBsocial 2 Mio., beide ohne Fundstelle). Reiner
Python-Code prüft deshalb jeden solchen Wert gegen den Text, den das Modell gesehen hat. Ohne
Fundstelle wird der Wert verworfen. Kein Modellaufruf, keine Kosten.

Die Suche übersetzt Schreibweisen: „5.000 €“, „5000 Euro“, „5 Tsd.“ und „0,005 Mio.“ sind 5000;
„31.03.2027“, „31.3.27“ und „31. März 2027“ sind 2027-03-31; bei Quoten zählt auch die
Förderquote („80 % Förderquote“ belegt 20 % Eigenanteil).
"""
from __future__ import annotations

import re
from datetime import date

_MONATE = {
    "januar": 1, "jänner": 1, "februar": 2, "märz": 3, "maerz": 3, "april": 4, "mai": 5, "juni": 6,
    "juli": 7, "august": 8, "september": 9, "oktober": 10, "november": 11, "dezember": 12,
}

# Zahl mit deutschem Tausenderpunkt/-leerzeichen und Dezimalkomma, z. B. 5.000 | 5 000 | 12.500,50 | 0,5
_ZAHL = r"\d{1,3}(?:[.  ]\d{3})+(?:,\d+)?|\d+(?:,\d+)?"
_MULTIPLIKATOR = {
    "tsd": 1e3, "tausend": 1e3, "t€": 1e3, "teur": 1e3,
    "mio": 1e6, "million": 1e6, "millionen": 1e6,
    "mrd": 1e9, "milliarde": 1e9, "milliarden": 1e9,
}
_BETRAG_RE = re.compile(rf"({_ZAHL})\s*(tsd|tausend|t€|teur|mio|millionen|million|mrd|milliarden|milliarde)?\.?",
                        re.IGNORECASE)
_PROZENT_RE = re.compile(rf"({_ZAHL})\s*(?:%|prozent|v\.\s?h\.)", re.IGNORECASE)
_DATUM_NUM_RE = re.compile(r"\b(\d{1,2})\.\s?(\d{1,2})\.\s?(\d{4}|\d{2})\b")
_DATUM_ISO_RE = re.compile(r"\b(\d{4})-(\d{2})-(\d{2})\b")
_DATUM_TEXT_RE = re.compile(r"\b(\d{1,2})\.\s?(" + "|".join(_MONATE) + r")\s+(\d{4})\b", re.IGNORECASE)


def _als_zahl(roh: str) -> float:
    return float(re.sub(r"[.  ]", "", roh).replace(",", "."))


def betraege_im_text(text: str) -> set[float]:
    """Alle Zahlen im Text, mit Tausender- und Millionen-Kürzeln hochgerechnet."""
    werte: set[float] = set()
    for zahl, mult in _BETRAG_RE.findall(text):
        try:
            wert = _als_zahl(zahl)
        except ValueError:
            continue
        werte.add(wert)
        if mult:
            werte.add(wert * _MULTIPLIKATOR[mult.lower()])
    return werte


def prozente_im_text(text: str) -> set[float]:
    werte: set[float] = set()
    for zahl in _PROZENT_RE.findall(text):
        try:
            werte.add(_als_zahl(zahl))
        except ValueError:
            continue
    return werte


def daten_im_text(text: str) -> set[date]:
    gefunden: set[date] = set()
    for t, m, j in _DATUM_NUM_RE.findall(text):
        jahr = int(j) + 2000 if len(j) == 2 else int(j)
        _fuege_datum_hinzu(gefunden, jahr, int(m), int(t))
    for j, m, t in _DATUM_ISO_RE.findall(text):
        _fuege_datum_hinzu(gefunden, int(j), int(m), int(t))
    for t, monat, j in _DATUM_TEXT_RE.findall(text):
        _fuege_datum_hinzu(gefunden, int(j), _MONATE[monat.lower()], int(t))
    return gefunden


def _fuege_datum_hinzu(menge: set[date], jahr: int, monat: int, tag: int) -> None:
    try:
        menge.add(date(jahr, monat, tag))
    except ValueError:
        pass


def betrag_belegt(wert: float, text: str) -> bool:
    return any(abs(wert - kandidat) < 0.5 for kandidat in betraege_im_text(text))


def datum_belegt(wert: date, text: str) -> bool:
    return wert in daten_im_text(text)


def eigenanteil_belegt(quote: float, text: str) -> bool:
    """Eigenanteil in Prozent — belegt auch über die Förderquote (80 % Förderung = 20 % Eigenanteil)."""
    prozente = prozente_im_text(text)
    return any(abs(quote - p) < 0.01 or abs((100 - quote) - p) < 0.01 for p in prozente)


def _normalisiert(text: str) -> str:
    # »« kommen von Claude zurück, weil utils/claude_aufruf.py „“ so in den Prompt gibt (A-15)
    for zeichen in "„“”»«":
        text = text.replace(zeichen, '"')
    text = text.replace("’", "'")
    return re.sub(r"\s+", " ", text).strip().lower()


# C-27: Die Region riet die Extraktion am häufigsten — „bundesweit“ für ein Landesprogramm aus
# Rheinland-Pfalz, dessen Seite gar keine Region nennt. Belegt ist ein Land durch seinen Namen oder
# das Adjektiv („sächsische Aufbaubank“). Sachsen darf nicht durch Niedersachsen oder Sachsen-Anhalt
# belegt werden. „in Deutschland“ zählt als bundesweit, weil bundesweite Programme meist so schreiben.
_REGION_MUSTER: dict[str, str] = {
    "bundesweit": r"bundesweit|deutschlandweit|ganz(?:en|em)? deutschland|in deutschland|bundesgebiet",
    "Baden-Württemberg": r"baden-württemberg",
    "Bayern": r"bayern|bayerisch",
    "Berlin": r"berlin",
    "Brandenburg": r"brandenburg",
    "Bremen": r"bremen|bremisch",
    "Hamburg": r"hamburg",
    "Hessen": r"hessen|hessisch",
    "Mecklenburg-Vorpommern": r"mecklenburg|vorpommern",
    "Niedersachsen": r"niedersachsen|niedersächsisch",
    "Nordrhein-Westfalen": r"nordrhein-westfal|nordrhein-westfäl|\bnrw\b",
    "Rheinland-Pfalz": r"rheinland-pfalz|rheinland-pfälz",
    "Saarland": r"saarland|saarländisch",
    "Sachsen": r"(?<!nieder)(?:sachsen(?![- ]anhalt)|sächsisch)",
    "Sachsen-Anhalt": r"sachsen[- ]anhalt",
    "Schleswig-Holstein": r"schleswig-holstein",
    "Thüringen": r"thüringen|thüringisch",
}


def region_belegt(region: str, text: str) -> bool:
    """Bundesland oder „bundesweit“ im Text genannt; andere Werte (Städte, Kreise) wörtlich."""
    muster = _REGION_MUSTER.get(region) or re.escape(region.lower())
    return re.search(muster, _normalisiert(text)) is not None


def zitat_belegt(zitat: str, text: str) -> bool:
    """Wörtliches Zitat (Leerraum und Anführungszeichen vereinheitlicht)."""
    z = _normalisiert(zitat).strip('"')
    return bool(z) and z in _normalisiert(text)
