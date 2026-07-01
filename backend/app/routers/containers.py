from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from ..canvas_collision import check_canvas_collision, suggest_placement_position
from ..database import get_db
from ..dependencies.auth import get_current_user
from ..dependencies.container import get_user_container
from ..models.container import Container
from ..models.plant import Plant
from ..models.user import User
from ..schemas.container import ContainerCreate, ContainerResponse, ContainerUpdate

router = APIRouter(prefix="/containers", tags=["containers"])


def _container_to_response(c: Container) -> ContainerResponse:
    return ContainerResponse(
        id=c.id,
        name=c.name,
        plant_id=c.plant_id,
        plant_name=c.plant.name if c.plant is not None else None,
        planted_date=c.planted_date,
        shape=c.shape,
        x_inches=c.x_inches,
        y_inches=c.y_inches,
        width_inches=c.width_inches,
        height_inches=c.height_inches,
        notes=c.notes,
        created_at=c.created_at,
    )


@router.post("", response_model=ContainerResponse, status_code=status.HTTP_201_CREATED)
def create_container(
    body: ContainerCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ContainerResponse:
    if body.plant_id is None and body.planted_date is not None:
        raise HTTPException(
            status_code=422,
            detail="Cannot set planted_date without a plant.",
        )

    if body.plant_id is not None:
        plant = db.get(Plant, body.plant_id)
        if plant is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Plant not found.")

    explicit_position = "x_inches" in body.model_fields_set or "y_inches" in body.model_fields_set
    if explicit_position:
        x, y = body.x_inches, body.y_inches
    else:
        x, y = suggest_placement_position(db, current_user.id, body.width_inches, body.height_inches)

    check_canvas_collision(
        db, current_user.id,
        x, y, body.width_inches, body.height_inches, body.shape,
    )

    container = Container(
        user_id=current_user.id,
        name=body.name,
        plant_id=body.plant_id,
        planted_date=body.planted_date,
        shape=body.shape,
        x_inches=x,
        y_inches=y,
        width_inches=body.width_inches,
        height_inches=body.height_inches,
        notes=body.notes,
    )
    db.add(container)
    db.commit()
    db.refresh(container)
    return _container_to_response(container)


@router.get("", response_model=list[ContainerResponse])
def list_containers(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> list[ContainerResponse]:
    containers = (
        db.query(Container)
        .filter(Container.user_id == current_user.id)
        .order_by(Container.id)
        .all()
    )
    return [_container_to_response(c) for c in containers]


@router.put("/{container_id}", response_model=ContainerResponse)
def update_container(
    container_id: int,
    body: ContainerUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> ContainerResponse:
    container = get_user_container(container_id, current_user, db)

    spatial_fields = {"x_inches", "y_inches", "width_inches", "height_inches", "shape"}
    if spatial_fields & body.model_fields_set:
        effective_x = body.x_inches if ("x_inches" in body.model_fields_set and body.x_inches is not None) else container.x_inches
        effective_y = body.y_inches if ("y_inches" in body.model_fields_set and body.y_inches is not None) else container.y_inches
        effective_width = body.width_inches if ("width_inches" in body.model_fields_set and body.width_inches is not None) else container.width_inches
        effective_height = body.height_inches if ("height_inches" in body.model_fields_set and body.height_inches is not None) else container.height_inches
        effective_shape = body.shape if ("shape" in body.model_fields_set and body.shape is not None) else container.shape

        check_canvas_collision(
            db, current_user.id,
            effective_x, effective_y, effective_width, effective_height, effective_shape,
            exclude_container_id=container.id,
        )

    if "name" in body.model_fields_set and body.name is not None:
        container.name = body.name

    if "plant_id" in body.model_fields_set:
        if body.plant_id is not None:
            plant = db.get(Plant, body.plant_id)
            if plant is None:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Plant not found.")
        container.plant_id = body.plant_id

    if "planted_date" in body.model_fields_set:
        container.planted_date = body.planted_date

    if "shape" in body.model_fields_set and body.shape is not None:
        container.shape = body.shape
    if "x_inches" in body.model_fields_set and body.x_inches is not None:
        container.x_inches = body.x_inches
    if "y_inches" in body.model_fields_set and body.y_inches is not None:
        container.y_inches = body.y_inches
    if "width_inches" in body.model_fields_set and body.width_inches is not None:
        container.width_inches = body.width_inches
    if "height_inches" in body.model_fields_set and body.height_inches is not None:
        container.height_inches = body.height_inches
    if "notes" in body.model_fields_set:
        container.notes = body.notes

    if container.plant_id is None and container.planted_date is not None:
        raise HTTPException(
            status_code=422,
            detail="Cannot set planted_date without a plant.",
        )

    db.commit()
    db.refresh(container)
    return _container_to_response(container)


@router.delete("/{container_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_container(
    container_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> None:
    container = get_user_container(container_id, current_user, db)
    db.delete(container)
    db.commit()
