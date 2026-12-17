"""Zuordnung der Eignungsurteile (Befund 22) und feste Regeln im Code (Befund 21)."""
from datetime import date
from uuid import UUID

from api.ki_eignungspruefung import _Bewertung, bester_detailtext, ordne_bewertungen, wende_feste_regeln_an

A, B, C = (str(UUID(int=i)) for i in (1, 2, 3))
PROGRAMME = [{"id": A, "name": "Programm A"}, {"id": B, "name": "Programm B"}]


def _bewertung(pid: str, ampel: str = "berechtigt", **kw) -> _Bewertung:
    werte = dict(
        programm_id=pid, ampel=ampel, begruendung="weil", ausschluss_kriterien=[],
        passung="passt", passung_begruendung="passt gut", datenluecke=False, datenluecke_hinweis=None,
    )
    werte.update(kw)
    return _Bewertung(**werte)


def test_reihenfolge_folgt_der_anfrage():
    ergebnis = ordne_bewertungen(PROGRAMME, [_bewertung(B), _bewertung(A)])
    assert [str(e.programm_id) for e in ergebnis] == [A, B]


def test_ausgelassenes_programm_ist_nicht_geprueft():
    """Früher fehlte es still oder bekam „wahrscheinlich berechtigt“, obwohl niemand urteilte."""
    ergebnis = ordne_bewertungen(PROGRAMME, [_bewertung(A)])
    assert len(ergebnis) == 2
    fehlt = ergebnis[1]
    assert fehlt.ampel == "nicht_geprueft"
    assert fehlt.passung is None
    assert fehlt.programm_name == "Programm B"


def test_fremde_id_wird_verworfen():
    ergebnis = ordne_bewertungen(PROGRAMME, [_bewertung(A), _bewertung(B), _bewertung(C)])
    assert {str(e.programm_id) for e in ergebnis} == {A, B}


def test_doppelte_bewertung_erste_gilt():
    ergebnis = ordne_bewertungen(
        PROGRAMME, [_bewertung(A, "nicht_berechtigt"), _bewertung(A, "berechtigt"), _bewertung(B)]
    )
    assert ergebnis[0].ampel == "nicht_berechtigt"


def test_datenluecke_hinweis_nur_bei_datenluecke():
    ergebnis = ordne_bewertungen(PROGRAMME, [
        _bewertung(A, datenluecke=False, datenluecke_hinweis="überflüssig"),
        _bewertung(B, datenluecke=True, datenluecke_hinweis="Verfahren fehlt"),
    ])
    assert ergebnis[0].datenluecke_hinweis is None
    assert ergebnis[1].datenluecke_hinweis == "Verfahren fehlt"


HEUTE = date(2026, 10, 20)


def test_verstrichene_frist_ist_nicht_berechtigt():
    """Claude hielt das Programm für berechtigt — die abgelaufene Frist entscheidet trotzdem."""
    programme = [{"id": A, "name": "Programm A", "frist": "2026-09-30"}]
    ergebnis = wende_feste_regeln_an(programme, None, ordne_bewertungen(programme, [_bewertung(A)]), HEUTE)
    assert ergebnis[0].ampel == "nicht_berechtigt"
    assert "30.09.2026" in ergebnis[0].ausschluss_kriterien[0]
    assert "Stichtag" in ergebnis[0].ausschluss_kriterien[0]


def test_frist_in_zukunft_bleibt_unveraendert():
    programme = [{"id": A, "name": "Programm A", "frist": "2027-03-31"}]
    ergebnis = wende_feste_regeln_an(programme, None, ordne_bewertungen(programme, [_bewertung(A)]), HEUTE)
    assert ergebnis[0].ampel == "berechtigt"


def test_regel_gilt_auch_fuer_nicht_gepruefte():
    programme = [{"id": A, "name": "Programm A", "frist": "2026-01-01"}]
    ergebnis = wende_feste_regeln_an(programme, None, ordne_bewertungen(programme, []), HEUTE)
    assert ergebnis[0].ampel == "nicht_berechtigt"
    assert ergebnis[0].begruendung.startswith("Frist laut Datenbank")


def test_mindestbetrag_ueber_wunsch_passt_nicht():
    programme = [{"id": A, "name": "Programm A", "betrag_min": 20000.0}]
    ergebnis = wende_feste_regeln_an(
        programme, {"gewuenschter_betrag": 3000.0}, ordne_bewertungen(programme, [_bewertung(A)]), HEUTE
    )
    assert ergebnis[0].passung == "passt_nicht"
    assert "20.000 EUR" in ergebnis[0].passung_begruendung
    assert ergebnis[0].ampel == "berechtigt"  # die Berechtigung berührt die Regel nicht


def test_ohne_wunschbetrag_keine_betragsregel():
    programme = [{"id": A, "name": "Programm A", "betrag_min": 20000.0}]
    ergebnis = wende_feste_regeln_an(programme, {}, ordne_bewertungen(programme, [_bewertung(A)]), HEUTE)
    assert ergebnis[0].passung == "passt"


def test_detailtext_ignoriert_kuratierte_abschnitte():
    """Kuratierte Texte sind ungeprüfte Claude-Entwürfe und bleiben vorerst draußen."""
    p = {"begleitdokumente": {"abschnitte": {"Antragsberechtigte": "Eingetragene Vereine."}}}
    assert bester_detailtext(p) is None
    herkunft, text = bester_detailtext({**p, "seitentext": "Bedingungen " * 30})
    assert herkunft == "Originalseite"
    assert "Eingetragene Vereine." not in text


def test_detailtext_faellt_auf_seitentext_zurueck():
    assert bester_detailtext({"seitentext": "Bedingungen " * 30})[0] == "Originalseite"
    assert bester_detailtext({"seitentext": "zu kurz"}) is None
    assert bester_detailtext({}) is None
