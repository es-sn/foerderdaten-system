from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from api.deps import get_current_user, get_db
from api.schemas.merkliste import MerklisteCreate, MerklisteRead
from db.models import Foerderprogramm, Merkliste, User

router = APIRouter(prefix="/merkliste", tags=["Merkliste"])


@router.post("", response_model=MerklisteRead, status_code=status.HTTP_201_CREATED)
async def add_to_merkliste(
    body: MerklisteCreate,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    eintrag = Merkliste(**body.model_dump())
    db.add(eintrag)
    try:
        await db.commit()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Eintrag bereits in Merkliste")
    await db.refresh(eintrag)
    return MerklisteRead.model_validate(eintrag)


@router.get("", response_model=list[MerklisteRead])
async def list_merkliste(
    anfrage_id: UUID = Query(...),
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    stmt = (
        select(
            Merkliste,
            Foerderprogramm.name.label("foerderprogramm_name"),
            Foerderprogramm.frist.label("frist"),
            Foerderprogramm.antragsstatus.label("antragsstatus"),
        )
        .join(Foerderprogramm, Merkliste.foerderprogramm_id == Foerderprogramm.id, isouter=True)
        .where(Merkliste.anfrage_id == anfrage_id)
        .order_by(Merkliste.created_at.desc())
    )
    rows = (await db.execute(stmt)).all()
    return [
        MerklisteRead(
            id=row.Merkliste.id,
            anfrage_id=row.Merkliste.anfrage_id,
            foerderprogramm_id=row.Merkliste.foerderprogramm_id,
            foerderprogramm_name=row.foerderprogramm_name,
            frist=row.frist,
            antragsstatus=row.antragsstatus,
            notiz=row.Merkliste.notiz,
            created_at=row.Merkliste.created_at,
        )
        for row in rows
    ]


@router.delete("/{eintrag_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_from_merkliste(
    eintrag_id: UUID,
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    result = await db.execute(select(Merkliste).where(Merkliste.id == eintrag_id))
    eintrag = result.scalar_one_or_none()
    if eintrag is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Eintrag nicht gefunden")
    await db.delete(eintrag)
    await db.commit()
