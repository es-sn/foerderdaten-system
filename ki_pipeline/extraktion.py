"""Stufe 2 der KI-Pipeline: Strukturierte Extraktion via qwen2.5:7b.

Bei konfidenz_score < Schwellwert automatischer Fallback auf Claude Sonnet API.
"""
import json
import logging
import uuid
from dataclasses import dataclass, field
from datetime import date

from typing import Literal

import anthropic
import httpx
from pydantic import BaseModel

from ki_pipeline.config import KIPipelineSettings
from utils.belegpruefung import betrag_belegt, datum_belegt, eigenanteil_belegt, region_belegt, zitat_belegt
from utils.claude_aufruf import KleinEnum, frage
from utils.claude_kosten import speichere_kosten_sync
from utils.prompt_schutz import FREMDTEXT_HINWEIS, fremdtext
from utils.taxonomie import (
    FOERDERARTEN_PROMPT,
    THEMENFELDER_PROMPT,
    normalisiere_foerderarten,
    normalisiere_region,
    normalisiere_themenfelder,
    normalisiere_zielgruppen,
)


class ClaudeFallbackNichtVerfuegbar(Exception):
    """Der Claude-Fallback konnte nicht durchgeführt werden (API-Limit, Netzwerk, Auth-Fehler).

    Signalisiert dem Aufrufer: KEIN Ergebnis persistieren, im nächsten Lauf erneut versuchen.
    Abzugrenzen von „Claude lief, war aber nicht besser als qwen" (dann qwen-Ergebnis behalten)
    und von „Konfig-Zustand ohne API-Key" (dann ebenfalls qwen-Ergebnis behalten). Verhindert,
    dass ein niedrig-konfidentes qwen-Ergebnis bei aufgebrauchtem Limit als „fertig" verklebt.
    """


_SYSTEM_PROMPT = (
    "Du bist ein Datenextraktor für deutsche Förderprogramme. "
    "Antworte AUSSCHLIESSLICH mit validem JSON. Keine Erklärungen, kein Markdown. "
    "Fehlende oder unklare Informationen immer null oder [] — niemals raten oder erfinden. "
    "Datumsformat: YYYY-MM-DD. "
    + FREMDTEXT_HINWEIS
)

_USER_PROMPT_TEMPLATE = """\
Extrahiere strukturierte Informationen aus diesem Förderprogramm:

Titel: {titel}
Fördergeber: {foerdergeber}
Beschreibung:
{beschreibung}

Regeln:
- foerderarten: Wähle nur zutreffende aus GENAU dieser Liste (keine eigenen Begriffe): {foerderarten_liste}
- themenfelder: Wähle nur zutreffende aus GENAU dieser Liste (keine eigenen Begriffe): {themenfelder_liste}
- zielgruppen: z.B.: Vereine, Jugendliche, Senioren, Menschen mit Behinderung, Kommunen, Schulen
- region: Nur Regionen, die im Text ausdrücklich genannt sind, z.B. ["Sachsen", "Thüringen"];
          ["bundesweit"] nur, wenn der Text das Programm ausdrücklich für ganz Deutschland öffnet.
          Nennt der Text keine Region, dann [] — nicht aus Fördergeber, Webadresse oder Sitz schließen
- betrag_min / betrag_max: Zahl in Euro ohne Währungszeichen, sonst null — nur der Betrag je Antrag
                           oder Projekt, NIE das Gesamt- oder Jahresvolumen des Programms
                           ("stellt jährlich 50 Mio. Euro zur Verfügung", "Volumen von insgesamt …")
- eigenanteil_erforderlich: true NUR bei explizitem Beleg für Eigenanteil/Kofinanzierung/Eigenmittel
                            (z.B. "20 % Eigenanteil", "max. 80 % Förderquote"), false NUR bei
                            ausdrücklicher Vollfinanzierung ("100 % Förderung", "kein Eigenanteil"),
                            sonst null — niemals raten
- eigenanteil_text: wörtliches Textzitat, das den Eigenanteil belegt (oder null)
- eigenanteil_quote_prozent: geforderter Eigenanteil in Prozent als Zahl, NUR wenn explizit genannt
                             (bei "80 % Förderquote" ist der Eigenanteil 20), sonst null
- frist: YYYY-MM-DD nur wenn explizit im Text genannt, sonst null — niemals ein Datum schätzen oder erfinden
- antragsstatus: "offen" = Programm aktiv, Frist liegt in der Zukunft,
                           ODER Text enthält Formulierungen wie "jederzeit", "rollierend", "laufend",
                           "kontinuierlich", "fortlaufend", "keine Frist", "ganzjährig" (frist bleibt null)
                 "geschlossen" = Frist abgelaufen oder Programm ausdrücklich beendet
                 "unbekannt" = keine Aussage zur Bewerbbarkeit möglich
- ki_anmerkung: null — oder Hinweis bei widersprüchlichen Angaben, unklarer Frist oder schlechter Textqualität

Antworte mit diesem JSON (fehlende Werte = null oder []):
{{
  "foerderarten": [],
  "themenfelder": [],
  "zielgruppen": [],
  "region": [],
  "betrag_min": null,
  "betrag_max": null,
  "eigenanteil_erforderlich": null,
  "eigenanteil_text": null,
  "eigenanteil_quote_prozent": null,
  "frist": null,
  "antragsstatus": "unbekannt",
  "ki_anmerkung": null
}}\
"""


