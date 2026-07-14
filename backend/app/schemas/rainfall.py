from datetime import datetime, timedelta, timezone
from typing import Optional

from pydantic import BaseModel, Field, field_validator


class RainfallLogCreate(BaseModel):
    rainfall_in: float = Field(..., ge=0.0)
    # If omitted the server uses the current UTC time.
    logged_at: Optional[datetime] = None

    @field_validator("logged_at")
    @classmethod
    def logged_at_not_future(cls, v: Optional[datetime]) -> Optional[datetime]:
        if v is None:
            return v
        # Normalize naive datetimes to UTC so storage and comparisons are consistent.
        aware = v if v.tzinfo is not None else v.replace(tzinfo=timezone.utc)
        if aware > datetime.now(timezone.utc) + timedelta(minutes=5):
            raise ValueError("logged_at cannot be in the future.")
        return aware


class RainfallLogResponse(BaseModel):
    id: int
    bed_id: int
    rainfall_in: float
    source: str
    logged_at: datetime
    created_at: datetime

    model_config = {"from_attributes": True}
