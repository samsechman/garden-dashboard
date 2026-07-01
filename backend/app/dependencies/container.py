from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from ..models.container import Container
from ..models.user import User


def get_user_container(container_id: int, user: User, db: Session) -> Container:
    """Return the container if it exists and belongs to user, otherwise raise 404."""
    container = db.get(Container, container_id)
    if container is None or container.user_id != user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Container not found.")
    return container
