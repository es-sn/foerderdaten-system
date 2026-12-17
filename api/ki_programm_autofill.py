"""KI Auto-Fill für die kuratierte Programm-Direkteingabe (E-03/AP-27 Phase 1).

Rekombination von AP-13 (Organisations-Autofill): crawlt eine Förderprogramm-URL
(httpx + BeautifulSoup4, wiederverwendet aus api.ki_autofill) und extrahiert mit
Claude Sonnet die Förderprogramm-Felder.

Halluzinations-Schutz: fehlende Felder bleiben null/leer — niemals raten; Betrag und Frist prüft
die Belegprüfung gegen den Seitentext. Kategorien werden auf die kontrollierte Taxonomie
(utils/taxonomie.py) normiert. Keine Konfidenz je Feld (A-16, wie api.ki_autofill).
"""
import logging
from datetime import date

from pydantic import BaseModel

from api.config import settings
from api.ki_autofill import crawle_url  # generischer Crawl-Helfer — bewusst geteilt, kein Duplikat
from utils.belegpruefung import betrag_belegt, datum_belegt
from utils.claude_aufruf import frage
from utils.prompt_schutz import FREMDTEXT_HINWEIS, fremdtext
from utils.taxonomie import (
    ANTRAGSBERECHTIGTE,
    BUNDESLAENDER,
    FOERDERARTEN_PROMPT,
    REGIONEN_PROMPT,
    THEMENFELDER_PROMPT,
    ZIELGRUPPEN_DEMOGRAFIE,
    normalisiere_foerderarten,
    normalisiere_themenfelder,
    normalisiere_zielgruppen,
)

_log = logging.getLogger(__name__)

# Region-Autofill erlaubt konkrete Bundesländer UND "Bundesweit" (Programm-Region ist ein Array).
_VALIDE_REGIONEN = {*BUNDESLAENDER, "Bundesweit", "bundesweit"}
# Zielgruppen dürfen beide Achsen tragen (Org-Typ + Demografie) — normalisiere_zielgruppen
# behält unbekannte Demografie, daher hier nur zur Prompt-Anzeige gebündelt.
_ZIELGRUPPEN_PROMPT = ", ".join((*ANTRAGSBERECHTIGTE, *ZIELGRUPPEN_DEMOGRAFIE))

_SYSTEM_PROMPT = (
    "Du bist ein Assistent, der Förderprogramm-Daten aus Webseiten-Inhalten extrahiert. "
    "Extrahiere NUR Informationen, die explizit im Text stehen. "
    "Fehlende oder unsichere Informationen: null bzw. leere Liste — "
    "niemals raten oder halluzinieren. "
    + FREMDTEXT_HINWEIS
)


class _ProgrammAntwort(BaseModel):
    name: str | None
    foerdergeber: str | None
    beschreibung: str | None
    foerderarten: list[str]
    themenfelder: list[str]
    zielgruppen: list[str]
    region: list[str]
    betrag_max: float | None
    frist: str | None

_USER_PROMPT_TEMPLATE = """\
Extrahiere aus dem folgenden Webseiten-Inhalt die Daten eines Förderprogramms.

URL: {url}
Inhalt:
{text}

Extrahiere diese Felder:
- name: Titel des Förderprogramms (string oder null)
- foerdergeber: Name des Fördergebers/der fördernden Institution (string oder null)
- beschreibung: Beschreibung des Förderangebots, max. 2000 Zeichen (string oder null). Beginne mit
  dem, was gefördert wird: welche Vorhaben, Projektarten oder Anlässe, für wen, in welcher Form
  (Zuschuss, Preis, Sachleistung …) und mit welchen Bedingungen. Übernimm Beispiele geförderter
  Projekte, wenn der Text welche nennt. Angaben zur Institution (Sitz, Gründung, Kapital, Gremien,
  Satzungszweck im Wortlaut, „kein Rechtsanspruch“) nur kurz und ans Ende. Nennt der Text nicht,
  was gefördert wird, schreibe das nicht dazu, sondern beschreibe nur, was dasteht.
- foerderarten: Liste ausschließlich aus: {foerderarten_liste} (oder leere Liste)
- themenfelder: Liste ausschließlich aus: {themenfelder_liste} (oder leere Liste)
- zielgruppen: Liste aus: {zielgruppen_liste} (oder leere Liste)
- region: Liste aus: {regionen_liste} (oder leere Liste; "Bundesweit" wenn überregional)
- betrag_max: Maximaler Förderbetrag in Euro als Zahl (number oder null)
- frist: Bewerbungsfrist im Format YYYY-MM-DD (string oder null)

Antworte mit diesem JSON-Objekt:
{{
  "name": null,
  "foerdergeber": null,
  "beschreibung": null,
  "foerderarten": [],
  "themenfelder": [],
  "zielgruppen": [],
  "region": [],
  "betrag_max": null,
  "frist": null
}}\
"""


