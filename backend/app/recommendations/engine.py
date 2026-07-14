"""
Rule-based recommendation engine.

All functions are pure: they take data as arguments and return
Recommendation lists. No DB access, no HTTP, no side effects.
"""
from datetime import date
from typing import Optional

from ..models.fertilizer_log import FertilizerLog
from ..models.moisture_reading import MoistureReading
from ..models.plant import Plant
from ..schemas.recommendations import Recommendation
from ..schemas.settings import VALID_ZONES
from ..schemas.weather import ForecastDay

_ZONE_INDEX: dict[str, int] = {z: i for i, z in enumerate(VALID_ZONES)}

# AUTHOR-DEFINED: lookback window (days) for actual logged rainfall and the
# suppression threshold (inches) above which it holds off watering, same as
# the forecast-precip thresholds below — reasonable starting values, not
# sourced from an authority, tunable later. Exported so the service layer can
# query the same window instead of hardcoding it.
RAINFALL_LOOKBACK_DAYS = 2
RAINFALL_SUPPRESSION_THRESHOLD_IN = 0.25


def _is_rain(description: str) -> bool:
    lower = description.lower()
    return any(kw in lower for kw in ("rain", "drizzle", "shower", "thunderstorm"))


def _zone_compatible(plant: Plant, user_zone: str) -> bool:
    user_idx = _ZONE_INDEX.get(user_zone)
    min_idx = _ZONE_INDEX.get(plant.zone_min)
    max_idx = _ZONE_INDEX.get(plant.zone_max)
    if user_idx is None or min_idx is None or max_idx is None:
        return False
    return min_idx <= user_idx <= max_idx


# ── Individual rule functions ─────────────────────────────────────────────────

def watering_recs(
    plant: Plant,
    latest_moisture: Optional[MoistureReading],
    forecast: list[ForecastDay],
    recent_rainfall_in: float,
) -> list[Recommendation]:
    if latest_moisture is None:
        moisture_low = True
    else:
        moisture_low = latest_moisture.moisture_pct < plant.moisture_threshold

    if not moisture_low:
        return []

    # Treat a day as "rain expected" if the description mentions rain OR the
    # precipitation data indicates it — OWM responses vary in which signal is
    # more reliable, so any of the three counts.
    # AUTHOR-DEFINED thresholds: 1.0 mm of precip and 0.5 probability-of-precip;
    # reasonable starting values, not sourced from an authority, tunable later.
    rain_days = [
        d
        for d in forecast[:2]
        if _is_rain(d.description) or d.precip_mm > 1.0 or d.pop >= 0.5
    ]

    # Actual logged rainfall takes priority over the forecast when both apply —
    # it's a fact rather than a prediction, and only one hold-off rec should
    # ever be returned.
    if recent_rainfall_in > RAINFALL_SUPPRESSION_THRESHOLD_IN:
        if latest_moisture is None:
            msg = (
                f"No moisture reading for {plant.name}, but {recent_rainfall_in:.2f}\" "
                f"of rain has been logged in the last {RAINFALL_LOOKBACK_DAYS} days. "
                f"Watering is on hold because of it — reassess afterward."
            )
        else:
            msg = (
                f"{plant.name} moisture is at {latest_moisture.moisture_pct:.0f}% "
                f"(threshold {plant.moisture_threshold}%), but {recent_rainfall_in:.2f}\" "
                f"of rain has been logged in the last {RAINFALL_LOOKBACK_DAYS} days. "
                f"Watering is on hold because of it — reassess afterward."
            )
        return [Recommendation(kind="no_water_rain", message=msg, priority="low")]

    if rain_days:
        if latest_moisture is None:
            msg = (
                f"No moisture reading for {plant.name}, but rain is forecast on "
                f"{rain_days[0].date}. Hold off on watering and reassess afterward."
            )
        else:
            msg = (
                f"{plant.name} moisture is at {latest_moisture.moisture_pct:.0f}% "
                f"(threshold {plant.moisture_threshold}%), but rain is forecast on "
                f"{rain_days[0].date}. Hold off and reassess afterward."
            )
        return [Recommendation(kind="no_water_rain", message=msg, priority="low")]

    if latest_moisture is None:
        msg = f"No moisture reading for {plant.name}. Consider watering."
    else:
        msg = (
            f"{plant.name} moisture is at {latest_moisture.moisture_pct:.0f}% — "
            f"below the {plant.moisture_threshold}% threshold. Water now."
        )
    return [Recommendation(kind="water", message=msg, priority="high")]


