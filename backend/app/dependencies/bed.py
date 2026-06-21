from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from ..models.bed import Bed
from ..models.user import User


def get_user_bed(bed_id: int, user: User, db: Session) -> Bed:
    """Return the bed if it exists and belongs to user, otherwise raise 404."""
    bed = db.get(Bed, bed_id)
    if bed is None or bed.user_id != user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Bed not found.")
    return bed
