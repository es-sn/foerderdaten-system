"""Claude-Aufrufe mit festem Antwortschema (Structured Outputs) — E-14 Schritt 2.

Jede Claude-Funktion beschreibt ihre Antwort als Pydantic-Modell. Die API erzwingt dann gültiges
JSON in genau dieser Form, statt dass der Prompt darum bittet und `utils/claude_json.py` danach
repariert (Befunde 9, 25, 30 des Architektur-Reviews). Die Grundlage für den Modellwechsel ist das
auch: Neuere Modelle lehnen das bisher im Reranking genutzte erzwungene `tool_choice` ab.

Bewusst `messages.create` mit `output_config` statt `messages.parse`: `parse` wirft bei einer
abgeschnittenen Antwort, bevor der Aufrufer die Token-Zahlen sieht. Abgerechnet ist der Aufruf
aber trotzdem, und er gehört ins Kostenlog (C-20).
"""
from __future__ import annotations

import asyncio
import logging
import weakref
from dataclasses import dataclass
from functools import cache
from typing import Annotated, Generic, Literal, TypeVar

import anthropic
from pydantic import BaseModel, BeforeValidator, ValidationError

from utils.claude_kosten import CLAUDE_MODELL, MODELL_SONNET_46

_log = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)

Effort = Literal["low", "medium", "high"]

# Review Maßnahme 1: Auf Sonnet 4.6 antwortet Claude deterministisch, damit Gold-Set-Messungen
# reproduzierbar sind. Sonnet 5.5 lehnt eine andere als die Standard-Temperatur mit HTTP 400 ab;
# dort kommt die Reproduzierbarkeit aus drei Läufen je Messung (E-14 Schritt 2.4).
_TEMPERATUR = 0.0

# Sonnet 5.5 denkt adaptiv, wenn `thinking` fehlt, und das Denken zählt gegen `max_tokens`. Dazu
# zählt der neue Tokenizer denselben Text in rund 30 % mehr Tokens. Die Grenzen der Aufrufer sind
# für Sonnet 4.6 bemessen; ohne Aufschlag würden Antworten abgeschnitten. Abgerechnet wird nur,
# was tatsächlich erzeugt wird.
_TOKENIZER_FAKTOR = 1.3
_DENK_RESERVE = 2000


def _modell_parameter(schema: type[BaseModel], max_tokens: int, effort: Effort) -> dict:
    """Modellabhängige Teile der Anfrage. `effort` wirkt nur auf Sonnet 5.5."""
    if CLAUDE_MODELL == MODELL_SONNET_46:
        return {"max_tokens": max_tokens, "temperature": _TEMPERATUR, "output_config": antwortformat(schema)}
    return {
        "max_tokens": int(max_tokens * _TOKENIZER_FAKTOR) + _DENK_RESERVE,
        "output_config": {**antwortformat(schema), "effort": effort},
    }

# A-15: Claude schließt deutsche Zitate gern mit geradem Zeichen („Lesen am Abend"). Unter Structured
# Outputs beendet dieses " den JSON-String — das Feld endet still mitten im Satz, die Antwort ist
# trotzdem schemagerecht (Suchprofil-Freitext mit 52 Zeichen, 2026-10-21, bei temperature=0
# reproduzierbar). Ein Hinweis im System-Prompt allein half nicht — Claude kopiert die „…“ aus der
# Anfrage und schließt sie wieder gerade. Darum gehen deutsche Zitate als »…« hinein: Die haben kein
# gerades Gegenstück, das Claude für das Schlusszeichen halten könnte.
_ZITAT_HINWEIS = "\n\nSetze Zitate und Namen in Textwerten in »…«, nie in gerade Anführungszeichen."
_ZITATE = str.maketrans({"„": "»", "“": "«"})


def _entschaerfe_zitate(text: str) -> str:
    return text.translate(_ZITATE)


@dataclass
class ClaudeAntwort(Generic[T]):
    """Ergebnis eines Aufrufs. `daten` ist None, wenn die Antwort nicht zum Schema passte —
    die Token sind dann trotzdem gesetzt, weil der Aufruf abgerechnet ist."""

    daten: T | None
    input_tokens: int
    output_tokens: int
    stop_reason: str | None
    # Rohtext für Teilrettungen: Das Reranking holt aus einer abgeschnittenen Antwort die
    # vollständigen Einträge heraus, statt alle Bewertungen zu verlieren (B-25).
    text: str = ""


# Antwortmodelle bewusst ohne Wertgrenzen (ge/le, max_length): `transform_schema` nimmt sie aus dem
# API-Schema, `model_validate_json` prüfte sie aber — ein einziger Ausreißer verwürfe die ganze
# Antwort. Grenzen klemmen die Aufrufer selbst.


def _klein(wert: object) -> object:
    return wert.strip().lower() if isinstance(wert, str) else wert


# Laut Anthropic-Doku (Structured Outputs) kann Claude bei Enum-Werten die Groß-/Kleinschreibung
# abweichen lassen, obwohl das Schema sie vorgibt. Strikt geprüft verwürfe ein „Berechtigt“ die ganze
# Antwort. Alle Enum-Werte im Projekt sind klein geschrieben — darum vor der Prüfung angleichen.
# Verwendung: `ampel: KleinEnum[Literal["berechtigt", ...]]`
class KleinEnum:
    def __class_getitem__(cls, literal: object) -> object:
        return Annotated[literal, BeforeValidator(_klein)]


