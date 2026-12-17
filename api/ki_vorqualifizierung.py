"""KI-Vorqualifizierung für Beratungsanfragen (AP-12, US-1.2).

Analysiert anliegen_freitext + projektidee_freitext und schlägt
Themenfelder, Zielgruppe, Förderart und ggf. einen Weiterleitungshinweis vor.
Primär: das lokale Modell aus `vorqualifizierung_model` (ki_pipeline/config.py, Standard
llama3.2:3b — NICHT qwen2.5:7b, wie hier bis 2026-09-20 stand). Fallback: Claude Sonnet.
"""
import json
import logging

import httpx
from pydantic import BaseModel

from api.config import settings
from ki_pipeline.config import KIPipelineSettings
from utils.claude_aufruf import frage
from utils.prompt_schutz import FREMDTEXT_HINWEIS, fremdtext, injection_verdacht
from utils.taxonomie import (
    FOERDERARTEN_PROMPT,
    THEMENFELDER_PROMPT,
    normalisiere_foerderarten,
    normalisiere_themenfelder,
)

_log = logging.getLogger(__name__)

_SYSTEM_PROMPT = (
    "Du bist ein erfahrener Berater für gemeinnützige Förderung in Deutschland. "
    "Analysiere die Anfrage eines Vereins und extrahiere strukturierte Informationen. "
    "Antworte AUSSCHLIESSLICH mit validem JSON. Keine Erklärungen, kein Markdown. "
    "Fehlende Informationen: null oder leere Liste — niemals raten. "
    + FREMDTEXT_HINWEIS
)

# C-29: Beim kleinen llama3.2:3b wirkt der Hinweis nicht zuverlässig (C-16). Eine feste Regel vor
# dem Modell wie im Vorfilter wäre hier überzogen: die Antwort ist ein Vorschlag mit festen
# Wertelisten, den die Beraterin sieht. Verdachtsfälle werden darum nur protokolliert.
_USER_PROMPT_TEMPLATE = """\
Analysiere diese Förderanfrage eines gemeinnützigen Vereins:

{anfrage}

Bestimme:
- themenfelder: Wähle nur zutreffende aus GENAU dieser Liste (keine eigenen Begriffe): {themenfelder_liste}
- zielgruppe: Hauptzielgruppe als kurze Beschreibung (z.B. "Jugendliche im ländlichen Raum", "Senioren mit Pflegebedarf")
- foerderart: Bevorzugte Förderart(en) aus GENAU dieser Liste (keine eigenen Begriffe): {foerderarten_liste}
- weiterleitungshinweis: null — oder kurzer Hinweis wenn die Anfrage nicht zu Förderprogrammen passt \
(z.B. "Anfrage betrifft eher kommunale Zuständigkeit" oder "Kein Förderbedarf erkennbar")

Antworte mit diesem JSON:
{{
  "themenfelder": [],
  "zielgruppe": null,
  "foerderart": [],
  "weiterleitungshinweis": null
}}\
"""


class _VorqualifizierungAntwort(BaseModel):
    """Antwortform für den Claude-Fallback. Der Prompt bleibt mit dem lokalen Modell geteilt,
    das kein Schema kennt — darum steht die Form dort weiterhin als Beispiel."""

    themenfelder: list[str]
    zielgruppe: str | None
    foerderart: list[str]
    weiterleitungshinweis: str | None


def _baue_prompt(anliegen: str, projektidee: str) -> str:
    return _USER_PROMPT_TEMPLATE.format(
        anfrage=fremdtext(f"Anliegen: {anliegen}\nProjektidee: {projektidee}"),
        themenfelder_liste=THEMENFELDER_PROMPT,
        foerderarten_liste=FOERDERARTEN_PROMPT,
    )


