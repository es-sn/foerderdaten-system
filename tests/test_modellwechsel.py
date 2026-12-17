"""E-14 Schritt 2.4: Anfrageparameter je Modell (Sonnet 4.6 ↔ Sonnet 5.5)."""
from pydantic import BaseModel

import utils.claude_aufruf as aufruf
from utils.claude_kosten import _PREISE, MODELL_SONNET_46, MODELL_SONNET_55


class _Schema(BaseModel):
    wert: str


def test_sonnet_46_behaelt_temperatur_und_grenze(monkeypatch):
    monkeypatch.setattr(aufruf, "CLAUDE_MODELL", MODELL_SONNET_46)
    p = aufruf._modell_parameter(_Schema, 1024, "low")
    assert p["temperature"] == 0.0
    assert p["max_tokens"] == 1024
    assert "effort" not in p["output_config"]


def test_sonnet_55_ohne_temperatur_mit_effort_und_reserve(monkeypatch):
    monkeypatch.setattr(aufruf, "CLAUDE_MODELL", MODELL_SONNET_55)
    p = aufruf._modell_parameter(_Schema, 1024, "medium")
    assert "temperature" not in p  # 400 auf Sonnet 5.5
    assert "thinking" not in p      # adaptiv; `disabled` wäre ein 400
    assert p["output_config"]["effort"] == "medium"
    assert p["output_config"]["format"]["type"] == "json_schema"
    assert p["max_tokens"] > 1024 * 1.3


def test_preise_fuer_beide_modelle():
    assert set(_PREISE) == {MODELL_SONNET_46, MODELL_SONNET_55}
