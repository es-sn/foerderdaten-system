"""Projektideen-Endpoint (AP-14, US-4.1): Freitext-Impuls zu einer Projektbeschreibung schärfen.

Die Förder-Strategie (US-4.2) ist am 2026-11-18 ausgebaut: Ihre Seite war seit F-02 nicht mehr im
Ablauf erreichbar, das Ergebnis wurde nirgends gespeichert, und die Ähnlichkeitssuche lief als
einzige über den ungenauen IVFFlat-Index (Review Befund 29).
"""
import asyncio
import logging

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from api.deps import get_current_user, get_db
from api.schemas.projektideen import ProjektideeSchaerfenRequest, ProjektideeSchaerfenResponse
from db.models import KiKostenLog, User
from utils.claude_kosten import CLAUDE_MODELL as _CLAUDE_MODELL
from utils.claude_kosten import berechne_kosten as _berechne_kosten

router = APIRouter(prefix="/projektideen", tags=["Projektideen"])
_log = logging.getLogger(__name__)


@router.post("/schaerfen", response_model=ProjektideeSchaerfenResponse)
async def schaerfe_projektidee(
    body: ProjektideeSchaerfenRequest,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """Wandelt Freitext-Impuls in strukturierte, förderfähige Projektbeschreibung um (US-4.1)."""
    from api.ki_projektideen import schaerfe_projektidee as _schaerfe

    ergebnis, in_tok, out_tok = await asyncio.to_thread(_schaerfe, body.freitext)

    # Vor der Fehlerprüfung: auch eine unbrauchbare Antwort ist abgerechnet (C-20)
    if in_tok is not None and out_tok is not None:
        kosten = _berechne_kosten(in_tok, out_tok)
        db.add(KiKostenLog(
            aufruf_typ="projektidee_schaerfen",
            modell=_CLAUDE_MODELL,
            input_tokens=in_tok,
            output_tokens=out_tok,
            kosten_usd=kosten,
        ))
        await db.commit()

    if ergebnis is None:
        return ProjektideeSchaerfenResponse(
            projekttitel=None,
            kurzbeschreibung=None,
            zielgruppe=None,
            massnahmen=[],
            wirkung=None,
            laufzeit_monate=None,
            budget_schaetzung=None,
            hinweis_foerderarten=[],
            fehler="KI-Schärfung nicht verfügbar. Bitte CLAUDE_API_KEY prüfen.",
        )

    return ProjektideeSchaerfenResponse(**ergebnis)
