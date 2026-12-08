from datetime import datetime, timezone, timedelta
from typing import TYPE_CHECKING

import jwt
from jwt import PyJWTError as JWTError
from jwt.exceptions import InvalidIssuedAtError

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
    """Decode and validate a JWT. Raises JWTError if invalid or expired.

    The accepted algorithm is fixed by configuration: an HMAC algorithm only
    (JWT_ALGORITHM: HS256 by default, HS384 or HS512 allowed, validated at
    startup); the token's own header can never select it. exp, sub and ver are required: a token
    without exp would never expire, and get_current_user needs sub and ver.
    """
    payload = jwt.decode(
        token,
        settings.JWT_SECRET_KEY,
        algorithms=[settings.JWT_ALGORITHM],
        options={"require": ["exp", "sub", "ver"], "verify_iat": False},
    )
    # PyJWT's iat check also rejects an iat in the future; python-jose only
    # required iat to be numeric. Keep the old rule so a clock that steps
    # backwards (the Pi has no RTC) does not log users out.
    if "iat" in payload:
        try:
            int(payload["iat"])
        except (TypeError, ValueError, OverflowError):
            raise InvalidIssuedAtError("Issued At claim (iat) must be an integer.") from None
    return payload
