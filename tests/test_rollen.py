"""C-30: Das technische n8n-Konto darf nur Automatisierungs-Endpunkte aufrufen."""
import asyncio
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from fastapi.routing import APIRoute

from api.auth import ROLLE_BERATERIN, ROLLE_TECHNIK
from api.deps import get_current_user, get_konto_inkl_technik
from api.main import app

# Endpunkte, die das technische Konto aufrufen darf (n8n weekly_alerts)
TECHNIK_ENDPUNKTE = {("POST", "/alert/run")}


def _abhaengigkeiten(dependant) -> set:
    calls = set()
    for d in dependant.dependencies:
        calls.add(d.call)
        calls |= _abhaengigkeiten(d)
    return calls


def test_beraterin_kommt_durch():
    konto = SimpleNamespace(rolle=ROLLE_BERATERIN)
    assert asyncio.run(get_current_user(konto)) is konto


def test_technik_wird_abgewiesen():
    with pytest.raises(HTTPException) as e:
        asyncio.run(get_current_user(SimpleNamespace(rolle=ROLLE_TECHNIK)))
    assert e.value.status_code == 403


def test_nur_freigegebene_endpunkte_lassen_technik_zu():
    """Wer get_konto_inkl_technik ohne get_current_user nutzt, öffnet den Endpunkt für n8n."""
    offen = set()
    for route in app.routes:
        if not isinstance(route, APIRoute):
            continue
        calls = _abhaengigkeiten(route.dependant)
        if get_konto_inkl_technik in calls and get_current_user not in calls:
            offen |= {(m, route.path) for m in route.methods}
    assert offen == TECHNIK_ENDPUNKTE
