from datetime import date, datetime, timezone
from typing import TYPE_CHECKING, Optional

from sqlalchemy import Date, DateTime, ForeignKey, Integer, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..database import Base

if TYPE_CHECKING:
    from .bed import Bed
    from .fertilizer_log import FertilizerLog
    from .plant import Plant


class PlantPlacement(Base):
    __tablename__ = "plant_placements"
    __table_args__ = (
        # Two plants cannot occupy the same grid cell in the same bed.
        UniqueConstraint("bed_id", "grid_row", "grid_col", name="uq_placement_position"),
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
    grid_row: Mapped[int] = mapped_column(Integer, nullable=False)
    grid_col: Mapped[int] = mapped_column(Integer, nullable=False)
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
