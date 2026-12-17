"""KI-Suchprofil-Ableitung (AP-14, US-3.2).

Ein lokales Ollama-Modell (`suchprofil_model`, Standard qwen2.5:7b) liest Anfrage + Org-Profil
und erzeugt einen vorausgefüllten Suchprofil-Entwurf.
Claude Sonnet als Fallback wenn die regelbasierte Gesamt-Konfidenz < 0.60.
Halluzinations-Schutz: Werte außerhalb valider Sets werden auf null gesetzt.
"""
import json
import logging

import httpx
from pydantic import BaseModel

from api.config import settings as api_settings
from utils.claude_aufruf import frage
from utils.claude_kosten import CLAUDE_MODELL as _CLAUDE_MODELL
from utils.prompt_schutz import FREMDTEXT_HINWEIS, fremdtext, injection_verdacht
from utils.taxonomie import (
    FOERDERARTEN_PROMPT,
    FOERDERARTEN_SET,
    REGIONEN_PROMPT,
    REGIONEN_SET,
    THEMENFELDER_PROMPT,
    THEMENFELDER_SET,
)

_log = logging.getLogger(__name__)

_THEMENFELDER = THEMENFELDER_SET  # geteilte Taxonomie statt lokaler Duplikate (Fix B)
_FOERDERARTEN = FOERDERARTEN_SET  # geteilte Taxonomie statt lokaler Duplikate (Auffälligkeit 2)
_BUNDESLAENDER = REGIONEN_SET  # geteilte Taxonomie statt lokaler Duplikate (inkl. "bundesweit")
_PROJEKTPHASEN = {"Pilot", "Skalierung", "Strukturförderung", "Projektförderung"}

_KONFIDENZ_SCHWELLWERT = 0.60

_SYSTEM_PROMPT = (
    "Du bist ein erfahrener Förderberater in Deutschland. "
    "Analysiere die Anfrage und leite ein passendes Suchprofil ab. "
    "Verwende NUR die vorgegebenen Werte für kategorisierte Felder. "
    "Antworte AUSSCHLIESSLICH mit validem JSON. Kein Markdown, keine Erklärungen. "
    "Fehlende oder unsichere Informationen: null oder leere Liste — niemals raten. "
    + FREMDTEXT_HINWEIS
)

# B-28: Der feste Teil steht vorn, die Anfragedaten hinten — so kann Ollama den festen Teil aus dem
# Prompt-Cache der letzten Ableitung übernehmen, solange das Modell geladen ist. Keine Konfidenz je
# Feld: das Modell lieferte nur 1.0 (Wert da) oder 0.0 (kein Wert), kostete aber ~80 Ausgabe-Token.
_USER_PROMPT_TEMPLATE = """\
Leite aus der Beratungsanfrage unten ein Suchprofil für Förderprogramme ab.

Regeln:
- Das Suchprofil beschreibt das VORHABEN aus der Anfrage, nicht die Organisation insgesamt.
- Tatsachen nur aus ANFRAGE. ORGANISATION dient nur dem Verständnis: keine Aussagen über Besitz,
  Ausstattung, Erfahrung, Tätigkeitsfelder oder Zahlen übernehmen, die nicht in der Anfrage stehen.

Felder des Suchprofils:
- themenfelder: Liste aus genau diesen Werten: {themenfelder_liste} (max. 5 Werte, leere Liste wenn unklar). Stehen unter ANFRAGE Themenfelder der Vorqualifizierung, sind sie die Vorgabe: übernehmen, nur ergänzen oder streichen, wenn Anliegen oder Projektidee es eindeutig verlangen. Die Themenfelder der Organisation sind nur ein Hinweis.
- foerderarten: Liste aus genau diesen Werten: {foerderarten_liste} (leere Liste wenn unklar)
- region: Genau eines von: {regionen_liste} (oder null)
- betrag_min: Minimaler Förderbetrag in Euro als Zahl (oder null)
- betrag_max: Maximaler Förderbetrag in Euro als Zahl (oder null; das geschätzte Projektbudget ist ein Anhaltspunkt)
- projektphase: Genau eines von: Pilot, Skalierung, Strukturförderung, Projektförderung — nur wenn die Anfrage die Phase ausdrücklich erkennen lässt, sonst null; nicht aus Budget oder Laufzeit schließen
- freitext_beschreibung: Beschreibung (max. 1200 Zeichen) was das Vorhaben bewirken soll, inkl. konkreter Maßnahmen und Zielgruppe — optimiert für semantische Suche, aber ausschließlich mit Tatsachen aus der Anfrage

Antworte mit diesem JSON:
{{
  "themenfelder": [],
  "foerderarten": [],
  "region": null,
  "betrag_min": null,
  "betrag_max": null,
  "projektphase": null,
  "freitext_beschreibung": null
}}

{daten}
"""

