"""C-23: DSEE „Max. Fördersumme“ — Jahreszahlen und Monatssätze sind kein Höchstbetrag."""
import pytest

from crawler.dsee import _parse_betrag_max


@pytest.mark.parametrize("text, erwartet", [
    ("5.000 Euro", 5000.0),
    ("3.000 bis 5.000 €", 5000.0),
    ("bis zu 2.000 €", 2000.0),
    ("€ 1.500", 1500.0),
    ("10.000,- EUR", 10000.0),
    ("max. 2.500,50 €", 2500.5),
    ("5.000", 5000.0),                       # ohne Währung wie bisher
    ("Förderung bis 5.000 € (Stand 2025)", 5000.0),
    ("Fördersatz 2024, bis zu 800", 800.0),   # ohne Währung: Jahreszahl zählt nicht
])
def test_hoechstbetrag(text, erwartet):
    assert _parse_betrag_max(text) == erwartet


@pytest.mark.parametrize("text", [
    "Grundförderung 630 € pro Projektmonat (Fördersatz 2024)",   # der Fall aus C-23
    "500 € monatlich",
    "40 € je Tag und Teilnehmer",
    "nan",
    "",
    None,
    "nach Absprache",
])
def test_kein_hoechstbetrag(text):
    assert _parse_betrag_max(text) is None
