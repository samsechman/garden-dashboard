from datetime import datetime, timedelta, timezone
from typing import Optional

from pydantic import BaseModel, Field, field_validator


class MoistureCreate(BaseModel):
    moisture_pct: float = Field(..., ge=0.0, le=100.0)
    # If omitted the server uses the current UTC time.
    read_at: Optional[datetime] = None

    @field_validator("read_at")
    @classmethod
    def read_at_not_future(cls, v: Optional[datetime]) -> Optional[datetime]:
        if v is None:
            return v
        # Normalize naive datetimes to UTC so storage and comparisons are consistent.
        aware = v if v.tzinfo is not None else v.replace(tzinfo=timezone.utc)
        if aware > datetime.now(timezone.utc) + timedelta(minutes=5):
            raise ValueError("read_at cannot be in the future.")
        return aware


class MoistureResponse(BaseModel):
    id: int
    bed_id: int
    moisture_pct: float
    source: str
    read_at: datetime
    created_at: datetime

    model_config = {"from_attributes": True}
