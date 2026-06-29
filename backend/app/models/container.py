from datetime import date, datetime, timezone
from typing import TYPE_CHECKING, Optional

from sqlalchemy import CheckConstraint, Date, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from ..database import Base

if TYPE_CHECKING:
    from .plant import Plant
    from .user import User


class Container(Base):
    __tablename__ = "containers"
    __table_args__ = (
        CheckConstraint("shape IN ('rectangle', 'circle')", name="ck_container_shape"),
        CheckConstraint("width_inches > 0", name="ck_container_width_positive"),
        CheckConstraint("height_inches > 0", name="ck_container_height_positive"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    user_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    plant_id: Mapped[Optional[int]] = mapped_column(
        Integer,
        ForeignKey("plants.id"),
        nullable=True,
    )
    planted_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    shape: Mapped[str] = mapped_column(String(20), nullable=False, default="rectangle")
    x_inches: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    y_inches: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    width_inches: Mapped[float] = mapped_column(Float, nullable=False)
    height_inches: Mapped[float] = mapped_column(Float, nullable=False)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True, default=None)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )

    user: Mapped["User"] = relationship("User", back_populates="containers")
    plant: Mapped[Optional["Plant"]] = relationship("Plant")
