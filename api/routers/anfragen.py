import asyncio
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from api.deps import get_current_user, get_db
from api.ki_vorqualifizierung import vorqualifiziere
from api.schemas.anfrage import AnfrageCreate, AnfrageListResponse, AnfrageRead, AnfrageUpdate
from db.models import Anfrage, KiKostenLog, User
from ki_pipeline.config import KIPipelineSettings
from utils.claude_kosten import CLAUDE_MODELL as _CLAUDE_MODELL
from utils.claude_kosten import berechne_kosten as _berechne_kosten

router = APIRouter(prefix="/anfragen", tags=["Anfragen"])


@router.get("", response_model=AnfrageListResponse)
async def list_anfragen(
    status_filter: str | None = Query(None, alias="status"),
    beraterin_id: UUID | None = Query(None),
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    query = select(Anfrage)
    if status_filter:
        query = query.where(Anfrage.status == status_filter)
    if beraterin_id:
        query = query.where(Anfrage.beraterin_id == beraterin_id)

    total_result = await db.execute(select(func.count()).select_from(query.subquery()))
    total = total_result.scalar_one()

    items_result = await db.execute(
        query.order_by(Anfrage.created_at.desc()).offset(skip).limit(limit)
    )
    items = items_result.scalars().all()

    return AnfrageListResponse(
        items=[AnfrageRead.model_validate(a) for a in items],
        total=total,
        skip=skip,
        limit=limit,
    )


@router.post("", response_model=AnfrageRead, status_code=status.HTTP_201_CREATED)
async def create_anfrage(
    body: AnfrageCreate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    anfrage = Anfrage(**body.model_dump(), beraterin_id=current_user.id)
    db.add(anfrage)
    await db.commit()
    await db.refresh(anfrage)
    return AnfrageRead.model_validate(anfrage)


@router.get("/{anfrage_id}", response_model=AnfrageRead)
async def get_anfrage(
    anfrage_id: UUID,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    result = await db.execute(select(Anfrage).where(Anfrage.id == anfrage_id))
    anfrage = result.scalar_one_or_none()
    if anfrage is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Anfrage nicht gefunden")
    return AnfrageRead.model_validate(anfrage)


@router.post("/{anfrage_id}/ki-vorqualifizierung", response_model=AnfrageRead)
async def ki_vorqualifizierung(
    anfrage_id: UUID,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    result = await db.execute(select(Anfrage).where(Anfrage.id == anfrage_id))
    anfrage = result.scalar_one_or_none()
    if anfrage is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Anfrage nicht gefunden")

    ki_settings = KIPipelineSettings()
    einschaetzung, input_tok, output_tok = await asyncio.to_thread(
        vorqualifiziere,
        anfrage.anliegen_freitext,
        anfrage.projektidee_freitext,
        ki_settings,
    )
    # Vor der Fehlerprüfung: auch eine unbrauchbare Antwort ist abgerechnet (C-20)
    if input_tok is not None and output_tok is not None:
        kosten = _berechne_kosten(input_tok, output_tok)
        db.add(KiKostenLog(
            aufruf_typ="vorqualifizierung",
            modell=_CLAUDE_MODELL,
            input_tokens=input_tok,
            output_tokens=output_tok,
            kosten_usd=kosten,
            anfrage_id=anfrage_id,
        ))

    if einschaetzung is None:
        await db.commit()
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="KI-Vorqualifizierung fehlgeschlagen — Ollama und Claude lieferten kein Ergebnis",
        )

    anfrage.ki_einschaetzung = einschaetzung
    await db.commit()
    await db.refresh(anfrage)
    return AnfrageRead.model_validate(anfrage)


@router.patch("/{anfrage_id}", response_model=AnfrageRead)
async def update_anfrage(
    anfrage_id: UUID,
    body: AnfrageUpdate,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    result = await db.execute(select(Anfrage).where(Anfrage.id == anfrage_id))
    anfrage = result.scalar_one_or_none()
    if anfrage is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Anfrage nicht gefunden")

    for field, value in body.model_dump(exclude_none=True).items():
        setattr(anfrage, field, value)

    await db.commit()
    await db.refresh(anfrage)
    return AnfrageRead.model_validate(anfrage)
