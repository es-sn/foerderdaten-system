"""_leite_antragsstatus: regelbasiert aus Frist und Rolling-Stichwörtern, kein LLM."""
from datetime import date, timedelta

import pytest

from crawler.db_writer import _leite_antragsstatus


def test_frist_in_der_zukunft_ist_offen() -> None:
    assert _leite_antragsstatus(date.today() + timedelta(days=30), None) == "offen"


def test_frist_heute_ist_noch_offen() -> None:
    assert _leite_antragsstatus(date.today(), None) == "offen"


def test_frist_in_der_vergangenheit_ist_geschlossen() -> None:
    assert _leite_antragsstatus(date.today() - timedelta(days=1), None) == "geschlossen"


def test_frist_schlaegt_rolling_text() -> None:
    """Ist eine Frist gesetzt, entscheidet allein das Datum."""
    assert _leite_antragsstatus(date.today() - timedelta(days=1), "Anträge jederzeit möglich") == "geschlossen"


@pytest.mark.parametrize("text", [
    "Anträge können fortlaufend gestellt werden",
    "Jederzeit",
    "Bewerbung ganzjährig möglich",
    "keine Frist",
])
def test_rolling_ohne_frist_ist_offen(text: str) -> None:
    assert _leite_antragsstatus(None, text) == "offen"


@pytest.mark.parametrize("text", [None, "", "Stichtag wird noch bekannt gegeben"])
def test_ohne_frist_und_ohne_signal_unbekannt(text: str | None) -> None:
    assert _leite_antragsstatus(None, text) == "unbekannt"
