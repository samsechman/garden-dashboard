from datetime import datetime, timezone
from typing import TYPE_CHECKING, Optional

from sqlalchemy import CheckConstraint, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..database import Base

if TYPE_CHECKING:
    from .moisture_reading import MoistureReading
    from .plant_placement import PlantPlacement
    from .rainfall_log import RainfallLog
    from .user import User


class Bed(Base):
    __tablename__ = "beds"
    __table_args__ = (
        CheckConstraint("width_inches > 0", name="ck_bed_width_positive"),
        CheckConstraint("height_inches > 0", name="ck_bed_height_positive"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    user_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    width_inches: Mapped[float] = mapped_column(Float, nullable=False)
    height_inches: Mapped[float] = mapped_column(Float, nullable=False)
    x_inches: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    y_inches: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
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
    rainfall_logs: Mapped[list["RainfallLog"]] = relationship(
        "RainfallLog",
        back_populates="bed",
        cascade="all, delete-orphan",
    )
