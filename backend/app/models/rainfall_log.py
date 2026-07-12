from datetime import datetime, timezone
from typing import TYPE_CHECKING

from sqlalchemy import DateTime, Float, ForeignKey, Integer, String, text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..database import Base

if TYPE_CHECKING:
    from .bed import Bed


class RainfallLog(Base):
    __tablename__ = "rainfall_logs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    bed_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("beds.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    rainfall_in: Mapped[float] = mapped_column(Float, nullable=False)
    # Who produced this log — "manual" or a weather source identifier (e.g. "owm").
    # server_default covers existing rows if column is added via ALTER TABLE.
    source: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        server_default=text("'manual'"),
    )
    logged_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    bed: Mapped["Bed"] = relationship("Bed", back_populates="rainfall_logs")
