from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from .geometry import shapes_overlap
from .models.bed import Bed
from .models.container import Container


def check_canvas_collision(
    db: Session,
    user_id: int,
    x: float,
    y: float,
    width: float,
    height: float,
    shape: str,
    exclude_bed_id: int | None = None,
    exclude_container_id: int | None = None,
) -> None:
    """Raise 409 if the given bounding shape overlaps any of the user's other
    beds/containers on the whole-garden canvas. No bounds check — the canvas
    is unbounded by design."""
    beds_query = db.query(Bed).filter(Bed.user_id == user_id)
    if exclude_bed_id is not None:
        beds_query = beds_query.filter(Bed.id != exclude_bed_id)
    for bed in beds_query.all():
        if shapes_overlap(
            x, y, width, height, shape,
            bed.x_inches, bed.y_inches, bed.width_inches, bed.height_inches, "rectangle",
        ):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Overlaps with bed '{bed.name}' on the garden canvas.",
            )

    containers_query = db.query(Container).filter(Container.user_id == user_id)
    if exclude_container_id is not None:
        containers_query = containers_query.filter(Container.id != exclude_container_id)
    for container in containers_query.all():
        if shapes_overlap(
            x, y, width, height, shape,
            container.x_inches, container.y_inches, container.width_inches, container.height_inches, container.shape,
        ):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Overlaps with container '{container.name}' on the garden canvas.",
            )


_PLACEMENT_GAP_INCHES = 6.0


def suggest_placement_position(db: Session, user_id: int, width: float, height: float) -> tuple[float, float]:
    """Suggest a free (x, y) for a new bed/container of the given size, placed
    in a single row to the right of every existing bed/container this user
    owns, with a gap between entities. Callers must still verify the result
    with check_canvas_collision — the row-placement heuristic isn't a safe
    guarantee for non-square circle bounding boxes (see shapes_overlap)."""
    beds = db.query(Bed).filter(Bed.user_id == user_id).all()
    containers = db.query(Container).filter(Container.user_id == user_id).all()

    right_edges = [b.x_inches + b.width_inches for b in beds] + [c.x_inches + c.width_inches for c in containers]
    if not right_edges:
        return 0.0, 0.0

    return max(right_edges) + _PLACEMENT_GAP_INCHES, 0.0
