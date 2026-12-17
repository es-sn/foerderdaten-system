"""Fortschrittsanzeige des Matchings (E-14 Maßnahme 9)."""
import asyncio
from types import SimpleNamespace
from uuid import uuid4

from api.matching import engine, fortschritt
from api.matching.engine import Treffer


def test_ohne_beginne_wird_nichts_gemeldet():
    # Das Eval ruft die Engine ohne Router auf — dort darf kein Eintrag entstehen
    sid = uuid4()
    fortschritt.starte_bewertung(sid, 50)
    fortschritt.melde_bewertet(sid, 10)
    assert fortschritt.lese(sid) is None


def test_ablauf_suche_bewertung_ende():
    sid = uuid4()
    fortschritt.beginne(sid)
    assert fortschritt.lese(sid) == {"phase": "suche", "bewertet": 0, "gesamt": 0}
    fortschritt.starte_bewertung(sid, 50)
    fortschritt.melde_bewertet(sid, 10)
    assert fortschritt.lese(sid) == {"phase": "bewertung", "bewertet": 10, "gesamt": 50}
    fortschritt.melde_bewertet(sid, 99)
    assert fortschritt.lese(sid)["bewertet"] == 50
    fortschritt.beende(sid)
    assert fortschritt.lese(sid) is None


class _Db:
    def add(self, _): pass
    async def commit(self): pass


def test_ausgefallenes_paket_zaehlt_trotzdem_als_erledigt(monkeypatch):
    sid = uuid4()

    async def bewerte(paket, kopf, key):
        raise RuntimeError("API weg")

    monkeypatch.setattr(engine, "_bewerte_paket", bewerte)
    monkeypatch.setattr(engine, "_rerank_kopf", lambda *a: "")
    fenster = [Treffer(programm=SimpleNamespace(id=i)) for i in range(50)]

    fortschritt.beginne(sid)
    try:
        asyncio.run(engine._ki_reranking(
            fenster, SimpleNamespace(id=sid), None, None, "key", _Db(), pakete=5,
        ))
        assert fortschritt.lese(sid) == {"phase": "bewertung", "bewertet": 50, "gesamt": 50}
    finally:
        fortschritt.beende(sid)
