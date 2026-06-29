from datetime import date, datetime
from typing import Optional

from pydantic import BaseModel, Field, field_validator


class BedCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    notes: Optional[str] = Field(default=None, max_length=2000)
    width_inches: float = Field(..., gt=0)
    height_inches: float = Field(..., gt=0)
    x_inches: float = Field(default=0.0, ge=0)
    y_inches: float = Field(default=0.0, ge=0)

    @field_validator("name")
    @classmethod
    def strip_name(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Name cannot be blank.")
        return v


class BedUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=200)
    notes: Optional[str] = Field(default=None, max_length=2000)
    width_inches: Optional[float] = Field(default=None, gt=0)
    height_inches: Optional[float] = Field(default=None, gt=0)
    x_inches: Optional[float] = Field(default=None, ge=0)
    y_inches: Optional[float] = Field(default=None, ge=0)

    @field_validator("name")
    @classmethod
    def strip_name(cls, v: str | None) -> str | None:
        if v is None:
            return v
        v = v.strip()
        if not v:
            raise ValueError("Name cannot be blank.")
        return v


class BedResponse(BaseModel):
    id: int
    name: str
    notes: Optional[str]
    width_inches: float
    height_inches: float
    x_inches: float
    y_inches: float
    created_at: datetime

    model_config = {"from_attributes": True}


class PlacementCreate(BaseModel):
    plant_id: int = Field(..., gt=0)
    x_inches: float = Field(default=0.0, ge=0)
    y_inches: float = Field(default=0.0, ge=0)
    width_inches: float = Field(..., gt=0)
    height_inches: float = Field(..., gt=0)
    shape: str = Field(default="rectangle")
    planted_date: date
    notes: Optional[str] = Field(default=None, max_length=2000)

    @field_validator("shape")
    @classmethod
    def validate_shape(cls, v: str) -> str:
        if v not in ("rectangle", "circle"):
            raise ValueError('shape must be "rectangle" or "circle".')
        return v


class PlacementUpdate(BaseModel):
    plant_id: Optional[int] = Field(default=None, gt=0)
    x_inches: Optional[float] = Field(default=None, ge=0)
    y_inches: Optional[float] = Field(default=None, ge=0)
    width_inches: Optional[float] = Field(default=None, gt=0)
    height_inches: Optional[float] = Field(default=None, gt=0)
    shape: Optional[str] = Field(default=None)
    planted_date: Optional[date] = None
    notes: Optional[str] = Field(default=None, max_length=2000)

    @field_validator("shape")
    @classmethod
    def validate_shape(cls, v: str | None) -> str | None:
        if v is None:
            return v
        if v not in ("rectangle", "circle"):
            raise ValueError('shape must be "rectangle" or "circle".')
        return v


class PlacementResponse(BaseModel):
    id: int
    bed_id: int
    plant_id: int
    plant_name: str
    x_inches: float
    y_inches: float
    width_inches: float
    height_inches: float
    shape: str
    planted_date: date
    notes: Optional[str]
    created_at: datetime
