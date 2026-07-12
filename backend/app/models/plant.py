from sqlalchemy import Boolean, Integer, String, Text, false
from sqlalchemy.orm import Mapped, mapped_column

from ..database import Base


class Plant(Base):
    __tablename__ = "plants"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, index=True)
    name: Mapped[str] = mapped_column(String(100), unique=True, nullable=False, index=True)

    # Watering guidance
    days_between_watering: Mapped[int] = mapped_column(Integer, nullable=False)
    # Soil moisture percentage (0-100) below which watering should be triggered
    moisture_threshold: Mapped[int] = mapped_column(Integer, nullable=False)

    # Fertilizer guidance
    fertilizer_type: Mapped[str] = mapped_column(String(50), nullable=False)
    # 0 when fertilizer_type is "none"
    fertilizer_interval_days: Mapped[int] = mapped_column(Integer, nullable=False)

    # USDA zone compatibility — both are valid VALID_ZONES strings (3a–11b)
    zone_min: Mapped[str] = mapped_column(String(10), nullable=False)
    zone_max: Mapped[str] = mapped_column(String(10), nullable=False)

    # True for plants killed or damaged by frost during the growing season
    # (e.g. tomatoes, peppers); False for cool-season or frost-hardy plants.
    # server_default covers rows added before this column existed via migration.
    frost_sensitive: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=false()
    )

    # True for plants vulnerable to heat stress during hot spells
    # (e.g. lettuce, spinach, peas); False for heat-tolerant plants.
    # server_default covers rows added before this column existed via migration.
    heat_sensitive: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=false()
    )

    notes: Mapped[str] = mapped_column(Text, nullable=False, default="")
