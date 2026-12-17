"""merge_ki_herkunft: ki_ursprung=true ist unveränderlich (CLAUDE.md, Datenbankschema)."""
from api.schemas.ki_herkunft import merge_ki_herkunft


def _feld(ki_ursprung: bool, manuell: bool = False) -> dict:
    return {"ki_ursprung": ki_ursprung, "manuell_bearbeitet": manuell}


def test_ki_ursprung_bleibt_bei_manueller_bearbeitung() -> None:
    bestand = {"region": _feld(True)}
    ergebnis = merge_ki_herkunft(bestand, {"region": _feld(False, manuell=True)})
    assert ergebnis["region"]["ki_ursprung"] is True
    assert ergebnis["region"]["manuell_bearbeitet"] is True


def test_manuelles_feld_wird_nicht_zur_ki() -> None:
    ergebnis = merge_ki_herkunft({"name": _feld(False)}, {"name": _feld(False, manuell=True)})
    assert ergebnis["name"]["ki_ursprung"] is False


def test_unberuehrte_felder_bleiben_erhalten() -> None:
    bestand = {"region": _feld(True), "website": _feld(True)}
    ergebnis = merge_ki_herkunft(bestand, {"region": _feld(False, manuell=True)})
    assert ergebnis["website"] == _feld(True)


def test_leere_eingabe_aendert_nichts() -> None:
    bestand = {"region": _feld(True)}
    assert merge_ki_herkunft(bestand, None) is bestand
    assert merge_ki_herkunft(bestand, {}) is bestand


def test_ohne_bestand_wird_eingabe_uebernommen() -> None:
    assert merge_ki_herkunft(None, {"name": _feld(True)}) == {"name": _feld(True)}


def test_ungueltige_eintraege_werden_ignoriert() -> None:
    bestand = {"region": _feld(True)}
    ergebnis = merge_ki_herkunft(bestand, {"region": "kaputt"})
    assert ergebnis["region"] == _feld(True)
