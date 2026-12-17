from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from api.deps import get_current_user, get_db
from api.schemas.quelle import QuelleListItem
from db.models import Quelle, User

router = APIRouter(prefix="/quellen", tags=["Quellen"])


@router.get("", response_model=list[QuelleListItem])
async def list_quellen(
    db: AsyncSession = Depends(get_db),
    _: User = Depends(get_current_user),
):
    """Aktive Quellen — füttert das Quelle-Dropdown der Förderprogramm-Liste."""
    result = await db.execute(
        select(Quelle).where(Quelle.aktiv.is_(True)).order_by(Quelle.name)
    )
    return [QuelleListItem.model_validate(q) for q in result.scalars().all()]