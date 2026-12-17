"""Stufe-3-Varianten (E-14 Maßnahme 8): Sortierung der Kandidaten vor dem Claude-Fenster."""
from types import SimpleNamespace

import pytest

from api.matching.engine import Treffer, _durchschnittsraenge, stufe3_scores

_K = 15


def _treffer(tag: float, cosinus: float, themenfelder: bool = True, status: str = "offen") -> Treffer:
    programm = SimpleNamespace(
        themenfelder=["Sport"] if themenfelder else [],
        antragsstatus=status,
        vorfilter_relevant=True,
    )
    vektor = cosinus if cosinus >= 0.50 else 0.0
    return Treffer(programm=programm, tag_score=tag, vektor_score=vektor, cosinus=cosinus)


def _reihenfolge(treffer: list[Treffer], modus: str, tag_ersatz: float = 0.0) -> list[int]:
    scores = stufe3_scores(treffer, modus, tag_ersatz, _K)
    return sorted(range(len(treffer)), key=lambda i: scores[i], reverse=True)


def test_review_beispiel_gewichtet_bevorzugt_tag_treffer():
    # Review Befund 16: A passt thematisch kaum, liegt aber im Text deutlich vorn; B umgekehrt.
    a = _treffer(tag=0.0, cosinus=0.65)
    b = _treffer(tag=1.0, cosinus=0.49)
    assert _reihenfolge([a, b], "gewichtet") == [1, 0]
    assert _reihenfolge([a, b], "vektor") == [0, 1]


def test_vektor_nutzt_ungekappten_cosinus():
    unter_schwelle = [_treffer(0.0, 0.49), _treffer(0.0, 0.45)]
    assert stufe3_scores(unter_schwelle, "vektor", 0.0, _K) == [0.49, 0.45]


def test_rrf_zaehlt_nur_raenge():
    # Gleiche Rangpositionen ergeben gleichen Score, egal wie weit die Rohwerte auseinanderliegen.
    eng = stufe3_scores([_treffer(1.0, 0.51), _treffer(0.0, 0.50)], "rrf", 0.0, _K)
    weit = stufe3_scores([_treffer(1.0, 0.90), _treffer(0.0, 0.10)], "rrf", 0.0, _K)
    assert eng == pytest.approx(weit)
    assert eng[0] == pytest.approx(2 / (_K + 1))


def test_rrf_gleichstand_bekommt_durchschnittsrang():
    assert _durchschnittsraenge([0.5, 1.0, 0.5, 0.0]) == [2.5, 1.0, 2.5, 4.0]
    scores = stufe3_scores([_treffer(0.5, 0.60), _treffer(0.5, 0.60)], "rrf", 0.0, _K)
    assert scores[0] == scores[1]


def test_normiert_streckt_cosinus_auf_null_bis_eins():
    scores = stufe3_scores([_treffer(0.0, 0.65), _treffer(0.0, 0.49), _treffer(0.0, 0.57)], "normiert", 0.0, _K)
    assert scores == pytest.approx([0.6, 0.0, 0.3])


def test_normiert_bei_gleichem_cosinus_ohne_division_durch_null():
    scores = stufe3_scores([_treffer(1.0, 0.55), _treffer(0.0, 0.55)], "normiert", 0.0, _K)
    assert scores == pytest.approx([0.4, 0.0])


@pytest.mark.parametrize("modus", ["gewichtet", "rrf", "normiert"])
def test_ohne_themenfelder_gilt_tag_ersatz(modus: str):
    # Programm ohne Themenfelder: tag_score 0 ist Datenlücke, nicht Nicht-Passung (C-14).
    ohne = _treffer(tag=0.0, cosinus=0.60, themenfelder=False)
    mit = _treffer(tag=0.0, cosinus=0.60)
    scores = stufe3_scores([ohne, mit], modus, tag_ersatz=0.5, rrf_k=_K)
    assert scores[0] > scores[1]


@pytest.mark.parametrize("modus", ["gewichtet", "vektor", "rrf", "normiert"])
def test_status_malus_in_allen_varianten_gleich(modus: str, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr("api.matching.engine._MALUS_STATUS_UNBEKANNT", 0.5)
    offen, unbekannt = _treffer(0.5, 0.60), _treffer(0.5, 0.60, status="unbekannt")
    scores = stufe3_scores([offen, unbekannt], modus, 0.0, _K)
    assert scores[1] == pytest.approx(scores[0] * 0.5)


def test_unbekannter_modus_wird_abgelehnt():
    with pytest.raises(ValueError):
        stufe3_scores([_treffer(0.0, 0.5)], "hybrid", 0.0, _K)


def test_gesamt_score_ohne_claude_folgt_der_variante():
    t = _treffer(tag=1.0, cosinus=0.49)
    standard = t.gesamt_score
    t.stufe3_score = 0.123
    assert t.gesamt_score == pytest.approx(0.123)
    assert standard != pytest.approx(0.123)
