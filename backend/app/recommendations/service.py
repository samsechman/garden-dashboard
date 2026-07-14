from datetime import datetime, timedelta, timezone
from datetime import date as date_type

from sqlalchemy import and_, func
from sqlalchemy.orm import Session, selectinload

from ..models.bed import Bed
from ..models.fertilizer_log import FertilizerLog
from ..models.moisture_reading import MoistureReading
from ..models.plant_placement import PlantPlacement
from ..models.rainfall_log import RainfallLog
from ..models.user import User
from ..schemas.recommendations import (
    BedRecommendations,
    PlacementRecommendations,
    RecommendationsResponse,
)
from ..schemas.weather import ForecastDay
from ..weather import get_weather_for_user
from .engine import RAINFALL_LOOKBACK_DAYS, generate_recommendations


def compute_recommendations(
    beds: list[Bed],
    moisture_map: dict[int, MoistureReading],
    fert_map: dict[int, FertilizerLog],
    forecast: list[ForecastDay],
    user: User,
    rainfall_map: dict[int, float],
) -> list[BedRecommendations]:
    """Build per-bed recommendations from pre-loaded data (no DB calls)."""
    today = date_type.today()
    bed_results = []
    for bed in beds:
        latest_moisture = moisture_map.get(bed.id)
        recent_rainfall = rainfall_map.get(bed.id, 0.0)
        placement_recs = []
        for placement in bed.placements:
            plant = placement.plant
            last_fert = fert_map.get(placement.id)
            recs = generate_recommendations(
                plant=plant,
                user_zone=user.zone,
                latest_moisture=latest_moisture,
                last_fertilizer=last_fert,
                forecast=forecast,
                today=today,
                recent_rainfall_in=recent_rainfall,
            )
            placement_recs.append(
                PlacementRecommendations(
                    placement_id=placement.id,
                    bed_id=bed.id,
                    plant_id=plant.id,
                    plant_name=plant.name,
                    recommendations=recs,
                )
            )
        bed_results.append(
            BedRecommendations(
                bed_id=bed.id,
                bed_name=bed.name,
                placements=placement_recs,
            )
        )
    return bed_results


async def get_recommendations_for_user(
    user: User, db: Session
) -> RecommendationsResponse:
    beds = (
        db.query(Bed)
        .filter(Bed.user_id == user.id)
        .options(selectinload(Bed.placements).selectinload(PlantPlacement.plant))
        .order_by(Bed.id)
        .all()
    )

    if not beds:
        return RecommendationsResponse(
            beds=[], generated_at=datetime.now(timezone.utc)
        )

    bed_ids = [b.id for b in beds]
    moisture_map = _latest_moisture_per_bed(db, bed_ids)
    rainfall_map = _recent_rainfall_per_bed(db, bed_ids)

    placement_ids = [p.id for b in beds for p in b.placements]
    fert_map = _latest_fertilizer_per_placement(db, placement_ids) if placement_ids else {}

    forecast = await _get_forecast(user)

    return RecommendationsResponse(
        beds=compute_recommendations(beds, moisture_map, fert_map, forecast, user, rainfall_map),
        generated_at=datetime.now(timezone.utc),
    )


def _latest_moisture_per_bed(
    db: Session, bed_ids: list[int]
) -> dict[int, MoistureReading]:
    if not bed_ids:
        return {}
    subq = (
        db.query(
            MoistureReading.bed_id,
            func.max(MoistureReading.read_at).label("max_at"),
        )
        .filter(MoistureReading.bed_id.in_(bed_ids))
        .group_by(MoistureReading.bed_id)
        .subquery()
    )
    readings = (
        db.query(MoistureReading)
        .join(
            subq,
            and_(
                MoistureReading.bed_id == subq.c.bed_id,
                MoistureReading.read_at == subq.c.max_at,
            ),
        )
        .all()
    )
    return {r.bed_id: r for r in readings}


def _recent_rainfall_per_bed(
    db: Session, bed_ids: list[int]
) -> dict[int, float]:
    """Sum logged rainfall (inches) per bed within the engine's lookback window."""
    if not bed_ids:
        return {}
    cutoff = datetime.now(timezone.utc) - timedelta(days=RAINFALL_LOOKBACK_DAYS)
    rows = (
        db.query(
            RainfallLog.bed_id,
            func.sum(RainfallLog.rainfall_in).label("total_in"),
        )
        .filter(RainfallLog.bed_id.in_(bed_ids))
        .filter(RainfallLog.logged_at >= cutoff)
        .group_by(RainfallLog.bed_id)
        .all()
    )
    return {bed_id: total_in for bed_id, total_in in rows}


def _latest_fertilizer_per_placement(
    db: Session, placement_ids: list[int]
) -> dict[int, FertilizerLog]:
    if not placement_ids:
        return {}
    subq = (
        db.query(
            FertilizerLog.placement_id,
            func.max(FertilizerLog.applied_date).label("max_date"),
        )
        .filter(FertilizerLog.placement_id.in_(placement_ids))
        .group_by(FertilizerLog.placement_id)
        .subquery()
    )
    logs = (
        db.query(FertilizerLog)
        .join(
            subq,
            and_(
                FertilizerLog.placement_id == subq.c.placement_id,
                FertilizerLog.applied_date == subq.c.max_date,
            ),
        )
        .all()
    )
    return {log.placement_id: log for log in logs}


async def _get_forecast(user: User) -> list[ForecastDay]:
    try:
        weather = await get_weather_for_user(user)
        if weather.available:
            return weather.forecast
    except Exception:
        pass
    return []
