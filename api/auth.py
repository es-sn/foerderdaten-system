from datetime import datetime, timedelta, timezone

import bcrypt
from jose import jwt

from api.config import settings

ROLLE_BERATERIN = "beraterin"
ROLLE_TECHNIK = "technik"  # n8n-Konto: darf nur Automatisierungs-Endpunkte aufrufen (C-30)
ROLLEN = (ROLLE_BERATERIN, ROLLE_TECHNIK)


def hash_password(plain: str) -> str:
    return bcrypt.hashpw(plain.encode(), bcrypt.gensalt()).decode()


def verify_password(plain: str, hashed: str) -> bool:
    return bcrypt.checkpw(plain.encode(), hashed.encode())


def create_access_token(user_id: str, email: str, rolle: str) -> str:
    expire = datetime.now(timezone.utc) + timedelta(minutes=settings.jwt_expire_minutes)
    payload = {"sub": user_id, "email": email, "rolle": rolle, "exp": expire}
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str) -> dict:
    """Raises jose.JWTError on invalid/expired token."""
    return jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])