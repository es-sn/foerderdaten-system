"""Der Claude-Fallback der Extraktion liefert eine Form, die `_parse_ergebnis` versteht."""
from datetime import date

from ki_pipeline.extraktion import _ExtraktionAntwort, _parse_ergebnis


def test_schemaantwort_wird_zum_ergebnis():
    antwort = _ExtraktionAntwort(
        foerderarten=["Zuschuss"], themenfelder=["Sport"], zielgruppen=["Vereine"], region=["Sachsen"],
        betrag_min=None, betrag_max=5000.0, eigenanteil_erforderlich=True, eigenanteil_text="10 % Eigenanteil",
        eigenanteil_quote_prozent=10.0, frist="2027-03-31", antragsstatus="offen", ki_anmerkung=None,
    )
    ergebnis = _parse_ergebnis(antwort.model_dump())
    assert ergebnis.frist == date(2027, 3, 31)
    assert ergebnis.betrag_max == 5000.0
    assert ergebnis.eigenanteil_erforderlich is True
    assert ergebnis.antragsstatus == "offen"


def test_ungueltige_frist_bleibt_leer():
    antwort = _ExtraktionAntwort(
        foerderarten=[], themenfelder=[], zielgruppen=[], region=[], betrag_min=None, betrag_max=None,
        eigenanteil_erforderlich=None, eigenanteil_text=None, eigenanteil_quote_prozent=None,
        frist="Ende März", antragsstatus="unbekannt", ki_anmerkung=None,
    )
    assert _parse_ergebnis(antwort.model_dump()).frist is None


def _antwort(**kw):
    werte = dict(
        foerderarten=["Zuschuss"], themenfelder=["Sport"], zielgruppen=["Vereine"], region=["Sachsen"],
        betrag_min=None, betrag_max=None, eigenanteil_erforderlich=None, eigenanteil_text=None,
        eigenanteil_quote_prozent=None, frist=None, antragsstatus="offen", ki_anmerkung=None,
    )
    werte.update(kw)
    return _ExtraktionAntwort(**werte).model_dump()


def test_erfundener_betrag_wird_verworfen_und_senkt_konfidenz():
    """C-11: Der Betrag stand nicht im Text — er darf weder bleiben noch die Konfidenz heben."""
    text = "Gefördert werden Vereine im Sport in Sachsen. Anträge laufend."
    mit_beleg = _parse_ergebnis(_antwort(betrag_max=20_000_000.0))
    ohne_beleg = _parse_ergebnis(_antwort(betrag_max=20_000_000.0), text)
    assert ohne_beleg.betrag_max is None
    assert "betrag_max" in ohne_beleg.ki_anmerkung
    assert ohne_beleg.konfidenz_score < mit_beleg.konfidenz_score


def test_belegte_werte_bleiben():
    text = "Zuschuss bis 5.000 € für Vereine in Sachsen, Frist 31. März 2027, Eigenanteil von 10 % erforderlich."
    e = _parse_ergebnis(_antwort(
        betrag_max=5000.0, frist="2027-03-31", eigenanteil_quote_prozent=10.0,
        eigenanteil_erforderlich=True, eigenanteil_text="Eigenanteil von 10 % erforderlich",
    ), text)
    assert (e.betrag_max, e.frist, e.eigenanteil_quote_prozent) == (5000.0, date(2027, 3, 31), 10.0)
    assert e.eigenanteil_erforderlich is True
    assert e.ki_anmerkung is None


def test_unbelegtes_zitat_nimmt_flag_mit():
    e = _parse_ergebnis(_antwort(eigenanteil_erforderlich=True, eigenanteil_text="20 % Eigenmittel"), "Kein Wort dazu.")
    assert e.eigenanteil_text is None
    assert e.eigenanteil_erforderlich is None
