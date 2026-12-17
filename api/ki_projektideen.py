"""KI-Projektideen-Schärfung (AP-14, US-4.1). Die Förder-Strategie (US-4.2) ist seit 2026-11-18 ausgebaut.

Claude Sonnet only — kein lokales Modell, da kreative/strategische Ausgabe
direkt an Beraterinnen geht und Qualität Vorrang hat.
"""
import logging

from pydantic import BaseModel

from api.config import settings as api_settings
from utils.claude_aufruf import frage
from utils.prompt_schutz import FREMDTEXT_HINWEIS, fremdtext, injection_verdacht
from utils.taxonomie import FOERDERARTEN_PROMPT, FOERDERARTEN_SET

_log = logging.getLogger(__name__)

_SYSTEM_PROMPT_SCHAERFEN = (
    "Du bist ein erfahrener Förderberater in Deutschland. "
    "Du hilfst Beraterinnen, vage Projektideen gemeinnütziger Vereine in "
    "konkrete, förderfähige Projektbeschreibungen umzuwandeln. "
    "Fehlende Informationen: null — niemals erfinden. "
    + FREMDTEXT_HINWEIS
)

_USER_PROMPT_SCHAERFEN = """\
Entwickle aus diesem Freitext-Impuls eine strukturierte, förderfähige Projektbeschreibung.

IMPULS:
{freitext}

Erstelle eine Projektbeschreibung mit diesen Feldern:
- projekttitel: Prägnanter Projekttitel (max. 80 Zeichen)
- kurzbeschreibung: Fließtext in ca. 150 Wörtern — Was soll das Projekt tun? Warum ist es wichtig?
- zielgruppe: Wer profitiert direkt vom Projekt? (1–2 Sätze)
- massnahmen: Konkrete Maßnahmen/Aktivitäten die geplant sind (2–5 Stichpunkte als Liste)
- wirkung: Welche messbare Wirkung soll das Projekt erzielen? (1–2 Sätze)
- laufzeit_monate: Geschätzte Projektlaufzeit in Monaten (Zahl, oder null)
- budget_schaetzung: Geschätztes Gesamtbudget in Euro (Zahl, oder null wenn völlig unklar)
- hinweis_foerderarten: Liste der Förderarten die typischerweise zu diesem Projekttyp passen, aus: {foerderarten_liste}

Antworte mit diesem JSON:
{{
  "projekttitel": null,
  "kurzbeschreibung": null,
  "zielgruppe": null,
  "massnahmen": [],
  "wirkung": null,
  "laufzeit_monate": null,
  "budget_schaetzung": null,
  "hinweis_foerderarten": []
}}\
"""

_FOERDERARTEN_VALIDE = FOERDERARTEN_SET  # geteilte Taxonomie statt lokaler Duplikate (Auffälligkeit 2)


class _ProjektideeAntwort(BaseModel):
    projekttitel: str | None
    kurzbeschreibung: str | None
    zielgruppe: str | None
    massnahmen: list[str]
    wirkung: str | None
    laufzeit_monate: float | None
    budget_schaetzung: float | None
    hinweis_foerderarten: list[str]


def _baue_prompt_schaerfen(freitext: str) -> str:
    # C-29: Der Impuls stammt oft aus Unterlagen der Anfragenden
    return _USER_PROMPT_SCHAERFEN.format(
        freitext=fremdtext(freitext[:2000]),
        foerderarten_liste=FOERDERARTEN_PROMPT,
    )


def schaerfe_projektidee(freitext: str) -> tuple[dict | None, int | None, int | None]:
    """Wandelt Freitext-Impuls in strukturierte Projektbeschreibung um.

    Rückgabe: (ergebnis, input_tokens, output_tokens)
    """
    api_key = api_settings.claude_api_key
    if not api_key or "placeholder" in api_key.lower():
        _log.warning("CLAUDE_API_KEY nicht gesetzt — Projektideen-Schärfung nicht möglich")
        return None, None, None

    fund = injection_verdacht(freitext)
    if fund:
        _log.warning("Projektideen-Schärfung: verdächtige Formulierung im Impuls: %r", fund)
    prompt = _baue_prompt_schaerfen(freitext)
    try:
        antwort = frage(_ProjektideeAntwort, api_key=api_key, system=_SYSTEM_PROMPT_SCHAERFEN, prompt=prompt, max_tokens=1500,
                    effort="medium")
    except Exception as exc:
        _log.warning("Projektideen-Schärfung Claude-Fehler: %s", exc)
        return None, None, None

    # Token auch bei unbrauchbarer Antwort zurückgeben: der Aufruf hat gekostet (C-20)
    if antwort.daten is None:
        return None, antwort.input_tokens, antwort.output_tokens
    return _normalisiere_projektidee(antwort.daten.model_dump()), antwort.input_tokens, antwort.output_tokens


def _normalisiere_projektidee(parsed: dict) -> dict:
    def sicher_str(key: str, max_len: int | None = None) -> str | None:
        v = parsed.get(key)
        if not isinstance(v, str) or not v.strip():
            return None
        v = v.strip()
        return v[:max_len] if max_len else v

    def sicher_liste_str(key: str) -> list[str]:
        v = parsed.get(key)
        if not isinstance(v, list):
            return []
        return [x for x in v if isinstance(x, str) and x.strip()]

    def sicher_liste_foerderarten(key: str) -> list[str]:
        v = parsed.get(key)
        if not isinstance(v, list):
            return []
        return [x for x in v if isinstance(x, str) and x in _FOERDERARTEN_VALIDE]

    def sicher_zahl(key: str, min_val: float = 0) -> float | None:
        v = parsed.get(key)
        try:
            val = float(v) if v is not None else None
            return val if val is not None and val > min_val else None
        except (TypeError, ValueError):
            return None

    return {
        "projekttitel": sicher_str("projekttitel", 80),
        "kurzbeschreibung": sicher_str("kurzbeschreibung"),
        "zielgruppe": sicher_str("zielgruppe"),
        "massnahmen": sicher_liste_str("massnahmen"),
        "wirkung": sicher_str("wirkung"),
        "laufzeit_monate": sicher_zahl("laufzeit_monate"),
        "budget_schaetzung": sicher_zahl("budget_schaetzung"),
        "hinweis_foerderarten": sicher_liste_foerderarten("hinweis_foerderarten"),
    }