def frost_recs(
    plant: Plant,
    forecast: list[ForecastDay],
) -> list[Recommendation]:
    if not plant.frost_sensitive:
        return []

    frost_days = [d for d in forecast[:3] if d.frost_risk]
    if not frost_days:
        return []

    earliest = frost_days[0]
    msg = (
        f"Frost risk forecast on {earliest.date} "
        f"(low of {earliest.min_f:.0f}°F). "
        f"Cover or move {plant.name} to protect from frost damage."
    )
    return [Recommendation(kind="cover_frost", message=msg, priority="high")]


def heat_recs(
    plant: Plant,
    forecast: list[ForecastDay],
) -> list[Recommendation]:
    if not plant.heat_sensitive:
        return []

    heat_days = [d for d in forecast[:3] if d.heat_risk]
    if not heat_days:
        return []

    earliest = heat_days[0]
    msg = (
        f"Heat stress risk forecast on {earliest.date} "
        f"(high of {earliest.max_f:.0f}°F). "
        f"Shade or water {plant.name} to protect from heat stress."
    )
    return [Recommendation(kind="heat_stress", message=msg, priority="high")]


def fertilizer_recs(
    plant: Plant,
    last_fertilizer: Optional[FertilizerLog],
    today: date,
) -> list[Recommendation]:
    if plant.fertilizer_type == "none" or plant.fertilizer_interval_days == 0:
        return []

    if last_fertilizer is None:
        msg = (
            f"{plant.name} has no fertilizer history. "
            f"Apply {plant.fertilizer_type} fertilizer "
            f"(recommended every {plant.fertilizer_interval_days} days)."
        )
        return [Recommendation(kind="fertilize", message=msg, priority="medium")]

    days_since = (today - last_fertilizer.applied_date).days
    if days_since >= plant.fertilizer_interval_days:
        msg = (
            f"{plant.name} fertilizer is due — last applied {last_fertilizer.applied_date} "
            f"({days_since} day{'s' if days_since != 1 else ''} ago, "
            f"interval: {plant.fertilizer_interval_days} days). "
            f"Apply {plant.fertilizer_type} fertilizer."
        )
        return [Recommendation(kind="fertilize", message=msg, priority="medium")]

    return []


def zone_recs(plant: Plant, user_zone: str) -> list[Recommendation]:
    if _zone_compatible(plant, user_zone):
        return []

    msg = (
        f"{plant.name} is recommended for zones {plant.zone_min}–{plant.zone_max}. "
        f"Your zone ({user_zone}) is outside this range — "
        f"this plant may not thrive year-round in your climate."
    )
    return [Recommendation(kind="zone_warning", message=msg, priority="low")]


# ── Top-level combiner ────────────────────────────────────────────────────────

def generate_recommendations(
    plant: Plant,
    user_zone: str,
    latest_moisture: Optional[MoistureReading],
    last_fertilizer: Optional[FertilizerLog],
    forecast: list[ForecastDay],
    today: date,
    recent_rainfall_in: float,
) -> list[Recommendation]:
    recs: list[Recommendation] = []
    recs.extend(watering_recs(plant, latest_moisture, forecast, recent_rainfall_in))
    recs.extend(frost_recs(plant, forecast))
    recs.extend(heat_recs(plant, forecast))
    recs.extend(fertilizer_recs(plant, last_fertilizer, today))
    recs.extend(zone_recs(plant, user_zone))
    return recs
