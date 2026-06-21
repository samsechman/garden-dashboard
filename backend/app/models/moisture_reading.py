from datetime import datetime, timezone
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, Float, ForeignKey, Integer, String, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..database import Base

if TYPE_CHECKING:
    from .bed import Bed


class MoistureReading(Base):
    __tablename__ = "moisture_readings"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    bed_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("beds.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    moisture_pct: Mapped[float] = mapped_column(Float, nullable=False)
    # Who produced this reading — "manual" or a sensor identifier (e.g. "mi_flora").
    # server_default covers existing rows if column is added via ALTER TABLE.
    source: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        server_default=text("'manual'"),
    )
    read_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    bed: Mapped["Bed"] = relationship("Bed", back_populates="moisture_readings")
