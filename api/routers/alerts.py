"""Alert-Engine Router (AP-08) — POST /alert/run."""
import logging

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from api.alert_engine import run_alert_lauf
from api.deps import get_db, get_konto_inkl_technik
from api.schemas.alert import AlertLaufResponse
from db.models import User

log = logging.getLogger(__name__)

router = APIRouter(prefix="/alert", tags=["Alert-Engine"])


@router.post(
    "/run",
    response_model=AlertLaufResponse,
    summary="Alert-Lauf starten",
    description=(
        "Prüft alle aktiven Suchprofile gegen neue/geänderte Programme der letzten 7 Tage "
        "und sendet Alert-E-Mails an die zuständigen Beraterinnen. "
        "Läuft wöchentlich via n8n (Montag 06:00)."
    ),
)
async def alert_run(
    db: AsyncSession = Depends(get_db),
    # n8n (weekly_alerts) ruft diesen Endpunkt mit dem technischen Konto auf
    _current_user: User = Depends(get_konto_inkl_technik),
) -> AlertLaufResponse:
    log.info("Alert-Lauf angefordert von Benutzer %s", _current_user.email)
    ergebnis = await run_alert_lauf(db)
    return AlertLaufResponse(
        suchprofile_gesamt=ergebnis.suchprofile_gesamt,
        suchprofile_mit_treffern=ergebnis.suchprofile_mit_treffern,
        beraterinnen_benachrichtigt=ergebnis.beraterinnen_benachrichtigt,
        mails_gesendet=ergebnis.mails_gesendet,
        fehler=ergebnis.fehler,
    )