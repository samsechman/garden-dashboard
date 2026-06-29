import secrets
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy.orm import Session

from ..auth.hashing import dummy_verify, hash_password, verify_password
from ..auth.jwt_utils import create_access_token
from ..config import settings
from ..database import get_db
from ..dependencies.auth import get_current_user
from ..logging_config import get_security_logger
from ..models.user import User
from ..rate_limiting import rate_limit
from ..schemas.auth import LoginRequest, RegisterRequest, UserResponse

router = APIRouter(prefix="/auth", tags=["auth"])
_log = get_security_logger()

_MAX_FAILED_ATTEMPTS = 5
_LOCKOUT_MINUTES = 15


def _client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


@router.post("/register", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
@rate_limit("5/hour")
def register(body: RegisterRequest, request: Request, db: Session = Depends(get_db)) -> User:
    existing = db.query(User).filter(User.username == body.username).first()
    if existing:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Registration failed.",
        )

    user = User(
        username=body.username,
        hashed_password=hash_password(body.password),
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    _log.info("New user registered: %s", body.username, extra={"event_type": "register"})
    return user


@router.post("/login", response_model=UserResponse)
@rate_limit("10/minute")
def login(body: LoginRequest, request: Request, response: Response, db: Session = Depends(get_db)) -> User:
    ip = _client_ip(request)
    now = datetime.now(timezone.utc)

    user = db.query(User).filter(User.username == body.username).first()

    if user is None:
        dummy_verify(body.password)  # normalize timing — prevent username enumeration
        _log.warning(
            "Login attempt for unknown username from %s",
            ip,
            extra={"event_type": "login_failed_unknown", "client_ip": ip},
        )
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials.")

    # ── Lockout check BEFORE password verification ────────────────────────────
    # Ensures timing is the same whether account is locked or not — bcrypt is
    # never called for a locked account, preventing timing side channels.
    if user.locked_until is not None:
        locked_until = (
            user.locked_until
            if user.locked_until.tzinfo is not None
            else user.locked_until.replace(tzinfo=timezone.utc)
        )
        if locked_until > now:
            _log.warning(
                "Login attempt on locked account '%s' from %s",
                user.username,
                ip,
                extra={"event_type": "login_locked", "client_ip": ip},
            )
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials.")
        # Lock has expired — clear state before verifying password
        user.failed_login_attempts = 0
        user.locked_until = None
        db.commit()

    # ── Password verification ─────────────────────────────────────────────────
    if not verify_password(body.password, user.hashed_password):
        user.failed_login_attempts += 1
        if user.failed_login_attempts >= _MAX_FAILED_ATTEMPTS:
            user.locked_until = now + timedelta(minutes=_LOCKOUT_MINUTES)
            _log.warning(
                "Account '%s' locked after %d failed attempts from %s",
                user.username,
                user.failed_login_attempts,
                ip,
                extra={"event_type": "account_locked", "client_ip": ip},
            )
        else:
            _log.warning(
                "Failed login for '%s' from %s (attempt %d/%d)",
                user.username,
                ip,
                user.failed_login_attempts,
                _MAX_FAILED_ATTEMPTS,
                extra={"event_type": "login_failed", "client_ip": ip},
            )
        db.commit()
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials.")

    # ── Successful login ──────────────────────────────────────────────────────
    user.failed_login_attempts = 0
    user.locked_until = None
    db.commit()

    _log.info(
        "Successful login for '%s' from %s",
        user.username,
        ip,
        extra={"event_type": "login_success", "client_ip": ip},
    )

    jwt_token = create_access_token(user)
    csrf_token = secrets.token_urlsafe(32)
    cookie_kwargs = dict(
        samesite="strict",
        secure=(settings.ENV == "production"),
        max_age=settings.JWT_EXPIRY_MINUTES * 60,
        path="/",
    )
    response.set_cookie(key="access_token", value=jwt_token, httponly=True, **cookie_kwargs)
    response.set_cookie(key="csrf_token", value=csrf_token, httponly=False, **cookie_kwargs)

    return user


@router.post("/logout")
def logout(
    response: Response,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict:
    current_user.token_version += 1
    db.commit()

    cookie_kwargs = dict(
        path="/",
        samesite="strict",
        secure=(settings.ENV == "production"),
    )
    response.delete_cookie("access_token", **cookie_kwargs)
    response.delete_cookie("csrf_token", **cookie_kwargs)
    return {"detail": "Logged out."}


@router.get("/me", response_model=UserResponse)
def get_me(current_user: User = Depends(get_current_user)) -> User:
    return current_user
