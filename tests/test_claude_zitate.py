"""A-15: Deutsche Zitate dürfen Claude-Textfelder nicht abschneiden — ohne API-Aufruf."""
from utils.belegpruefung import zitat_belegt
from utils.claude_aufruf import _entschaerfe_zitate, offene_zitate


def test_deutsche_zitate_gehen_als_guillemets_hinein():
    assert _entschaerfe_zitate("Workshop „Lesen am Abend“") == "Workshop »Lesen am Abend«"


def test_offenes_zitat_wird_erkannt():
    # Genau der Freitext vom 2026-10-21: Claude schloss mit geradem " und beendete damit das Feld
    daten = {"freitext": "Der Verein möchte den Lese-Workshop „Lesen am Abend", "liste": ["ok"]}
    assert offene_zitate(daten) == ["Der Verein möchte den Lese-Workshop „Lesen am Abend"]


def test_geschlossene_zitate_sind_unauffaellig():
    daten = {"a": "Workshop »Lesen am Abend« in Magdeburg", "b": [{"c": "„Kleine Hilfe“"}], "d": 3}
    assert offene_zitate(daten) == []


def test_offenes_guillemet_wird_erkannt():
    assert offene_zitate(["Stiftung »Kleine Hilfe"]) == ["Stiftung »Kleine Hilfe"]


def test_belegpruefung_versteht_guillemets_aus_der_antwort():
    quelle = "Der Eigenanteil beträgt „mindestens 10 Prozent“ der Kosten."
    assert zitat_belegt("»mindestens 10 Prozent«", quelle)