class _ExtraktionAntwort(BaseModel):
    """Antwortform des Claude-Fallbacks. qwen teilt den Prompt und bekommt die Form dort als Beispiel."""

    foerderarten: list[str]
    themenfelder: list[str]
    zielgruppen: list[str]
    region: list[str]
    betrag_min: float | None
    betrag_max: float | None
    eigenanteil_erforderlich: bool | None
    eigenanteil_text: str | None
    eigenanteil_quote_prozent: float | None
    frist: str | None
    antragsstatus: KleinEnum[Literal["offen", "geschlossen", "unbekannt"]]
    ki_anmerkung: str | None


@dataclass
class ExtraktionErgebnis:
    foerderarten: list[str] = field(default_factory=list)
    themenfelder: list[str] = field(default_factory=list)
    zielgruppen: list[str] = field(default_factory=list)
    region: list[str] = field(default_factory=list)
    betrag_min: float | None = None
    betrag_max: float | None = None
    # A-05: null = unbekannt (Normalfall); fließt NICHT in _berechne_konfidenz (Abwesenheit ist legitim)
    eigenanteil_erforderlich: bool | None = None
    eigenanteil_text: str | None = None
    eigenanteil_quote_prozent: float | None = None
    frist: date | None = None
    antragsstatus: str = "unbekannt"
    konfidenz_score: float = 0.0
    ki_anmerkung: str | None = None
    via_fallback: bool = False


def _to_float(value: object) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except (ValueError, TypeError):
        return None


def _to_tristate_bool(value: object) -> bool | None:
    """3-Zustands-Flag: True / False / None. LLMs liefern das Flag mal als echten Bool,
    mal als String ("true"/"ja"/"nein") — beides tolerieren, alles Unklare → None (unbekannt)."""
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        v = value.strip().lower()
        if v in ("true", "ja", "yes", "1"):
            return True
        if v in ("false", "nein", "no", "0"):
            return False
    return None


def _berechne_konfidenz(ergebnis: "ExtraktionErgebnis") -> float:
    score = 0.0
    if ergebnis.foerderarten:
        score += 0.20
    if ergebnis.themenfelder:
        score += 0.15
    if ergebnis.zielgruppen:
        score += 0.15
    if ergebnis.region:
        score += 0.15
    if ergebnis.antragsstatus != "unbekannt":
        score += 0.20
    if ergebnis.frist is not None or ergebnis.betrag_min is not None or ergebnis.betrag_max is not None:
        score += 0.15
    return round(score, 2)


def konfidenz_aus_datensatz(prog) -> float:
    """Rechnet den Konfidenz-Score aus einem gespeicherten Förderprogramm nach (C-18).

    `konfidenz_score` beschreibt sonst nur den Extraktionslauf von damals: Er wird bei der
    Extraktion gesetzt und nie nachgezogen, obwohl Crawler, Regeln und Korrekturen die Felder
    später ändern. Erwartet ein Objekt mit den Feldnamen des ORM-Modells.
    """
    return _berechne_konfidenz(ExtraktionErgebnis(
        foerderarten=prog.foerderarten or [],
        themenfelder=prog.themenfelder or [],
        zielgruppen=prog.zielgruppen or [],
        region=prog.region or [],
        betrag_min=prog.betrag_min,
        betrag_max=prog.betrag_max,
        frist=prog.frist,
        antragsstatus=prog.antragsstatus or "unbekannt",
    ))