# C-29: Anfrage und Organisationsprofil stammen oft aus Unterlagen der Anfragenden bzw. ihrer
# Webseite — darum als Ganzes in den Fremdtext-Block.
_DATEN_TEMPLATE = """\
ANFRAGE:
- Anliegen: {anliegen}
{projektidee_zeile}\
{vorqualifizierung_zeile}\
{betrag_zeile}\
{foerderart_zeile}
ORGANISATION:
- Name: {org_name}
- Rechtsform: {rechtsform}
- Region: {org_region}
- Themenfelder: {org_themenfelder}
- Zielgruppen: {org_zielgruppen}
{kurzbeschr_zeile}\
"""


class _SuchprofilAntwort(BaseModel):
    """Antwortform für den Claude-Fallback; der Prompt bleibt mit qwen geteilt (kein Schema dort)."""

    themenfelder: list[str]
    foerderarten: list[str]
    region: str | None
    betrag_min: float | None
    betrag_max: float | None
    projektphase: str | None
    freitext_beschreibung: str | None


def _projektidee_block(anfrage: dict) -> str:
    """Baut den Projektidee-Prompt-Block. Bevorzugt die strukturierte Idee (F-03),
    fällt auf den alten Freitext-Blob zurück (Altanfragen ohne Struktur)."""
    struktur = anfrage.get("projektidee")
    if isinstance(struktur, dict) and any(struktur.get(k) for k in
                                          ("kurzbeschreibung", "massnahmen", "wirkung", "zielgruppe")):
        teile: list[str] = []
        if struktur.get("projekttitel"):
            teile.append(f"  Titel: {struktur['projekttitel']}")
        if struktur.get("kurzbeschreibung"):
            teile.append(f"  Kurzbeschreibung: {struktur['kurzbeschreibung']}")
        if struktur.get("zielgruppe"):
            teile.append(f"  Zielgruppe: {struktur['zielgruppe']}")
        if struktur.get("massnahmen"):
            teile.append(f"  Maßnahmen: {', '.join(struktur['massnahmen'])}")
        if struktur.get("wirkung"):
            teile.append(f"  Erwartete Wirkung: {struktur['wirkung']}")
        if struktur.get("laufzeit_monate"):
            teile.append(f"  Geplante Laufzeit: {struktur['laufzeit_monate']:g} Monate")
        if struktur.get("budget_schaetzung"):
            teile.append(f"  Geschätztes Budget: {struktur['budget_schaetzung']:.0f} EUR")
        return "- Projektidee:\n" + "\n".join(teile) + "\n"
    if anfrage.get("projektidee_freitext"):
        return f"- Projektidee: {anfrage['projektidee_freitext']}\n"
    return ""


