import logging

from fastapi import Depends, HTTPException, Request, status
from jose import JWTError
from sqlalchemy.orm import Session

from ..auth.jwt_utils import decode_access_token
from ..database import get_db
from ..models.user import User

logger = logging.getLogger("garden.security")


def get_current_user(
    request: Request,
    db: Session = Depends(get_db),
) -> User:
    token = request.cookies.get("access_token")
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated.",
        )

    try:
        payload = decode_access_token(token)
        user_id = int(payload["sub"])
        token_version = int(payload["ver"])
    except (JWTError, KeyError, ValueError):
        logger.warning(
            "Invalid JWT presented",
            extra={"event_type": "invalid_token"},
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token.",
        )

    user = db.query(User).filter(User.id == user_id).first()
    if user is None or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token.",
        )

    if user.token_version != token_version:
        logger.warning(
            "Stale token version presented (token logged out / superseded)",
            extra={"event_type": "stale_token_version"},
        )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token.",
        )

    return user
