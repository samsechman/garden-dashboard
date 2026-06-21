from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from ..database import get_db
from ..dependencies.auth import get_current_user
from ..dependencies.bed import get_user_bed
from ..models.moisture_reading import MoistureReading
from ..models.user import User
from ..schemas.moisture import MoistureCreate, MoistureResponse
from ..sensors import get_sensor

router = APIRouter(tags=["moisture"])


@router.post(
    "/beds/{bed_id}/moisture",
    response_model=MoistureResponse,
    status_code=status.HTTP_201_CREATED,
)
def submit_reading(
    bed_id: int,
    body: MoistureCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> MoistureResponse:
    get_user_bed(bed_id, current_user, db)
    reading = MoistureReading(
        bed_id=bed_id,
        moisture_pct=body.moisture_pct,
        source=get_sensor().source_name,
        read_at=body.read_at or datetime.now(timezone.utc),
    )
    db.add(reading)
    db.commit()
    db.refresh(reading)
    return MoistureResponse.model_validate(reading)


@router.get("/beds/{bed_id}/moisture", response_model=list[MoistureResponse])
def list_readings(
    bed_id: int,
    limit: int = Query(default=50, ge=1, le=500),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[MoistureResponse]:
    get_user_bed(bed_id, current_user, db)
    readings = (
        db.query(MoistureReading)
        .filter(MoistureReading.bed_id == bed_id)
        .order_by(MoistureReading.read_at.desc())
        .limit(limit)
        .all()
    )
    return [MoistureResponse.model_validate(r) for r in readings]


@router.get("/beds/{bed_id}/moisture/latest", response_model=MoistureResponse | None)
def get_latest(
    bed_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> MoistureResponse | None:
    get_user_bed(bed_id, current_user, db)
    reading = (
        db.query(MoistureReading)
        .filter(MoistureReading.bed_id == bed_id)
        .order_by(MoistureReading.read_at.desc())
        .first()
    )
    if reading is None:
        return None
    return MoistureResponse.model_validate(reading)