def _baue_prompt(anfrage: dict, org: dict | None) -> str:
    projektidee_zeile = _projektidee_block(anfrage)
    betrag = anfrage.get("gewuenschter_betrag")
    betrag_zeile = f"- Gewünschter Betrag: {betrag} EUR\n" if betrag else ""
    fa = anfrage.get("foerderart_wunsch")
    foerderart_zeile = f"- Gewünschte Förderart: {', '.join(fa)}\n" if fa else ""
    vq = anfrage.get("vorqualifizierung_themenfelder")
    vorqualifizierung_zeile = f"- Themenfelder der Vorqualifizierung: {' | '.join(vq)}\n" if vq else ""

    org = org or {}
    kurzbeschr_zeile = f"- Kurzbeschreibung: {org['kurzbeschreibung']}\n" if org.get("kurzbeschreibung") else ""

    daten = _DATEN_TEMPLATE.format(
        anliegen=anfrage.get("anliegen_freitext", ""),
        projektidee_zeile=projektidee_zeile,
        vorqualifizierung_zeile=vorqualifizierung_zeile,
        betrag_zeile=betrag_zeile,
        foerderart_zeile=foerderart_zeile,
        org_name=org.get("name", "unbekannt"),
        rechtsform=org.get("rechtsform", "unbekannt"),
        org_region=org.get("region", "unbekannt"),
        org_themenfelder=", ".join(org.get("themenfelder") or []) or "keine Angabe",
        org_zielgruppen=", ".join(org.get("zielgruppen") or []) or "keine Angabe",
        kurzbeschr_zeile=kurzbeschr_zeile,
    )
    fund = injection_verdacht(daten)
    if fund:
        # Nur protokollieren: der Text bleibt im Fremdtext-Block, die Beraterin prüft das Ergebnis
        _log.warning("Suchprofil-Ableitung: verdächtige Formulierung in Anfrage/Organisation: %r", fund)
    return _USER_PROMPT_TEMPLATE.format(
        themenfelder_liste=THEMENFELDER_PROMPT,
        foerderarten_liste=FOERDERARTEN_PROMPT,
        regionen_liste=REGIONEN_PROMPT,
        daten=fremdtext(daten),
    )


def _normalisiere(parsed: dict) -> dict:
    """Validiert Modell-Output — ungültige Werte werden auf null/leer gesetzt.

    `konfidenz` bleibt im Rückgabeformat, ist aber immer None (B-28: keine Selbsteinschätzung
    des Modells mehr) — das Frontend zeigt dann „KI-Vorschlag" statt einer Prozentzahl.
    """

    def sicher_liste(key: str, valide: set) -> dict:
        raw = parsed.get(key)
        werte = [x for x in raw if isinstance(x, str) and x in valide] if isinstance(raw, list) else []
        return {"wert": werte, "konfidenz": None}

    def sicher_str(key: str, valide: set | None = None) -> dict:
        wert = parsed.get(key)
        if not isinstance(wert, str) or not wert.strip():
            return {"wert": None, "konfidenz": None}
        if valide and wert not in valide:
            return {"wert": None, "konfidenz": None}
        return {"wert": wert.strip(), "konfidenz": None}

    def sicher_betrag(key: str) -> dict:
        wert = parsed.get(key)
        try:
            val = float(wert) if wert is not None else None
            if val is not None and val <= 0:
                val = None
        except (ValueError, TypeError):
            val = None
        return {"wert": val, "konfidenz": None}

    freitext = sicher_str("freitext_beschreibung")
    if freitext["wert"] and len(freitext["wert"]) > 1500:
        freitext["wert"] = freitext["wert"][:1500]

    return {
        "themenfelder": sicher_liste("themenfelder", _THEMENFELDER),
        "foerderarten": sicher_liste("foerderarten", _FOERDERARTEN),
        "region": sicher_str("region", _BUNDESLAENDER),
        "betrag_min": sicher_betrag("betrag_min"),
        "betrag_max": sicher_betrag("betrag_max"),
        "projektphase": sicher_str("projektphase", _PROJEKTPHASEN),
        "freitext_beschreibung": freitext,
    }


def _berechne_gesamt_konfidenz(ergebnis: dict) -> float:
    score = 0.0
    if ergebnis["themenfelder"]["wert"]:
        score += 0.30
    if ergebnis["foerderarten"]["wert"]:
        score += 0.20
    if ergebnis["region"]["wert"]:
        score += 0.20
    if ergebnis["freitext_beschreibung"]["wert"]:
        score += 0.15
    if ergebnis["betrag_min"]["wert"] or ergebnis["betrag_max"]["wert"]:
        score += 0.15
    return round(score, 2)


