from datetime import date, datetime, timezone
from typing import TYPE_CHECKING, Optional

from sqlalchemy import CheckConstraint, Date, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..database import Base

if TYPE_CHECKING:
    from .bed import Bed
    from .fertilizer_log import FertilizerLog
    from .plant import Plant


class PlantPlacement(Base):
    __tablename__ = "plant_placements"
    __table_args__ = (
        CheckConstraint("shape IN ('rectangle', 'circle')", name="ck_placement_shape"),
        CheckConstraint("width_inches > 0", name="ck_placement_width_positive"),
        CheckConstraint("height_inches > 0", name="ck_placement_height_positive"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    bed_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("beds.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    plant_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("plants.id"),
        nullable=False,
    )
    x_inches: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    y_inches: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    width_inches: Mapped[float] = mapped_column(Float, nullable=False)
    height_inches: Mapped[float] = mapped_column(Float, nullable=False)
    shape: Mapped[str] = mapped_column(String(20), nullable=False, default="rectangle")
    planted_date: Mapped[date] = mapped_column(Date, nullable=False)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True, default=None)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    bed: Mapped["Bed"] = relationship("Bed", back_populates="placements")
    plant: Mapped["Plant"] = relationship("Plant")
    fertilizer_logs: Mapped[list["FertilizerLog"]] = relationship(
        "FertilizerLog",
        back_populates="placement",
        cascade="all, delete-orphan",
    )
