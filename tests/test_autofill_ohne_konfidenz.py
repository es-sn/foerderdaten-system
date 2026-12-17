"""A-16: Organisations- und Programm-Autofill liefern keine KI-Selbstbewertung mehr."""
from api.ki_autofill import _normalisiere as normalisiere_profil
from api.ki_programm_autofill import _normalisiere as normalisiere_programm
from api.ki_programm_autofill import _pruefe_belege


def test_profil_ohne_konfidenz_und_mit_website_fallback():
    e = normalisiere_profil({
        "name": "SG Aufbau Elbe Magdeburg e.V.", "rechtsform": "e_v", "region": "Sachsen-Anhalt",
        "themenfelder": ["Sport und Bewegung", "Erfunden"], "zielgruppen": ["Erwachsene"],
        "kurzbeschreibung": None, "website": None, "gruendungsjahr": 1951,
    }, "https://aufbau-elbe-magdeburg.de")
    assert all(f["konfidenz"] is None for f in e.values())
    assert e["themenfelder"]["wert"] == ["Sport und Bewegung"]
    assert e["website"]["wert"] == "https://aufbau-elbe-magdeburg.de"
    assert e["gruendungsjahr"]["wert"] == 1951


def test_profil_verwirft_ungueltige_werte():
    e = normalisiere_profil({
        "name": " ", "rechtsform": "Verein", "region": "Mars", "themenfelder": [], "zielgruppen": [],
        "kurzbeschreibung": None, "website": "https://x.de", "gruendungsjahr": 1700,
    }, "https://x.de")
    assert (e["name"]["wert"], e["rechtsform"]["wert"], e["region"]["wert"]) == (None, None, None)
    assert e["gruendungsjahr"]["wert"] is None


def test_programm_ohne_konfidenz_und_belegpruefung_bleibt():
    e = normalisiere_programm({
        "name": "Engagementfonds", "foerdergeber": "LAGFA", "beschreibung": "Kostenerstattung",
        "foerderarten": ["Zuschuss"], "themenfelder": [], "zielgruppen": ["Vereine"],
        "region": ["bundesweit"], "betrag_max": 2500.0, "frist": "2026-12-31",
    })
    assert all(f["konfidenz"] is None for f in e.values())
    assert e["region"]["wert"] == ["Bundesweit"]
    geprueft = _pruefe_belege(e, "bis zu 2.500 € je Projekt, keine Frist")
    assert geprueft["betrag_max"]["wert"] == 2500.0
    assert geprueft["frist"] == {"wert": None, "konfidenz": None}