def _via_ollama(prompt: str) -> dict | None:
    try:
        with httpx.Client(timeout=api_settings.suchprofil_timeout) as client:
            resp = client.post(
                f"{api_settings.ollama_base_url}/api/generate",
                json={
                    "model": api_settings.suchprofil_model,
                    "prompt": f"{_SYSTEM_PROMPT}\n\n{prompt}",
                    "stream": False,
                    "format": "json",
                    # Das 7b-Modell nach 5 Min. Leerlauf entladen — nur llama3.2:3b bleibt dauerhaft im RAM
                    "keep_alive": "5m",
                },
            )
            resp.raise_for_status()
        raw = resp.json().get("response", "")
        parsed = json.loads(raw)
        return _normalisiere(parsed)
    except Exception as exc:
        _log.warning("Suchprofil-Ableitung via %s fehlgeschlagen: %s", api_settings.suchprofil_model, exc)
        return None


def _via_claude(prompt: str) -> tuple[dict | None, int | None, int | None]:
    api_key = api_settings.claude_api_key
    if not api_key or "placeholder" in api_key.lower():
        _log.warning("CLAUDE_API_KEY nicht gesetzt — kein Claude-Fallback für Suchprofil-Ableitung")
        return None, None, None

    try:
        antwort = frage(_SuchprofilAntwort, api_key=api_key, system=_SYSTEM_PROMPT, prompt=prompt, max_tokens=1024)
    except Exception as exc:
        _log.warning("Claude Suchprofil-Fehler: %s", exc)
        return None, None, None

    # Token trotzdem zurückgeben: der Aufruf hat gekostet und gehört ins ki_kosten_log
    if antwort.daten is None:
        return None, antwort.input_tokens, antwort.output_tokens
    return _normalisiere(antwort.daten.model_dump()), antwort.input_tokens, antwort.output_tokens


def leite_suchprofil_ab(
    anfrage: dict,
    org: dict | None,
) -> tuple[dict | None, float, int | None, int | None, str | None]:
    """Leitet Suchprofil-Felder mit Konfidenz aus Anfrage + Org-Profil ab.

    Rückgabe: (ergebnis, gesamt_konfidenz, claude_input_tokens, claude_output_tokens, ki_quelle)
    claude_tokens sind None, wenn Claude nicht aufgerufen wurde — auch bei fehlgeschlagenem
    Claude-Aufruf gesetzt, damit der Aufrufer die Kosten loggen kann.
    """
    prompt = _baue_prompt(anfrage, org)
    modell = api_settings.suchprofil_model

    ergebnis = _via_ollama(prompt)
    if ergebnis is not None:
        score = _berechne_gesamt_konfidenz(ergebnis)
        if score >= _KONFIDENZ_SCHWELLWERT:
            _log.info("Suchprofil-Ableitung via %s (Score %.2f)", modell, score)
            return ergebnis, score, None, None, modell
        _log.info("%s Score %.2f < %.2f — Claude-Fallback", modell, score, _KONFIDENZ_SCHWELLWERT)

    claude_ergebnis, in_tok, out_tok = _via_claude(prompt)
    if claude_ergebnis is not None:
        score = _berechne_gesamt_konfidenz(claude_ergebnis)
        _log.info("Suchprofil-Ableitung via Claude (Score %.2f)", score)
        return claude_ergebnis, score, in_tok, out_tok, _CLAUDE_MODELL

    # Claude auch fehlgeschlagen — qwen-Ergebnis (ggf. partial) zurückgeben
    if ergebnis is not None:
        score = _berechne_gesamt_konfidenz(ergebnis)
        _log.warning("Suchprofil-Ableitung: Claude-Fallback fehlgeschlagen, %s-Ergebnis wird verwendet", modell)
        return ergebnis, score, in_tok, out_tok, modell

    return None, 0.0, in_tok, out_tok, None