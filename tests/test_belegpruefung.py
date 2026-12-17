"""Schreibweisen, die die Belegprüfung erkennen muss (E-14 Maßnahme 5)."""
from datetime import date

import pytest

from utils.belegpruefung import betrag_belegt, datum_belegt, eigenanteil_belegt, zitat_belegt


@pytest.mark.parametrize("text", [
    "bis zu 5.000 € je Projekt", "maximal 5000 Euro", "bis 5 000 EUR", "bis 5 Tsd. Euro", "5.000,00 €",
])
def test_betrag_5000(text):
    assert betrag_belegt(5000, text)


def test_millionen():
    assert betrag_belegt(2_000_000, "Das Programm stellt 2 Mio. Euro bereit.")
    assert betrag_belegt(1_500_000, "Volumen von 1,5 Millionen Euro")


def test_erfundener_betrag_ist_nicht_belegt():
    """Fall aus C-11: Der Betrag stand nirgends im Text."""
    assert not betrag_belegt(20_000_000, "Gefördert werden innovative Vorhaben von KMU.")


def test_jahreszahl_ist_kein_betrag_fuer_andere_werte():
    assert not betrag_belegt(5000, "Antragsschluss ist 2027.")


@pytest.mark.parametrize("text", [
    "Frist: 31.03.2027", "bis 31.3.2027", "bis zum 31. März 2027", "Einsendeschluss 31.03.27", "2027-03-31",
])
def test_frist(text):
    assert datum_belegt(date(2027, 3, 31), text)


def test_falsche_frist():
    assert not datum_belegt(date(2027, 3, 31), "Anträge bis 30.09.2026")


def test_eigenanteil_direkt_und_ueber_foerderquote():
    assert eigenanteil_belegt(20, "Der Eigenanteil beträgt 20 %.")
    assert eigenanteil_belegt(20, "Die Förderquote liegt bei 80 Prozent.")
    assert not eigenanteil_belegt(10, "Förderquote 80 %")


def test_zitat():
    text = "Gefördert werden bis zu 80 %  der Ausgaben, ein „Eigenanteil“ ist Pflicht."
    assert zitat_belegt("bis zu 80 % der Ausgaben", text)
    assert zitat_belegt('ein "Eigenanteil" ist Pflicht', text)
    assert not zitat_belegt("Eigenanteil von 10 %", text)
    assert not zitat_belegt("", text)
