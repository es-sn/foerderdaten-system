"""Kontenverwaltung per Kommandozeile (E-18) — ohne Datenbank, Session als Attrappe."""
from unittest.mock import MagicMock

import pytest

from api.auth import verify_password
from scripts.nutzer import (
    MAX_BYTES,
    MIN_LAENGE,
    NutzerFehler,
    anlegen,
    erzeuge_passwort,
    normiere_email,
    pruefe_passwort,
    setze_aktiv,
    setze_passwort,
)

GUTES_PASSWORT = "x" * MIN_LAENGE


def _db(gefunden=None) -> MagicMock:
    db = MagicMock()
    db.query.return_value.filter.return_value.first.return_value = gefunden
    return db


def test_email_wird_normiert():
    assert normiere_email("  Beraterin@Stiftung.DE ") == "beraterin@stiftung.de"


@pytest.mark.parametrize("email", ["", "ohne-at", "@stiftung.de", "name@"])
def test_ungueltige_email(email):
    with pytest.raises(NutzerFehler):
        normiere_email(email)


def test_passwortgrenzen():
    pruefe_passwort(GUTES_PASSWORT)
    with pytest.raises(NutzerFehler, match="kurz"):
        pruefe_passwort("x" * (MIN_LAENGE - 1))
    with pytest.raises(NutzerFehler, match="lang"):
        pruefe_passwort("ä" * (MAX_BYTES // 2 + 1))  # Umlaute zählen doppelt in Byte


def test_erzeugtes_passwort_ist_gueltig_und_zufaellig():
    a, b = erzeuge_passwort(), erzeuge_passwort()
    pruefe_passwort(a)
    assert a != b


def test_anlegen_speichert_hash_nicht_klartext():
    db = _db()
    nutzer = anlegen(db, " Neu@Stiftung.de", " Name ", "beraterin", GUTES_PASSWORT)
    assert nutzer.email == "neu@stiftung.de"
    assert nutzer.name == "Name"
    assert nutzer.passwort_hash != GUTES_PASSWORT
    assert verify_password(GUTES_PASSWORT, nutzer.passwort_hash)
    db.add.assert_called_once_with(nutzer)
    db.commit.assert_called_once()


def test_anlegen_doppelt_wird_abgelehnt():
    db = _db(gefunden=MagicMock())
    with pytest.raises(NutzerFehler, match="existiert"):
        anlegen(db, "da@stiftung.de", "Name", "beraterin", GUTES_PASSWORT)
    db.commit.assert_not_called()


def test_anlegen_unbekannte_rolle():
    with pytest.raises(NutzerFehler, match="Rolle"):
        anlegen(_db(), "neu@stiftung.de", "Name", "admin", GUTES_PASSWORT)


def test_passwort_setzen_und_deaktivieren():
    vorhanden = MagicMock(is_active=True, passwort_hash="alt")
    db = _db(gefunden=vorhanden)
    setze_passwort(db, "da@stiftung.de", GUTES_PASSWORT)
    assert verify_password(GUTES_PASSWORT, vorhanden.passwort_hash)
    setze_aktiv(db, "da@stiftung.de", False)
    assert vorhanden.is_active is False


def test_unbekanntes_konto():
    with pytest.raises(NutzerFehler, match="Kein Konto"):
        setze_aktiv(_db(), "weg@stiftung.de", False)
