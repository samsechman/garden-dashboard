from datetime import datetime, timezone
from typing import TYPE_CHECKING, Optional

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..database import Base

if TYPE_CHECKING:
    from .moisture_reading import MoistureReading
    from .plant_placement import PlantPlacement
    from .user import User


class Bed(Base):
    __tablename__ = "beds"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    user_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True, default=None)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    user: Mapped["User"] = relationship("User", back_populates="beds")
    placements: Mapped[list["PlantPlacement"]] = relationship(
        "PlantPlacement",
        back_populates="bed",
        cascade="all, delete-orphan",
    )
    moisture_readings: Mapped[list["MoistureReading"]] = relationship(
        "MoistureReading",
        back_populates="bed",
        cascade="all, delete-orphan",
    )