def _pruefe_belege(ergebnis: ExtraktionErgebnis, quelltext: str) -> None:
    """Zahlen, Fristen und Zitate ohne Fundstelle im gesehenen Text verwerfen (Befund 3).

    Läuft vor der Konfidenz: Ein erfundener Betrag soll den Score nicht heben und damit den
    Claude-Fallback verhindern (Befund 2). Was verworfen wurde, steht in `ki_anmerkung`.
    """
    verworfen: list[str] = []
    for feld in ("betrag_min", "betrag_max"):
        wert = getattr(ergebnis, feld)
        if wert is not None and not betrag_belegt(wert, quelltext):
            setattr(ergebnis, feld, None)
            verworfen.append(f"{feld} {wert:g}")
    if ergebnis.frist is not None and not datum_belegt(ergebnis.frist, quelltext):
        verworfen.append(f"frist {ergebnis.frist.isoformat()}")
        ergebnis.frist = None
    if ergebnis.eigenanteil_quote_prozent is not None and not eigenanteil_belegt(
        ergebnis.eigenanteil_quote_prozent, quelltext
    ):
        verworfen.append(f"eigenanteil_quote_prozent {ergebnis.eigenanteil_quote_prozent:g}")
        ergebnis.eigenanteil_quote_prozent = None
    # Das Flag stützt sich auf das Zitat: Ist das Zitat nicht im Text, fehlt dem Flag der Beleg
    if ergebnis.eigenanteil_text and not zitat_belegt(ergebnis.eigenanteil_text, quelltext):
        verworfen.append("eigenanteil_text (kein wörtliches Zitat)")
        ergebnis.eigenanteil_text = None
        ergebnis.eigenanteil_erforderlich = None
    ohne_beleg = [r for r in ergebnis.region if not region_belegt(r, quelltext)]
    if ohne_beleg:
        ergebnis.region = [r for r in ergebnis.region if r not in ohne_beleg]
        verworfen.append("region " + "/".join(ohne_beleg))
    if verworfen:
        logging.info("Belegprüfung: ohne Fundstelle verworfen: %s", ", ".join(verworfen))
        hinweis = "Ohne Beleg im Text verworfen: " + ", ".join(verworfen)
        ergebnis.ki_anmerkung = f"{ergebnis.ki_anmerkung} | {hinweis}" if ergebnis.ki_anmerkung else hinweis


def _parse_ergebnis(parsed: dict, quelltext: str | None = None) -> ExtraktionErgebnis:
    frist: date | None = None
    frist_raw = parsed.get("frist")
    if frist_raw:
        try:
            frist = date.fromisoformat(str(frist_raw))
        except (ValueError, TypeError):
            pass

    ergebnis = ExtraktionErgebnis(
        # Auf kontrollierte Taxonomie normieren (Auffälligkeit 2) — geteiltes
        # FOERDERARTEN-Set mit der Such-Seite; "Preis" → "Preisgelder" wird gefaltet.
        foerderarten=normalisiere_foerderarten(parsed.get("foerderarten") or []),
        # Auf kontrollierte Taxonomie normieren (Fix B) — Synonyme werden gefaltet,
        # unzuordenbare Werte verworfen; verhindert Freitext-Drift auf der Korpus-Seite.
        themenfelder=normalisiere_themenfelder(parsed.get("themenfelder") or []),
        zielgruppen=normalisiere_zielgruppen(parsed.get("zielgruppen") or []),
        # Modelle schreiben „Bundesweit" oft groß — ohne Normierung landet es so im Bestand (D-11).
        region=normalisiere_region(str(x) for x in parsed.get("region") or []),
        betrag_min=_to_float(parsed.get("betrag_min")),
        betrag_max=_to_float(parsed.get("betrag_max")),
        eigenanteil_erforderlich=_to_tristate_bool(parsed.get("eigenanteil_erforderlich")),
        eigenanteil_text=(str(parsed["eigenanteil_text"]).strip() or None) if parsed.get("eigenanteil_text") else None,
        eigenanteil_quote_prozent=_to_float(parsed.get("eigenanteil_quote_prozent")),
        frist=frist,
        antragsstatus=str(parsed.get("antragsstatus") or "unbekannt"),
        ki_anmerkung=parsed.get("ki_anmerkung") or None,
    )
    if quelltext is not None:
        _pruefe_belege(ergebnis, quelltext)
    ergebnis.konfidenz_score = _berechne_konfidenz(ergebnis)
    return ergebnis


