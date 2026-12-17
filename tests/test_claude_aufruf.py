"""Schema-Bindung der Claude-Aufrufe (E-14 Schritt 2) — ohne API-Aufruf."""
from types import SimpleNamespace

import pytest
from pydantic import BaseModel

from api.ki_autofill import _ProfilAntwort
from api.ki_eignungspruefung import _EignungsAntwort
from api.ki_programm_autofill import _ProgrammAntwort
from api.ki_projektideen import _ProjektideeAntwort
from api.ki_suchprofil import _SuchprofilAntwort
from api.ki_vorqualifizierung import _VorqualifizierungAntwort
from api.matching.engine import _RerankAntwort
from ki_pipeline.extraktion import _ExtraktionAntwort
from utils.claude_aufruf import antwortformat, werte_aus

ALLE_SCHEMAS = [
    _ProfilAntwort, _EignungsAntwort, _ProgrammAntwort, _ProjektideeAntwort,
    _SuchprofilAntwort, _VorqualifizierungAntwort, _RerankAntwort, _ExtraktionAntwort,
]


class _Mini(BaseModel):
    name: str
    zahl: int


def _nachricht(text: str, stop_reason: str = "end_turn") -> SimpleNamespace:
    return SimpleNamespace(
        content=[SimpleNamespace(type="text", text=text)],
        stop_reason=stop_reason,
        usage=SimpleNamespace(input_tokens=100, output_tokens=20),
    )


@pytest.mark.parametrize("schema", ALLE_SCHEMAS, ids=lambda s: s.__name__)
def test_schema_ist_api_tauglich(schema):
    """Jedes Antwortmodell lässt sich in die Schema-Teilmenge der API umformen: Objekt als Wurzel,
    keine Zusatzfelder. Ein Array als Wurzel (wie früher bei der Eignungsprüfung) ginge nicht."""
    format_ = antwortformat(schema)["format"]
    assert format_["type"] == "json_schema"
    assert format_["schema"]["type"] == "object"
    assert format_["schema"]["additionalProperties"] is False


def test_gueltige_antwort_wird_gelesen():
    antwort = werte_aus(_nachricht('{"name": "a", "zahl": 3}'), _Mini)
    assert antwort.daten == _Mini(name="a", zahl=3)
    assert (antwort.input_tokens, antwort.output_tokens) == (100, 20)


def test_unpassende_antwort_behaelt_token():
    """C-20: Auch eine unbrauchbare Antwort ist abgerechnet — die Token müssen ankommen."""
    antwort = werte_aus(_nachricht('{"name": "a"}'), _Mini)
    assert antwort.daten is None
    assert antwort.input_tokens == 100


def test_abgeschnittene_antwort_liefert_rohtext():
    antwort = werte_aus(_nachricht('{"name": "a", "za', stop_reason="max_tokens"), _Mini)
    assert antwort.daten is None
    assert antwort.text.startswith('{"name"')


def test_verweigerung_liefert_keine_daten():
    antwort = werte_aus(_nachricht('{"name": "a", "zahl": 3}', stop_reason="refusal"), _Mini)
    assert antwort.daten is None


def test_enum_unabhaengig_von_gross_kleinschreibung():
    """Laut Anthropic-Doku kann Claude die Schreibweise von Enum-Werten abweichen lassen."""
    text = ('{"bewertungen": [{"programm_id": "a", "ampel": "Berechtigt", "begruendung": "x", '
            '"ausschluss_kriterien": [], "passung": " Passt_nicht", "passung_begruendung": "y", '
            '"datenluecke": false, "datenluecke_hinweis": null}]}')
    antwort = werte_aus(_nachricht(text), _EignungsAntwort)
    assert antwort.daten.bewertungen[0].ampel == "berechtigt"
    assert antwort.daten.bewertungen[0].passung == "passt_nicht"


def test_enum_schema_bleibt_enum():
    """Der Validator darf die Enum-Vorgabe im API-Schema nicht aufweichen."""
    defs = antwortformat(_EignungsAntwort)["format"]["schema"]["$defs"]
    assert defs["_Bewertung"]["properties"]["ampel"]["enum"] == [
        "berechtigt", "wahrscheinlich_berechtigt", "nicht_berechtigt",
    ]


def test_client_wird_je_key_wiederverwendet():
    from utils.claude_aufruf import _client

    assert _client("key-a") is _client("key-a")
    assert _client("key-a") is not _client("key-b")


def test_async_client_je_event_loop():
    import asyncio

    from utils.claude_aufruf import _async_client

    async def zweimal():
        return _async_client("key-a"), _async_client("key-a")

    erster, zweiter = asyncio.run(zweimal())
    assert erster is zweiter
    # Eine neue Loop (zweites asyncio.run im Skript) bekommt einen eigenen Client
    anderer, _ = asyncio.run(zweimal())
    assert anderer is not erster

