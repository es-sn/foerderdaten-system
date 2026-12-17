import asyncio
import logging
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from api.deps import get_current_user, get_db
from api.schemas.ki_herkunft import merge_ki_herkunft
from api.schemas.organisation import (
    AutofillFeld,
    AutofillRequest,
    AutofillResponse,
    OrganisationCreate,
    OrganisationListResponse,
    OrganisationRead,
    OrganisationUpdate,
)
from db.models import Anfrage, KiKostenLog, Organisation, User
from utils.claude_kosten import CLAUDE_MODELL as _CLAUDE_MODELL
from utils.claude_kosten import berechne_kosten as _berechne_kosten

router = APIRouter(prefix="/organisationen", tags=["Organisationen"])
_log = logging.getLogger(__name__)


@router.post("/autofill", response_model=AutofillResponse)
async def autofill_organisation(
    body: AutofillRequest,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    from api.ki_autofill import crawle_url, extrahiere_profil

    text = await asyncio.to_thread(crawle_url, body.url)
    if text is None:
        return AutofillResponse(fehler="Website konnte nicht geladen werden. Bitte URL prüfen.")

    ergebnis, input_tok, output_tok = await asyncio.to_thread(extrahiere_profil, text, body.url)
    # Vor der Fehlerprüfung: auch eine unbrauchbare Antwort ist abgerechnet (C-20)
    if input_tok is not None and output_tok is not None:
        kosten = _berechne_kosten(input_tok, output_tok)
        db.add(KiKostenLog(
            aufruf_typ="orga_autofill",
            modell=_CLAUDE_MODELL,
            input_tokens=input_tok,
            output_tokens=output_tok,
            kosten_usd=kosten,
            organisations_id=body.organisations_id,
        ))
        await db.commit()
        _log.info("Autofill [%s]: %d+%d Tokens | $%.4f", body.url, input_tok, output_tok, kosten)

    if ergebnis is None:
        return AutofillResponse(fehler="KI-Extraktion fehlgeschlagen. Felder bitte manuell ausfüllen.")

    return AutofillResponse(
        **{k: AutofillFeld(**v) for k, v in ergebnis.items()},
        ki_quelle=_CLAUDE_MODELL,
    )


@router.get("", response_model=OrganisationListResponse)
async def list_organisationen(
    suche: str | None = Query(None, description="Freitext-Suche im Namen"),
    skip: int = Query(0, ge=0),
    limit: int = Query(100, ge=1, le=500),
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    query = select(Organisation).order_by(Organisation.name)
    if suche:
        query = query.where(Organisation.name.ilike(f"%{suche}%"))
    result = await db.execute(query.offset(skip).limit(limit))
    items = result.scalars().all()
    return OrganisationListResponse(items=[OrganisationRead.model_validate(o) for o in items])


@router.post("", response_model=OrganisationRead, status_code=status.HTTP_201_CREATED)
async def create_organisation(
    body: OrganisationCreate,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    data = body.model_dump()
    if data.get("ki_herkunft"):
        data["ki_herkunft"] = {k: v.model_dump() for k, v in body.ki_herkunft.items()}
    org = Organisation(**data)
    db.add(org)
    await db.commit()
    await db.refresh(org)
    return OrganisationRead.model_validate(org)


@router.get("/{org_id}", response_model=OrganisationRead)
async def get_organisation(
    org_id: UUID,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    result = await db.execute(select(Organisation).where(Organisation.id == org_id))
    org = result.scalar_one_or_none()
    if org is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Organisation nicht gefunden")
    return OrganisationRead.model_validate(org)


@router.patch("/{org_id}", response_model=OrganisationRead)
async def update_organisation(
    org_id: UUID,
    body: OrganisationUpdate,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    result = await db.execute(select(Organisation).where(Organisation.id == org_id))
    org = result.scalar_one_or_none()
    if org is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Organisation nicht gefunden")
    data = body.model_dump(exclude={"ki_herkunft"})
    for key, value in data.items():
        setattr(org, key, value)
    incoming_herkunft = (
        {k: v.model_dump() for k, v in body.ki_herkunft.items()} if body.ki_herkunft else None
    )
    org.ki_herkunft = merge_ki_herkunft(org.ki_herkunft, incoming_herkunft)
    await db.commit()
    await db.refresh(org)
    return OrganisationRead.model_validate(org)


@router.get("/{org_id}/history")
async def get_organisation_history(
    org_id: UUID,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    org_result = await db.execute(select(Organisation).where(Organisation.id == org_id))
    if org_result.scalar_one_or_none() is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Organisation nicht gefunden")

    anfragen_result = await db.execute(
        select(Anfrage).where(Anfrage.organisations_id == org_id).order_by(Anfrage.created_at.desc())
    )

    return {
        "organisations_id": str(org_id),
        "anfragen": [
            {
                "id": str(a.id),
                "status": a.status,
                "anliegen_freitext": a.anliegen_freitext,
                "created_at": a.created_at.isoformat(),
            }
            for a in anfragen_result.scalars().all()
        ],
    }
