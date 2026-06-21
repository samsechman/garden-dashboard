from datetime import date, datetime, timezone
from typing import TYPE_CHECKING, Optional

from sqlalchemy import Date, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..database import Base

if TYPE_CHECKING:
    from .plant_placement import PlantPlacement


class FertilizerLog(Base):
    __tablename__ = "fertilizer_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    placement_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("plant_placements.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    applied_date: Mapped[date] = mapped_column(Date, nullable=False)
    product_name: Mapped[str] = mapped_column(String(200), nullable=False)
    quantity: Mapped[Optional[float]] = mapped_column(Float, nullable=True, default=None)
    unit: Mapped[Optional[str]] = mapped_column(String(20), nullable=True, default=None)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True, default=None)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    placement: Mapped["PlantPlacement"] = relationship(
        "PlantPlacement", back_populates="fertilizer_logs"
    )
