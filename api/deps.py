from typing import AsyncGenerator
from uuid import UUID

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from api.auth import ROLLE_TECHNIK, decode_access_token
from api.config import settings
from db.models import User

_async_url = settings.postgres_url.replace("postgresql://", "postgresql+asyncpg://")
_engine = create_async_engine(
    _async_url,
    echo=False,
    pool_pre_ping=True,
    pool_size=10,
    max_overflow=5,
    pool_recycle=1800,
)
_AsyncSession = async_sessionmaker(_engine, expire_on_commit=False)

_bearer = HTTPBearer()


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with _AsyncSession() as session:
        yield session


async def get_konto_inkl_technik(
    credentials: HTTPAuthorizationCredentials = Depends(_bearer),
    db: AsyncSession = Depends(get_db),
) -> User:
    """Jedes aktive Konto, auch das technische n8n-Konto. Nur für Automatisierungs-Endpunkte."""
    token = credentials.credentials
    try:
        payload = decode_access_token(token)
        user_id: str = payload["sub"]
    except (JWTError, KeyError):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Ungültiger Token")

    result = await db.execute(select(User).where(User.id == UUID(user_id)))
    user = result.scalar_one_or_none()
    if user is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Benutzer nicht gefunden")
    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Benutzer ist deaktiviert")
    return user


async def get_current_user(user: User = Depends(get_konto_inkl_technik)) -> User:
    """Beraterinnen-Konto. Standard für alle Fach-Endpunkte (C-30)."""
    # Alle Beraterinnen sehen alle Fälle (Entscheidung 2026-11-17); gesperrt ist nur das
    # technische n8n-Konto, damit dessen Zugangsdaten in n8n keinen Zugriff auf Falldaten geben.
    if user.rolle == ROLLE_TECHNIK:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Technisches Konto: kein Zugriff auf Fachfunktionen",
        )
    return user