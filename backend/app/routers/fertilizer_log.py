from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from ..database import get_db
from ..dependencies.auth import get_current_user
from ..dependencies.bed import get_user_bed
from ..models.fertilizer_log import FertilizerLog
from ..models.plant_placement import PlantPlacement
from ..models.user import User
from ..schemas.fertilizer_log import FertilizerLogCreate, FertilizerLogResponse

router = APIRouter(prefix="/beds", tags=["fertilizer-logs"])


def _get_placement(
    bed_id: int,
    placement_id: int,
    user: User,
    db: Session,
) -> PlantPlacement:
    bed = get_user_bed(bed_id, user, db)
    placement = db.get(PlantPlacement, placement_id)
    if placement is None or placement.bed_id != bed.id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Plant placement not found.",
        )
    return placement


@router.post(
    "/{bed_id}/placements/{placement_id}/fertilizer-logs",
    response_model=FertilizerLogResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_fertilizer_log(
    bed_id: int,
    placement_id: int,
    body: FertilizerLogCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> FertilizerLog:
    placement = _get_placement(bed_id, placement_id, current_user, db)
    log = FertilizerLog(
        placement_id=placement.id,
        applied_date=body.applied_date,
        product_name=body.product_name,
        quantity=body.quantity,
        unit=body.unit,
        notes=body.notes,
    )
    db.add(log)
    db.commit()
    db.refresh(log)
    return log


@router.get(
    "/{bed_id}/placements/{placement_id}/fertilizer-logs",
    response_model=list[FertilizerLogResponse],
)
def list_fertilizer_logs(
    bed_id: int,
    placement_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[FertilizerLog]:
    _get_placement(bed_id, placement_id, current_user, db)
    return (
        db.query(FertilizerLog)
        .filter(FertilizerLog.placement_id == placement_id)
        .order_by(FertilizerLog.applied_date.desc(), FertilizerLog.created_at.desc())
        .all()
    )


@router.delete(
    "/{bed_id}/placements/{placement_id}/fertilizer-logs/{log_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_fertilizer_log(
    bed_id: int,
    placement_id: int,
    log_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    _get_placement(bed_id, placement_id, current_user, db)
    log = db.get(FertilizerLog, log_id)
    if log is None or log.placement_id != placement_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Fertilizer log not found.",
        )
    db.delete(log)
    db.commit()
