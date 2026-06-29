from datetime import datetime, timezone, timedelta
from typing import TYPE_CHECKING

from jose import jwt, JWTError

from ..config import settings

if TYPE_CHECKING:
    from ..models.user import User

__all__ = ["create_access_token", "decode_access_token", "JWTError"]


def create_access_token(user: "User") -> str:
    payload = {
        "sub": str(user.id),
        "ver": user.token_version,
        "exp": datetime.now(timezone.utc) + timedelta(minutes=settings.JWT_EXPIRY_MINUTES),
        "iat": datetime.now(timezone.utc),
        "type": "access",
    }
    return jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def decode_access_token(token: str) -> dict:
    """Decode and validate a JWT. Raises JWTError if invalid or expired."""
    return jwt.decode(token, settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM])