def _claude_text(beschreibung: str, seitentext: str | None, max_zeichen: int) -> str:
    """Text für den Claude-Fallback: Beschreibung, dahinter die Originalseite (Befund 8).

    Die Beschreibung steht vorn, weil sie das Angebot meist in einem Satz nennt; die Seite liefert
    Bedingungen, Beträge und Fristen, die im Teaser fehlen. Gerade die dünnen Teaser, an denen qwen
    scheitert, haben oft eine Originalseite.
    """
    teile = [beschreibung.strip()]
    if seitentext and seitentext.strip():
        teile.append("Text der Originalseite:\n" + seitentext.strip())
    return "\n\n".join(t for t in teile if t)[:max_zeichen]


def _ollama_payload(prompt: str, settings: KIPipelineSettings) -> dict:
    return {
        "model": settings.extraktion_model,
        "messages": [
            {"role": "system", "content": _SYSTEM_PROMPT},
            {"role": "user", "content": prompt},
        ],
        "stream": False,
        "format": "json",
        # Ollama liefert per Default temperature=0.8 und würfelt damit den nächsten Token aus.
        # Bei einer Extraktion gibt es aber genau eine richtige Antwort: Gemessen (C-06, Stufe 2b)
        # ergab derselbe Text einmal konfidenz 0.65 und einmal 0.30. Greedy decoding — dieselbe
        # Entscheidung wie beim Vorfilter (B-10).
        # num_ctx: Ohne Angabe nutzt Ollama 2.048 Token und schneidet längere Prompts still ab —
        # 4.000 Zeichen Text plus Prompt passen da nicht hinein (Review Befund 4).
        "options": {"temperature": 0, "num_ctx": settings.extraktion_num_ctx},
    }


def _extrahiere_via_ollama(
    titel: str,
    foerdergeber: str,
    beschreibung: str,
    settings: KIPipelineSettings,
) -> ExtraktionErgebnis | None:
    gesehen = beschreibung[:settings.extraktion_max_zeichen_qwen]
    prompt = _USER_PROMPT_TEMPLATE.format(
        titel=fremdtext(titel),
        foerdergeber=fremdtext(foerdergeber),
        beschreibung=fremdtext(gesehen),
        themenfelder_liste=THEMENFELDER_PROMPT,
        foerderarten_liste=FOERDERARTEN_PROMPT,
    )
    payload = _ollama_payload(prompt, settings)
    try:
        with httpx.Client(timeout=settings.extraktion_timeout) as client:
            response = client.post(f"{settings.ollama_base_url}/api/chat", json=payload)
            response.raise_for_status()
        content = response.json()["message"]["content"]
        return _parse_ergebnis(json.loads(content), f"{titel}\n{foerdergeber}\n{gesehen}")
    except json.JSONDecodeError as exc:
        logging.warning("Extraktion JSON-Fehler (Ollama) für '%s': %s", titel, exc)
        return None
    except httpx.HTTPError as exc:
        logging.warning("Extraktion HTTP-Fehler (Ollama) für '%s': %s", titel, exc)
        return None


def _extrahiere_via_claude(
    titel: str,
    foerdergeber: str,
    beschreibung: str,
    settings: KIPipelineSettings,
    foerderprogramm_id: uuid.UUID | None,
    seitentext: str | None = None,
) -> ExtraktionErgebnis | None:
    api_key = settings.claude_api_key
    if not api_key or "placeholder" in api_key.lower():
        logging.warning("CLAUDE_API_KEY nicht gesetzt — Fallback übersprungen für '%s'", titel)
        return None

    gesehen = _claude_text(beschreibung, seitentext, settings.extraktion_max_zeichen_claude)
    prompt = _USER_PROMPT_TEMPLATE.format(
        titel=fremdtext(titel),
        foerdergeber=fremdtext(foerdergeber),
        beschreibung=fremdtext(gesehen),
        themenfelder_liste=THEMENFELDER_PROMPT,
        foerderarten_liste=FOERDERARTEN_PROMPT,
    )
    try:
        antwort = frage(_ExtraktionAntwort, api_key=api_key, system=_SYSTEM_PROMPT, prompt=prompt, max_tokens=1024)
    except anthropic.APIError as exc:
        # Harter API-Fehler (Usage-Limit, Rate-Limit, Auth, Netzwerk, Server) — Fallback nicht
        # durchführbar. Als Retry-Signal hochreichen, statt ein qwen-Ergebnis zu „verkleben".
        logging.warning("Claude-Fallback API-Fehler für '%s': %s", titel, exc)
        raise ClaudeFallbackNichtVerfuegbar(str(exc)) from exc

    # Sofort loggen (C-21): Der Aufruf ist abgerechnet, auch wenn die Antwort unbrauchbar ist oder
    # das qwen-Ergebnis am Ende gewinnt — in beiden Fällen kommt kein Claude-Ergebnis beim Aufrufer an.
    speichere_kosten_sync(
        aufruf_typ="fallback_extraktion",
        input_tokens=antwort.input_tokens,
        output_tokens=antwort.output_tokens,
        foerderprogramm_id=foerderprogramm_id,
    )

    if antwort.daten is None:
        # Claude hat geantwortet, aber die Antwort ist unbrauchbar — weiches Scheitern,
        # qwen-Ergebnis behalten (kein Retry, sonst Endlosschleife bei „kaputten" Programmen).
        logging.warning("Claude-Antwort unbrauchbar für '%s' (stop_reason=%s)", titel, antwort.stop_reason)
        return None
    ergebnis = _parse_ergebnis(antwort.daten.model_dump(), f"{titel}\n{foerdergeber}\n{gesehen}")

    ergebnis.via_fallback = True
    return ergebnis


