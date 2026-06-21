from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from ..dependencies.auth import get_current_user
from ..database import get_db
from ..models.plant import Plant
from ..models.user import User
from ..schemas.plant import PlantResponse
from ..schemas.settings import VALID_ZONES

router = APIRouter(prefix="/plants", tags=["plants"])

_ZONE_INDEX: dict[str, int] = {z: i for i, z in enumerate(VALID_ZONES)}


def _zone_compatible(plant: Plant, zone: str) -> bool:
    """True if the given zone falls within [plant.zone_min, plant.zone_max]."""
    user_idx = _ZONE_INDEX.get(zone)
    min_idx = _ZONE_INDEX.get(plant.zone_min)
    max_idx = _ZONE_INDEX.get(plant.zone_max)
    if user_idx is None or min_idx is None or max_idx is None:
        return False
    return min_idx <= user_idx <= max_idx


@router.get("", response_model=list[PlantResponse])
def list_plants(
    zone: Optional[str] = Query(
        default=None,
        description="Filter to plants compatible with this USDA zone (e.g. 6a).",
    ),
    db: Session = Depends(get_db),
    _current_user: User = Depends(get_current_user),
) -> list[Plant]:
    if zone is not None and zone not in VALID_ZONES:
        raise HTTPException(status_code=422, detail="Invalid request data.")
    plants: list[Plant] = db.query(Plant).order_by(Plant.name).all()
    if zone is not None:
        plants = [p for p in plants if _zone_compatible(p, zone)]
    return plants


@router.get("/{plant_id}", response_model=PlantResponse)
def get_plant(
    plant_id: int,
    db: Session = Depends(get_db),
    _current_user: User = Depends(get_current_user),
) -> Plant:
    plant = db.get(Plant, plant_id)
    if plant is None:
        raise HTTPException(status_code=404, detail="Plant not found.")
    return plant
