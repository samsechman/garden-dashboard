from datetime import datetime
from typing import Literal

from pydantic import BaseModel


class Recommendation(BaseModel):
    kind: Literal["water", "no_water_rain", "cover_frost", "heat_stress", "fertilize", "zone_warning"]
    message: str
    priority: Literal["high", "medium", "low"]


class PlacementRecommendations(BaseModel):
    placement_id: int
    bed_id: int
    plant_id: int
    plant_name: str
    recommendations: list[Recommendation]


class BedRecommendations(BaseModel):
    bed_id: int
    bed_name: str
    placements: list[PlacementRecommendations]


class RecommendationsResponse(BaseModel):
    beds: list[BedRecommendations]
    generated_at: datetime
