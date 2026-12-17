"""Belegprüfung im Programm-Autofill der Direkteingabe (Review Befund 3)."""
from api.ki_programm_autofill import _pruefe_belege


def _ergebnis(betrag, frist):
    return {
        "betrag_max": {"wert": betrag, "konfidenz": None},
        "frist": {"wert": frist, "konfidenz": None},
    }


def test_belegte_werte_bleiben():
    e = _pruefe_belege(_ergebnis(5000.0, "2027-03-31"), "Bis zu 5.000 Euro, Antrag bis 31.03.2027.")
    assert e["betrag_max"]["wert"] == 5000.0
    assert e["frist"]["wert"] == "2027-03-31"


def test_erfundene_werte_werden_leer():
    e = _pruefe_belege(_ergebnis(2_000_000.0, "2026-12-31"), "Wir fördern soziale Projekte.")
    assert e["betrag_max"] == {"wert": None, "konfidenz": None}
    assert e["frist"] == {"wert": None, "konfidenz": None}
