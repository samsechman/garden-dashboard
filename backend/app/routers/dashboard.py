from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from sqlalchemy import and_, func
from sqlalchemy.orm import Session, selectinload

from ..database import get_db
from ..dependencies.auth import get_current_user
from ..models.bed import Bed
from ..models.moisture_reading import MoistureReading
from ..models.plant_placement import PlantPlacement
from ..models.user import User
from ..recommendations.service import (
    _latest_fertilizer_per_placement,
    _latest_moisture_per_bed,
    _recent_rainfall_per_bed,
    _get_forecast,
    compute_recommendations,
)
from ..schemas.dashboard import BedSummary, DashboardResponse, MoistureSummary
from ..schemas.garden import PlacementResponse

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


def _placement_to_response(p: PlantPlacement) -> PlacementResponse:
    return PlacementResponse(
        id=p.id,
        bed_id=p.bed_id,
        plant_id=p.plant_id,
        plant_name=p.plant.name,
        x_inches=p.x_inches,
        y_inches=p.y_inches,
        width_inches=p.width_inches,
        height_inches=p.height_inches,
        shape=p.shape,
        planted_date=p.planted_date,
        notes=p.notes,
        created_at=p.created_at,
    )


@router.get("", response_model=DashboardResponse)
async def get_dashboard(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> DashboardResponse:
    # Single query: all beds + their placements + plant names (no N+1).
    beds = (
        db.query(Bed)
        .filter(Bed.user_id == current_user.id)
        .options(selectinload(Bed.placements).selectinload(PlantPlacement.plant))
        .order_by(Bed.id)
        .all()
    )

    bed_ids = [b.id for b in beds]
    placement_ids = [p.id for b in beds for p in b.placements]

    # Batch queries — O(1) round-trips regardless of bed/placement count.
    moisture_map = _latest_moisture_per_bed(db, bed_ids) if bed_ids else {}
    fert_map = _latest_fertilizer_per_placement(db, placement_ids) if placement_ids else {}
    rainfall_map = _recent_rainfall_per_bed(db, bed_ids) if bed_ids else {}
    forecast = await _get_forecast(current_user)

    recommendations = compute_recommendations(
        beds, moisture_map, fert_map, forecast, current_user, rainfall_map
    )

    bed_summaries = []
    for bed in beds:
        m = moisture_map.get(bed.id)
        bed_summaries.append(
            BedSummary(
                id=bed.id,
                name=bed.name,
                notes=bed.notes,
                created_at=bed.created_at,
                placements=[_placement_to_response(p) for p in bed.placements],
                moisture=MoistureSummary(
                    moisture_pct=m.moisture_pct,
                    source=m.source,
                    read_at=m.read_at,
                ) if m else None,
            )
        )

    return DashboardResponse(
        beds=bed_summaries,
        recommendations=recommendations,
        generated_at=datetime.now(timezone.utc),
    )