def antwortformat(schema: type[BaseModel]) -> dict:
    """`output_config` für ein Pydantic-Modell, umgeformt auf die Schema-Teilmenge der API."""
    return {"format": {"type": "json_schema", "schema": anthropic.transform_schema(schema.model_json_schema())}}


def offene_zitate(wert: object) -> list[str]:
    """Textwerte mit mehr öffnenden als schließenden Zitatzeichen — Anzeichen für A-15."""
    if isinstance(wert, str):
        offen = wert.count("„") > wert.count("“") or wert.count("»") > wert.count("«")
        return [wert[-60:]] if offen else []
    if isinstance(wert, dict):
        return [t for v in wert.values() for t in offene_zitate(v)]
    if isinstance(wert, list):
        return [t for v in wert for t in offene_zitate(v)]
    return []


def werte_aus(message: anthropic.types.Message, schema: type[T]) -> ClaudeAntwort[T]:
    """Antworttext gegen das Schema prüfen. Scheitert das, bleibt `daten` None."""
    text = next((b.text for b in message.content if getattr(b, "type", None) == "text"), "")
    daten: T | None = None
    if message.stop_reason == "max_tokens":
        _log.warning("Claude-Antwort abgeschnitten (max_tokens) — %s nicht auswertbar", schema.__name__)
    elif message.stop_reason == "refusal":
        # Sonnet 5.5 nennt eine Kategorie (cyber, bio, frontier_llm, reasoning_extraction,
        # general_harms); ältere SDK-Typen kennen das Feld nicht.
        details = getattr(message, "stop_details", None)
        _log.warning("Claude hat die Antwort verweigert (Kategorie %s) — %s nicht auswertbar",
                     getattr(details, "category", None), schema.__name__)
    else:
        try:
            daten = schema.model_validate_json(text)
        except ValidationError as exc:
            _log.warning("Claude-Antwort passt nicht zu %s: %s", schema.__name__, exc)
    if daten is not None and (offen := offene_zitate(daten.model_dump())):
        _log.warning("Claude-Antwort %s: Text endet in offenem Zitat, vermutlich abgeschnitten (A-15): %s",
                     schema.__name__, offen)
    return ClaudeAntwort(
        daten=daten,
        input_tokens=message.usage.input_tokens,
        output_tokens=message.usage.output_tokens,
        stop_reason=message.stop_reason,
        text=text,
    )


@cache
def _client(api_key: str) -> anthropic.Anthropic:
    """Ein Client je Key statt einer je Aufruf: Der Client hält den Verbindungspool. Neu angelegt
    baut jeder Aufruf seine Verbindung samt TLS-Handshake neu auf, und ungeschlossene Clients
    sammeln im Dauerbetrieb der API offene Verbindungen an."""
    return anthropic.Anthropic(api_key=api_key)


# Der Async-Client gehört zu der Event-Loop, in der er angelegt wurde. Die FastAPI-App hat genau
# eine, Skripte mit mehreren `asyncio.run` aber je Lauf eine neue — darum je Loop zwischenspeichern.
_async_clients: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, dict[str, anthropic.AsyncAnthropic]] = (
    weakref.WeakKeyDictionary()
)


def _async_client(api_key: str) -> anthropic.AsyncAnthropic:
    je_key = _async_clients.setdefault(asyncio.get_running_loop(), {})
    if api_key not in je_key:
        je_key[api_key] = anthropic.AsyncAnthropic(api_key=api_key)
    return je_key[api_key]


def frage(
    schema: type[T], *, api_key: str, system: str, prompt: str, max_tokens: int, effort: Effort = "low"
) -> ClaudeAntwort[T]:
    """Synchroner Aufruf. API-Fehler (Limit, Netz, Auth) werden nicht abgefangen — die Aufrufer
    unterscheiden sie bewusst von einer unbrauchbaren Antwort. `effort` gilt nur auf Sonnet 5.5;
    `low` passt laut Migrationsleitfaden für Extraktion, Klassifikation und Bewertung."""
    message = _client(api_key).messages.create(
        model=CLAUDE_MODELL,
        system=_entschaerfe_zitate(system) + _ZITAT_HINWEIS,
        messages=[{"role": "user", "content": _entschaerfe_zitate(prompt)}],
        **_modell_parameter(schema, max_tokens, effort),
    )
    return werte_aus(message, schema)


async def frage_async(
    schema: type[T], *, api_key: str, system: str, prompt: str, max_tokens: int, effort: Effort = "low"
) -> ClaudeAntwort[T]:
    """Asynchrone Variante für das Matching (läuft im Request der FastAPI-App)."""
    message = await _async_client(api_key).messages.create(
        model=CLAUDE_MODELL,
        system=_entschaerfe_zitate(system) + _ZITAT_HINWEIS,
        messages=[{"role": "user", "content": _entschaerfe_zitate(prompt)}],
        **_modell_parameter(schema, max_tokens, effort),
    )
    return werte_aus(message, schema)
