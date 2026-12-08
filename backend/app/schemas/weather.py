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
    heat_risk: bool
    precip_mm: float = 0.0  # forecast precipitation in mm (0.0 when none forecast)
    pop: float = 0.0        # probability of precipitation, 0.0–1.0, from OWM


class WeatherResponse(BaseModel):
    available: bool
    # "no_key" | "no_location" | "api_error" | None (success)
    reason: Optional[str] = None
    location_name: Optional[str] = None  # resolved display name from OWM geocoding
    zone: Optional[str] = None  # the user's USDA zone the thresholds were derived from, e.g. "6a"
    current: Optional[CurrentConditions] = None
    forecast: list[ForecastDay] = []
    frost_alert: bool = False
    frost_threshold_f: float = 32.0
    heat_alert: bool = False
    heat_threshold_f: float = 90.0
    cached_at: Optional[datetime] = None