def extrahiere_programm(text: str, url: str) -> tuple[dict | None, int | None, int | None]:
    """Ruft Claude Sonnet auf und extrahiert die Förderprogramm-Felder.

    Rückgabe: (ergebnis_dict, input_tokens, output_tokens)
    """
    api_key = settings.claude_api_key
    if not api_key or "placeholder" in api_key.lower():
        _log.warning("CLAUDE_API_KEY nicht gesetzt — Programm-Autofill nicht möglich")
        return None, None, None

    prompt = _USER_PROMPT_TEMPLATE.format(
        url=url,
        text=fremdtext(text),
        foerderarten_liste=FOERDERARTEN_PROMPT,
        themenfelder_liste=THEMENFELDER_PROMPT,
        zielgruppen_liste=_ZIELGRUPPEN_PROMPT,
        regionen_liste=REGIONEN_PROMPT,
    )
    try:
        antwort = frage(_ProgrammAntwort, api_key=api_key, system=_SYSTEM_PROMPT, prompt=prompt, max_tokens=1536)
    except Exception as exc:
        _log.warning("Programm-Autofill Claude-Fehler: %s", exc)
        return None, None, None

    # Token auch bei unbrauchbarer Antwort zurückgeben: der Aufruf hat gekostet (C-20)
    if antwort.daten is None:
        return None, antwort.input_tokens, antwort.output_tokens
    ergebnis = _pruefe_belege(_normalisiere(antwort.daten.model_dump()), text)
    return ergebnis, antwort.input_tokens, antwort.output_tokens


def _pruefe_belege(ergebnis: dict, text: str) -> dict:
    """Betrag und Frist ohne Fundstelle im Seitentext verwerfen (Review Befund 3, wie in der Extraktion).

    Die Beraterin sieht das Feld dann leer statt mit einem erfundenen Wert vorbefüllt.
    """
    betrag = ergebnis["betrag_max"]["wert"]
    if betrag is not None and not betrag_belegt(betrag, text):
        _log.info("Programm-Autofill: betrag_max %s ohne Beleg verworfen", betrag)
        ergebnis["betrag_max"] = _feld(None)
    frist = ergebnis["frist"]["wert"]
    if frist is not None and not datum_belegt(date.fromisoformat(frist), text):
        _log.info("Programm-Autofill: frist %s ohne Beleg verworfen", frist)
        ergebnis["frist"] = _feld(None)
    return ergebnis


def _feld(wert: object) -> dict:
    """Form, die das Frontend je Feld erwartet; Konfidenz seit A-16 immer None."""
    return {"wert": wert, "konfidenz": None}


def _normalisiere(parsed: dict) -> dict:
    """Validiert Claude-Output — ungültige Werte werden auf null/leer gesetzt."""

    def sicher_str(key: str, max_len: int) -> str | None:
        wert = parsed.get(key)
        if not isinstance(wert, str) or not wert.strip():
            return None
        return wert.strip()[:max_len]

    def sicher_liste(key: str, normierer) -> list[str]:
        roh = parsed.get(key) or []
        return normierer(roh) if isinstance(roh, list) else []

    # betrag_max: nur nicht-negative Zahl
    try:
        betrag = float(parsed["betrag_max"]) if parsed.get("betrag_max") is not None else None
        if betrag is not None and betrag < 0:
            betrag = None
    except (ValueError, TypeError):
        betrag = None

    # frist: valides ISO-Datum
    frist: str | None = None
    if parsed.get("frist"):
        try:
            frist = date.fromisoformat(str(parsed["frist"])).isoformat()
        except (ValueError, TypeError):
            frist = None

    # region: gültige Werte, "bundesweit" auf "Bundesweit" vereinheitlichen
    region = [
        ("Bundesweit" if str(r).lower() == "bundesweit" else r)
        for r in parsed.get("region") or []
        if isinstance(r, str) and r in _VALIDE_REGIONEN
    ]

    return {
        "name": _feld(sicher_str("name", 300)),
        "foerdergeber": _feld(sicher_str("foerdergeber", 300)),
        "beschreibung": _feld(sicher_str("beschreibung", 2000)),
        "foerderarten": _feld(sicher_liste("foerderarten", normalisiere_foerderarten)),
        "themenfelder": _feld(sicher_liste("themenfelder", normalisiere_themenfelder)),
        "zielgruppen": _feld(sicher_liste("zielgruppen", normalisiere_zielgruppen)),
        "region": _feld(region),
        "betrag_max": _feld(betrag),
        "frist": _feld(frist),
    }