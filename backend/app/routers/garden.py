import logging

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from ..canvas_collision import check_canvas_collision, suggest_placement_position
from ..database import get_db
from ..dependencies.auth import get_current_user
from ..dependencies.bed import get_user_bed
from ..geometry import fits_within_bounds, shapes_overlap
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
        x_inches=p.x_inches,
        y_inches=p.y_inches,
        width_inches=p.width_inches,
        height_inches=p.height_inches,
        shape=p.shape,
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
    explicit_position = "x_inches" in body.model_fields_set or "y_inches" in body.model_fields_set
    if explicit_position:
        x, y = body.x_inches, body.y_inches
    else:
        x, y = suggest_placement_position(db, current_user.id, body.width_inches, body.height_inches)

    check_canvas_collision(
        db, current_user.id,
        x, y, body.width_inches, body.height_inches, "rectangle",
    )

    bed = Bed(
        user_id=current_user.id,
        name=body.name,
        notes=body.notes,
        width_inches=body.width_inches,
        height_inches=body.height_inches,
        x_inches=x,
        y_inches=y,
    )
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

    spatial_fields = {"x_inches", "y_inches", "width_inches", "height_inches"}
    if spatial_fields & body.model_fields_set:
        effective_x = body.x_inches if ("x_inches" in body.model_fields_set and body.x_inches is not None) else bed.x_inches
        effective_y = body.y_inches if ("y_inches" in body.model_fields_set and body.y_inches is not None) else bed.y_inches
        effective_width = body.width_inches if ("width_inches" in body.model_fields_set and body.width_inches is not None) else bed.width_inches
        effective_height = body.height_inches if ("height_inches" in body.model_fields_set and body.height_inches is not None) else bed.height_inches

        check_canvas_collision(
            db, current_user.id,
            effective_x, effective_y, effective_width, effective_height, "rectangle",
            exclude_bed_id=bed.id,
        )

    # Use model_fields_set to distinguish "not provided" from "explicitly set to null"
    if "name" in body.model_fields_set and body.name is not None:
        bed.name = body.name
    if "notes" in body.model_fields_set:
        bed.notes = body.notes
    if "width_inches" in body.model_fields_set and body.width_inches is not None:
        bed.width_inches = body.width_inches
    if "height_inches" in body.model_fields_set and body.height_inches is not None:
        bed.height_inches = body.height_inches
    if "x_inches" in body.model_fields_set and body.x_inches is not None:
        bed.x_inches = body.x_inches
    if "y_inches" in body.model_fields_set and body.y_inches is not None:
        bed.y_inches = body.y_inches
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

    if not fits_within_bounds(
        body.x_inches, body.y_inches, body.width_inches, body.height_inches,
        bed.width_inches, bed.height_inches,
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Placement extends outside the bed's boundaries.",
        )

    existing = db.query(PlantPlacement).filter(PlantPlacement.bed_id == bed.id).all()
    for other in existing:
        if shapes_overlap(
            body.x_inches, body.y_inches, body.width_inches, body.height_inches, body.shape,
            other.x_inches, other.y_inches, other.width_inches, other.height_inches, other.shape,
        ):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Placement overlaps with an existing plant in this bed.",
            )

    placement = PlantPlacement(
        bed_id=bed.id,
        plant_id=body.plant_id,
        x_inches=body.x_inches,
        y_inches=body.y_inches,
        width_inches=body.width_inches,
        height_inches=body.height_inches,
        shape=body.shape,
        planted_date=body.planted_date,
        notes=body.notes,
    )
    db.add(placement)
    db.commit()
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
    bed = get_user_bed(bed_id, current_user, db)

    placement = db.get(PlantPlacement, placement_id)
    if placement is None or placement.bed_id != bed_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Placement not found.")

    if "plant_id" in body.model_fields_set and body.plant_id is not None:
        plant = db.get(Plant, body.plant_id)
        if plant is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Plant not found.")
        placement.plant_id = body.plant_id

    spatial_fields = {"x_inches", "y_inches", "width_inches", "height_inches", "shape"}
    changing_position = bool(spatial_fields & body.model_fields_set)

    if changing_position:
        effective_x = body.x_inches if ("x_inches" in body.model_fields_set and body.x_inches is not None) else placement.x_inches
        effective_y = body.y_inches if ("y_inches" in body.model_fields_set and body.y_inches is not None) else placement.y_inches
        effective_width = body.width_inches if ("width_inches" in body.model_fields_set and body.width_inches is not None) else placement.width_inches
        effective_height = body.height_inches if ("height_inches" in body.model_fields_set and body.height_inches is not None) else placement.height_inches
        effective_shape = body.shape if ("shape" in body.model_fields_set and body.shape is not None) else placement.shape

        if not fits_within_bounds(
            effective_x, effective_y, effective_width, effective_height,
            bed.width_inches, bed.height_inches,
        ):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Placement extends outside the bed's boundaries.",
            )

        others = (
            db.query(PlantPlacement)
            .filter(PlantPlacement.bed_id == bed_id, PlantPlacement.id != placement_id)
            .all()
        )
        for other in others:
            if shapes_overlap(
                effective_x, effective_y, effective_width, effective_height, effective_shape,
                other.x_inches, other.y_inches, other.width_inches, other.height_inches, other.shape,
            ):
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Placement overlaps with an existing plant in this bed.",
                )

    if "x_inches" in body.model_fields_set and body.x_inches is not None:
        placement.x_inches = body.x_inches
    if "y_inches" in body.model_fields_set and body.y_inches is not None:
        placement.y_inches = body.y_inches
    if "width_inches" in body.model_fields_set and body.width_inches is not None:
        placement.width_inches = body.width_inches
    if "height_inches" in body.model_fields_set and body.height_inches is not None:
        placement.height_inches = body.height_inches
    if "shape" in body.model_fields_set and body.shape is not None:
        placement.shape = body.shape
    if "planted_date" in body.model_fields_set and body.planted_date is not None:
        placement.planted_date = body.planted_date
    if "notes" in body.model_fields_set:
        placement.notes = body.notes

    db.commit()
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