def extrahiere_programm(
    titel: str,
    foerdergeber: str,
    beschreibung: str | None,
    settings: KIPipelineSettings,
    foerderprogramm_id: uuid.UUID | None = None,
    seitentext: str | None = None,
) -> ExtraktionErgebnis | None:
    """Extrahiert strukturierte Daten — Ollama zuerst, Claude als Fallback.

    `seitentext` (Originalseite aus Stufe 2c) geht nur an Claude: qwen läuft auf der CPU, und
    längere Prompts sprengen dort das Zeitlimit.

    Jeder Claude-Aufruf landet sofort in `ki_kosten_log` (mit `foerderprogramm_id`, falls übergeben).

    Tri-State:
      - ExtraktionErgebnis → Erfolg (in DB schreiben)
      - None               → echter Fehlschlag, beide Engines lieferten nichts Brauchbares
      - raises ClaudeFallbackNichtVerfuegbar → Fallback war nötig, konnte aber nicht laufen
        (z. B. API-Limit). Aufrufer soll NICHTS persistieren und das Programm im nächsten Lauf
        erneut versuchen (konfidenz_score bleibt NULL → kein „verklebtes" qwen-Ergebnis).
    """
    text = (beschreibung or "").strip()

    ergebnis = _extrahiere_via_ollama(titel, foerdergeber, text, settings)

    if ergebnis is None:
        logging.info("Claude-Fallback wegen Ollama-Fehler für '%s'", titel)
        return _extrahiere_via_claude(titel, foerdergeber, text, settings, foerderprogramm_id, seitentext)

    # Leere Themenfelder lösen den Fallback unabhängig von der Konfidenz aus: Sie wiegen
    # 40 % des Sortierschlüssels in Matching-Stufe 3, und `qwen2.5:7b` lässt sie auch bei
    # eindeutigen Texten weg. Gemessen am DSEE-Mikroförderprogramm („Ehrenamt gewinnen.
    # Engagement binden. Zivilgesellschaft stärken.") liefert es reproduzierbar `[]` — und
    # landet mit 0.70 exakt einen Hundertstel über der Schwelle, also ohne Fallback (C-11).
    themenfelder_fehlen = not ergebnis.themenfelder
    if ergebnis.konfidenz_score < settings.konfidenz_schwellwert or themenfelder_fehlen:
        grund = (
            "Themenfelder leer"
            if ergebnis.konfidenz_score >= settings.konfidenz_schwellwert
            else f"Konfidenz {ergebnis.konfidenz_score:.2f} < {settings.konfidenz_schwellwert:.2f}"
        )
        logging.info("Claude-Fallback für '%s' — %s", titel, grund)
        # Ein harter Fallback-Fehler propagiert als ClaudeFallbackNichtVerfuegbar nach oben —
        # bewusst NICHT abgefangen, damit der Aufrufer „verschoben" von „Fehler" trennen kann.
        claude_ergebnis = _extrahiere_via_claude(titel, foerdergeber, text, settings, foerderprogramm_id, seitentext)
        # Nur wenn Claude besser ist, sonst Ollama-Ergebnis behalten
        if claude_ergebnis is not None and claude_ergebnis.konfidenz_score >= ergebnis.konfidenz_score:
            return claude_ergebnis

    return ergebnis