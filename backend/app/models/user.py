from datetime import datetime, timezone
from typing import TYPE_CHECKING, Optional

from sqlalchemy import Boolean, DateTime, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..database import Base

if TYPE_CHECKING:
    from .bed import Bed
    from .container import Container


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    username: Mapped[str] = mapped_column(String(50), unique=True, index=True, nullable=False)
    hashed_password: Mapped[str] = mapped_column(String(255), nullable=False)
    zone: Mapped[str] = mapped_column(String(10), default="6a", nullable=False)
    location: Mapped[Optional[str]] = mapped_column(String(200), nullable=True, default=None)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    # Incremented on every logout — invalidates all previously issued tokens ("logout everywhere").
    token_version: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    # Encrypted OpenWeatherMap API key — never returned to the frontend.
    # Encrypted at rest with Fernet using FIELD_ENCRYPTION_KEY from .env.
    # Text type: Fernet output for a 32-char key is ~160 chars in base64.
    encrypted_api_key: Mapped[Optional[str]] = mapped_column(Text, nullable=True, default=None)

    # Lockout tracking — both fields are reset on successful login
    failed_login_attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    locked_until: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True, default=None
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    beds: Mapped[list["Bed"]] = relationship(
        "Bed",
        back_populates="user",
        cascade="all, delete-orphan",
    )
    containers: Mapped[list["Container"]] = relationship(
        "Container",
        back_populates="user",
        cascade="all, delete-orphan",
    )
