from datetime import datetime
from typing import Optional

from pydantic import BaseModel

from .garden import PlacementResponse
from .recommendations import BedRecommendations


class MoistureSummary(BaseModel):
    moisture_pct: float
    source: str
    read_at: datetime


class BedSummary(BaseModel):
    id: int
    name: str
    notes: Optional[str]
    created_at: datetime
    placements: list[PlacementResponse]
    moisture: Optional[MoistureSummary]


class DashboardResponse(BaseModel):
    beds: list[BedSummary]
    recommendations: list[BedRecommendations]
    generated_at: datetime
