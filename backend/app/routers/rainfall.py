from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from ..database import get_db
from ..dependencies.auth import get_current_user
from ..dependencies.bed import get_user_bed
from ..models.rainfall_log import RainfallLog
from ..models.user import User
from ..schemas.rainfall import RainfallLogCreate, RainfallLogResponse

router = APIRouter(tags=["rainfall"])


@router.post(
    "/beds/{bed_id}/rainfall",
    response_model=RainfallLogResponse,
    status_code=status.HTTP_201_CREATED,
)
def submit_log(
    bed_id: int,
    body: RainfallLogCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> RainfallLogResponse:
    get_user_bed(bed_id, current_user, db)
    log = RainfallLog(
        bed_id=bed_id,
        rainfall_in=body.rainfall_in,
        source="manual",
        logged_at=body.logged_at or datetime.now(timezone.utc),
    )
    db.add(log)
    db.commit()
    db.refresh(log)
    return RainfallLogResponse.model_validate(log)


@router.get("/beds/{bed_id}/rainfall", response_model=list[RainfallLogResponse])
def list_logs(
    bed_id: int,
    limit: int = Query(default=50, ge=1, le=500),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[RainfallLogResponse]:
    get_user_bed(bed_id, current_user, db)
    logs = (
        db.query(RainfallLog)
        .filter(RainfallLog.bed_id == bed_id)
        .order_by(RainfallLog.logged_at.desc())
        .limit(limit)
        .all()
    )
    return [RainfallLogResponse.model_validate(log) for log in logs]
