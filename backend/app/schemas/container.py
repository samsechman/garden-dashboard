from datetime import date, datetime
from typing import Optional

from pydantic import BaseModel, Field, field_validator


class ContainerCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    plant_id: Optional[int] = Field(default=None, gt=0)
    planted_date: Optional[date] = None
    shape: str = Field(default="rectangle")
    x_inches: float = Field(default=0.0, ge=0)
    y_inches: float = Field(default=0.0, ge=0)
    width_inches: float = Field(..., gt=0)
    height_inches: float = Field(..., gt=0)
    notes: Optional[str] = Field(default=None, max_length=2000)

    @field_validator("name")
    @classmethod
    def strip_name(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Name cannot be blank.")
        return v

    @field_validator("shape")
    @classmethod
    def validate_shape(cls, v: str) -> str:
        if v not in ("rectangle", "circle"):
            raise ValueError('shape must be "rectangle" or "circle".')
        return v


class ContainerUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=200)
    plant_id: Optional[int] = Field(default=None, gt=0)
    planted_date: Optional[date] = None
    shape: Optional[str] = Field(default=None)
    x_inches: Optional[float] = Field(default=None, ge=0)
    y_inches: Optional[float] = Field(default=None, ge=0)
    width_inches: Optional[float] = Field(default=None, gt=0)
    height_inches: Optional[float] = Field(default=None, gt=0)
    notes: Optional[str] = Field(default=None, max_length=2000)

    @field_validator("name")
    @classmethod
    def strip_name(cls, v: str | None) -> str | None:
        if v is None:
            return v
        v = v.strip()
        if not v:
            raise ValueError("Name cannot be blank.")
        return v

    @field_validator("shape")
    @classmethod
    def validate_shape(cls, v: str | None) -> str | None:
        if v is None:
            return v
        if v not in ("rectangle", "circle"):
            raise ValueError('shape must be "rectangle" or "circle".')
        return v


class ContainerResponse(BaseModel):
    id: int
    name: str
    plant_id: Optional[int]
    plant_name: Optional[str]
    planted_date: Optional[date]
    shape: str
    x_inches: float
    y_inches: float
    width_inches: float
    height_inches: float
    notes: Optional[str]
    created_at: datetime

    model_config = {"from_attributes": True}
