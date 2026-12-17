"""Aufteilung des Claude-Fensters auf parallele Pakete (E-14 Maßnahme 9)."""
from types import SimpleNamespace

from api.matching.engine import Treffer, _teile_fenster


def _fenster(n: int) -> list[Treffer]:
    return [Treffer(programm=SimpleNamespace(id=i)) for i in range(n)]


def test_ein_paket_behaelt_reihenfolge():
    fenster = _fenster(50)
    assert _teile_fenster(fenster, 1, "x") == [fenster]


def test_fuenf_pakete_decken_fenster_genau_einmal_ab():
    fenster = _fenster(50)
    pakete = _teile_fenster(fenster, 5, "profil-1")
    assert len(pakete) == 5
    assert all(len(p) == 10 for p in pakete)
    ids = [t.programm.id for p in pakete for t in p]
    assert sorted(ids) == list(range(50))


def test_aufteilung_ist_je_seed_wiederholbar_und_gemischt():
    fenster = _fenster(50)
    erste = [[t.programm.id for t in p] for p in _teile_fenster(fenster, 5, "profil-1")]
    zweite = [[t.programm.id for t in p] for p in _teile_fenster(fenster, 5, "profil-1")]
    assert erste == zweite
    # Nicht nach Rang: Paket 1 bekommt nicht einfach die Top 10
    assert sorted(erste[0]) != list(range(10))


def test_kleines_fenster_ohne_leere_pakete():
    pakete = _teile_fenster(_fenster(3), 5, "x")
    assert len(pakete) == 3
    assert all(pakete)
