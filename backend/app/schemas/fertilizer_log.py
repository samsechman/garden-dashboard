from datetime import date, datetime
from typing import Optional

from pydantic import BaseModel, ConfigDict, Field, field_validator


class FertilizerLogCreate(BaseModel):
    applied_date: date
    product_name: str = Field(min_length=1, max_length=200)
    quantity: Optional[float] = Field(default=None, gt=0)
    unit: Optional[str] = Field(default=None, max_length=20)
    notes: Optional[str] = Field(default=None, max_length=1000)

    @field_validator("product_name")
    @classmethod
    def strip_product_name(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("product_name must not be blank.")
        return v

    @field_validator("unit")
    @classmethod
    def strip_unit(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        v = v.strip()
        return v or None


class FertilizerLogResponse(BaseModel):
    id: int
    placement_id: int
    applied_date: date
    product_name: str
    quantity: Optional[float]
    unit: Optional[str]
    notes: Optional[str]
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)
