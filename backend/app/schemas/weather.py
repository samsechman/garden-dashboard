from datetime import datetime
from typing import Optional

from pydantic import BaseModel


class CurrentConditions(BaseModel):
    temp_f: float
    feels_like_f: float
    humidity: int
    description: str
    icon: str  # OWM icon code, e.g. "01d"


class ForecastDay(BaseModel):
    date: str       # ISO date, e.g. "2026-06-20"
    min_f: float
    max_f: float
    description: str
    icon: str
    frost_risk: bool


class WeatherResponse(BaseModel):
    available: bool
    # "no_key" | "no_location" | "api_error" | None (success)
    reason: Optional[str] = None
    location_name: Optional[str] = None  # resolved display name from OWM geocoding
    current: Optional[CurrentConditions] = None
    forecast: list[ForecastDay] = []
    frost_alert: bool = False
    frost_threshold_f: float = 32.0
    cached_at: Optional[datetime] = None