def vorqualifiziere(
    anliegen: str,
    projektidee: str | None,
    settings: KIPipelineSettings,
) -> tuple[dict | None, int | None, int | None]:
    """Führt KI-Vorqualifizierung durch — Ollama zuerst, Claude als Fallback.

    Rückgabe: (ergebnis, claude_input_tokens, claude_output_tokens)
    Tokens sind None wenn Ollama genutzt wurde.
    """
    fund = injection_verdacht(f"{anliegen}\n{projektidee or ''}")
    if fund:
        _log.warning("Vorqualifizierung: verdächtige Formulierung in der Anfrage: %r", fund)
    ergebnis = _via_ollama(anliegen, projektidee or "", settings)
    if ergebnis is not None:
        return ergebnis, None, None

    _log.info("Claude-Fallback für Vorqualifizierung wegen Ollama-Fehler")
    ergebnis, input_tok, output_tok = _via_claude(anliegen, projektidee or "")
    return ergebnis, input_tok, output_tok


def _via_ollama(
    anliegen: str,
    projektidee: str,
    settings: KIPipelineSettings,
) -> dict | None:
    prompt = _baue_prompt(anliegen[:1500], projektidee[:1000])
    payload = {
        "model": settings.vorqualifizierung_model,
        "messages": [
            {"role": "system", "content": _SYSTEM_PROMPT},
            {"role": "user", "content": prompt},
        ],
        "stream": False,
        "format": "json",
        "keep_alive": -1,  # Modell nach Aufruf im RAM behalten (kein Kaltstart beim nächsten Aufruf)
    }
    try:
        with httpx.Client(timeout=settings.vorqualifizierung_timeout) as client:
            response = client.post(f"{settings.ollama_base_url}/api/chat", json=payload)
            response.raise_for_status()
        content = response.json()["message"]["content"]
        parsed = json.loads(content)
        return _normalisiere(parsed)
    except json.JSONDecodeError as exc:
        _log.warning("Vorqualifizierung JSON-Fehler (Ollama): %s", exc)
        return None
    except httpx.HTTPError as exc:
        _log.warning("Vorqualifizierung HTTP-Fehler (Ollama): %s", exc)
        return None


def _via_claude(anliegen: str, projektidee: str) -> tuple[dict | None, int | None, int | None]:
    api_key = settings.claude_api_key
    if not api_key or "placeholder" in api_key.lower():
        _log.warning("CLAUDE_API_KEY nicht gesetzt — Vorqualifizierung Fallback übersprungen")
        return None, None, None

    prompt = _baue_prompt(anliegen[:2000], projektidee[:1500])
    try:
        antwort = frage(
            _VorqualifizierungAntwort, api_key=api_key, system=_SYSTEM_PROMPT, prompt=prompt, max_tokens=512
        )
    except Exception as exc:
        _log.warning("Vorqualifizierung Fehler (Claude): %s", exc)
        return None, None, None

    # Token auch bei unbrauchbarer Antwort zurückgeben: der Aufruf hat gekostet (C-20)
    if antwort.daten is None:
        return None, antwort.input_tokens, antwort.output_tokens
    return _normalisiere(antwort.daten.model_dump()), antwort.input_tokens, antwort.output_tokens


def _als_text(wert: object) -> str | None:
    """Erzwingt einen Textwert — das LLM liefert trotz Prompt gelegentlich ein
    Objekt (``{"beschreibung": "..."}``) oder eine Liste statt eines Strings.
    Ungefiltert landet das in ``ki_einschaetzung`` und bricht die Anzeige.
    """
    if wert is None:
        return None
    if isinstance(wert, str):
        return wert.strip() or None
    if isinstance(wert, dict):
        for kandidat in wert.values():
            if isinstance(kandidat, str) and kandidat.strip():
                return kandidat.strip()
        return None
    if isinstance(wert, list):
        teile = [t.strip() for t in wert if isinstance(t, str) and t.strip()]
        return ", ".join(teile) or None
    return str(wert)


def _normalisiere(parsed: dict) -> dict:
    return {
        # Auf kontrollierte Taxonomie normieren (Fix B) — wie Extraktion/Suchprofil;
        # fängt Freitext-Drift ab, damit die Tags im Korpus matchen.
        "themenfelder": normalisiere_themenfelder(parsed.get("themenfelder") or []),
        "zielgruppe": _als_text(parsed.get("zielgruppe")),
        "foerderart": normalisiere_foerderarten(parsed.get("foerderart") or []),
        "weiterleitungshinweis": _als_text(parsed.get("weiterleitungshinweis")),
    }