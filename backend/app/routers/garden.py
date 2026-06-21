import logging

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from ..database import get_db
from ..dependencies.auth import get_current_user
from ..dependencies.bed import get_user_bed
from ..models.bed import Bed
from ..models.plant import Plant
from ..models.plant_placement import PlantPlacement
from ..models.user import User
from ..schemas.garden import (
    BedCreate,
    BedResponse,
    BedUpdate,
    PlacementCreate,
    PlacementResponse,
    PlacementUpdate,
)

router = APIRouter(prefix="/beds", tags=["garden"])
logger = logging.getLogger("garden")


def _placement_to_response(p: PlantPlacement) -> PlacementResponse:
    # PlacementResponse includes plant_name, which is a relationship join rather than
    # a direct column — model_validate(orm_obj) can't populate it, so we map manually.
    return PlacementResponse(
        id=p.id,
        bed_id=p.bed_id,
        plant_id=p.plant_id,
        plant_name=p.plant.name,
        grid_row=p.grid_row,
        grid_col=p.grid_col,
        planted_date=p.planted_date,
        notes=p.notes,
        created_at=p.created_at,
    )


# ── Beds ──────────────────────────────────────────────────────────────────────

@router.post("", response_model=BedResponse, status_code=status.HTTP_201_CREATED)
def create_bed(
    body: BedCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> BedResponse:
    bed = Bed(user_id=current_user.id, name=body.name, notes=body.notes)
    db.add(bed)
    db.commit()
    db.refresh(bed)
    return BedResponse.model_validate(bed)


@router.get("", response_model=list[BedResponse])
def list_beds(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[BedResponse]:
    beds = (
        db.query(Bed)
        .filter(Bed.user_id == current_user.id)
        .order_by(Bed.id)
        .all()
    )
    return [BedResponse.model_validate(b) for b in beds]


@router.put("/{bed_id}", response_model=BedResponse)
def update_bed(
    bed_id: int,
    body: BedUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> BedResponse:
    bed = get_user_bed(bed_id, current_user, db)
    # Use model_fields_set to distinguish "not provided" from "explicitly set to null"
    if "name" in body.model_fields_set and body.name is not None:
        bed.name = body.name
    if "notes" in body.model_fields_set:
        bed.notes = body.notes
    db.commit()
    db.refresh(bed)
    return BedResponse.model_validate(bed)


@router.delete("/{bed_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_bed(
    bed_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> None:
    bed = get_user_bed(bed_id, current_user, db)
    db.delete(bed)
    db.commit()


# ── Placements ────────────────────────────────────────────────────────────────

@router.post(
    "/{bed_id}/placements",
    response_model=PlacementResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_placement(
    bed_id: int,
    body: PlacementCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> PlacementResponse:
    bed = get_user_bed(bed_id, current_user, db)

    plant = db.get(Plant, body.plant_id)
    if plant is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Plant not found.")

    placement = PlantPlacement(
        bed_id=bed.id,
        plant_id=body.plant_id,
        grid_row=body.grid_row,
        grid_col=body.grid_col,
        planted_date=body.planted_date,
        notes=body.notes,
    )
    db.add(placement)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Grid position already occupied.")
    db.refresh(placement)
    return _placement_to_response(placement)


@router.get("/{bed_id}/placements", response_model=list[PlacementResponse])
def list_placements(
    bed_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[PlacementResponse]:
    get_user_bed(bed_id, current_user, db)
    placements = (
        db.query(PlantPlacement)
        .filter(PlantPlacement.bed_id == bed_id)
        .order_by(PlantPlacement.id)
        .all()
    )
    return [_placement_to_response(p) for p in placements]


@router.put("/{bed_id}/placements/{placement_id}", response_model=PlacementResponse)
def update_placement(
    bed_id: int,
    placement_id: int,
    body: PlacementUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> PlacementResponse:
    get_user_bed(bed_id, current_user, db)

    placement = db.get(PlantPlacement, placement_id)
    if placement is None or placement.bed_id != bed_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Placement not found.")

    if "plant_id" in body.model_fields_set and body.plant_id is not None:
        plant = db.get(Plant, body.plant_id)
        if plant is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Plant not found.")
        placement.plant_id = body.plant_id

    if "grid_row" in body.model_fields_set and body.grid_row is not None:
        placement.grid_row = body.grid_row
    if "grid_col" in body.model_fields_set and body.grid_col is not None:
        placement.grid_col = body.grid_col
    if "planted_date" in body.model_fields_set and body.planted_date is not None:
        placement.planted_date = body.planted_date
    if "notes" in body.model_fields_set:
        placement.notes = body.notes

    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Grid position already occupied.")

    db.refresh(placement)
    return _placement_to_response(placement)


@router.delete("/{bed_id}/placements/{placement_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_placement(
    bed_id: int,
    placement_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> None:
    get_user_bed(bed_id, current_user, db)

    placement = db.get(PlantPlacement, placement_id)
    if placement is None or placement.bed_id != bed_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Placement not found.")

    db.delete(placement)
    db.commit()
