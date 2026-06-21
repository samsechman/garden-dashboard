from datetime import date, datetime
from typing import Optional

from pydantic import BaseModel, Field, field_validator


class BedCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    notes: Optional[str] = Field(default=None, max_length=2000)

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
    created_at: datetime

    model_config = {"from_attributes": True}


class PlacementCreate(BaseModel):
    plant_id: int = Field(..., gt=0)
    grid_row: int = Field(..., ge=0, le=999)
    grid_col: int = Field(..., ge=0, le=999)
    planted_date: date
    notes: Optional[str] = Field(default=None, max_length=2000)


class PlacementUpdate(BaseModel):
    plant_id: Optional[int] = Field(default=None, gt=0)
    grid_row: Optional[int] = Field(default=None, ge=0, le=999)
    grid_col: Optional[int] = Field(default=None, ge=0, le=999)
    planted_date: Optional[date] = None
    notes: Optional[str] = Field(default=None, max_length=2000)


class PlacementResponse(BaseModel):
    id: int
    bed_id: int
    plant_id: int
    plant_name: str
    grid_row: int
    grid_col: int
    planted_date: date
    notes: Optional[str]
    created_at: datetime
