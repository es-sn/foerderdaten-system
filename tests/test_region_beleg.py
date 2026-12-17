"""C-27: Regionen aus der KI nur mit Fundstelle im Text."""
import pytest

from ki_pipeline.extraktion import _ExtraktionAntwort, _parse_ergebnis
from utils.belegpruefung import region_belegt


@pytest.mark.parametrize("region, text", [
    ("bundesweit", "Gefördert werden Vereine bundesweit."),
    ("bundesweit", "für gemeinnützige Organisationen in Deutschland"),
    ("Sachsen", "Sächsische Aufbaubank – Förderbank"),
    ("Sachsen", "Vereine mit Sitz in Sachsen"),
    ("Sachsen-Anhalt", "Land Sachsen-Anhalt"),
    ("Niedersachsen", "niedersächsische Vereine"),
    ("Nordrhein-Westfalen", "Landesprogramm NRW"),
    ("Magdeburg", "Projekte in Magdeburg"),
])
def test_region_belegt(region, text):
    assert region_belegt(region, text)


@pytest.mark.parametrize("region, text", [
    # Der Fall vom 2026-10-21: Die Seite nennt nur das Ministerium, keine Region
    ("bundesweit", "Das Ministerium für Familie, Frauen, Kultur und Integration bezuschusst Maßnahmen"),
    ("Sachsen", "Land Sachsen-Anhalt"),
    ("Sachsen", "niedersächsische Vereine"),
    ("Sachsen", "Vereine in Niedersachsen"),
    ("Bayern", "Vereine in Sachsen"),
])
def test_region_nicht_belegt(region, text):
    assert not region_belegt(region, text)


def test_unbelegte_region_wird_verworfen_belegte_bleibt():
    antwort = _ExtraktionAntwort(
        foerderarten=[], themenfelder=[], zielgruppen=[], region=["bundesweit", "Sachsen"],
        betrag_min=None, betrag_max=None, eigenanteil_erforderlich=None, eigenanteil_text=None,
        eigenanteil_quote_prozent=None, frist=None, antragsstatus="unbekannt", ki_anmerkung=None,
    )
    e = _parse_ergebnis(antwort.model_dump(), "Programm für Vereine mit Sitz in Sachsen.")
    assert e.region == ["Sachsen"]
    assert "region bundesweit" in e.ki_anmerkung
