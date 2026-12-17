"""Sichtbarer Text einer Webseite für die Modelle (E-20, Review Befund 40).

Die drei Stellen, die Seiten selbst abrufen (Stufe 2b, Stufe 2c, Autofill), bereinigen gleich.
Neben Skripten, Navigation und Formularen fällt auch heraus, was im Browser verborgen ist: Dort
würde ein Angreifer Anweisungen an die Modelle verstecken, die die Beraterin auf der Seite nie sieht.
Text, der nur über ein externes Stylesheet unsichtbar wird, fängt das nicht ab.
"""
import re

from bs4 import BeautifulSoup, Tag

_NICHT_INHALT = ["script", "style", "noscript", "template", "nav", "footer", "header", "form"]
_VERSTECKT_STIL = re.compile(r"display\s*:\s*none|visibility\s*:\s*hidden", re.IGNORECASE)


def _ist_versteckt(tag: Tag) -> bool:
    if tag.has_attr("hidden"):
        return True
    if str(tag.get("aria-hidden", "")).lower() == "true":
        return True
    return bool(_VERSTECKT_STIL.search(str(tag.get("style", ""))))


def sichtbare_suppe(html: str) -> BeautifulSoup:
    """Parst HTML und entfernt alles, was kein sichtbarer Seiteninhalt ist. `<head>` bleibt."""
    suppe = BeautifulSoup(html, "html.parser")
    for tag in suppe(_NICHT_INHALT):
        tag.decompose()
    for tag in [t for t in suppe.find_all(True) if _ist_versteckt(t)]:
        if not tag.decomposed:
            tag.decompose()
    return suppe


def sichtbarer_text(html: str) -> str:
    """Sichtbarer Text der Seite, Leerraum auf einzelne Leerzeichen reduziert."""
    text = sichtbare_suppe(html).get_text(separator=" ", strip=True)
    return re.sub(r"\s+", " ", text).strip()
