"""
Tests for the Container model — data-layer only (no routes or schemas yet).

Covers:
- Container: creation, persists to DB, defaults (shape, x/y, created_at, notes=None)
- plant_id nullable: empty/unplanted containers are allowed
- planted_date nullable: only meaningful when a plant is set
- Cascade delete: deleting a User cascades to all their Containers
- Relationship navigation: container.user, container.plant, user.containers
- CHECK constraints: invalid shape, non-positive width_inches, non-positive height_inches
- FK enforcement: non-existent user_id raises IntegrityError
"""
from datetime import date, datetime, timezone

import pytest
from sqlalchemy import create_engine, event
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base
from app.models.container import Container
from app.models.plant import Plant
from app.models.user import User
from app.seed.plants import seed_plants

_TEST_ENGINE = create_engine(
    "sqlite:///:memory:",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)


@event.listens_for(_TEST_ENGINE, "connect")
def _enable_fk(dbapi_conn, _):
    dbapi_conn.execute("PRAGMA foreign_keys=ON")


_Session = sessionmaker(autocommit=False, autoflush=False, bind=_TEST_ENGINE)


@pytest.fixture(autouse=True)
def _fresh_db():
    Base.metadata.create_all(bind=_TEST_ENGINE)
    db = _Session()
    try:
        seed_plants(db)
    finally:
        db.close()
    yield
    Base.metadata.drop_all(bind=_TEST_ENGINE)


# ── Helpers ───────────────────────────────────────────────────────────────────

def _make_user(db, username: str = "alice") -> User:
    u = User(username=username, hashed_password="hashed", zone="6a", is_active=True)
    db.add(u)
    db.flush()
    return u


def _first_plant(db) -> Plant:
    return db.query(Plant).first()


def _make_container(
    db,
    user: User,
    *,
    name: str = "Terra Cotta Pot",
    width_inches: float = 12.0,
    height_inches: float = 12.0,
    **kwargs,
) -> Container:
    c = Container(
        user_id=user.id,
        name=name,
        width_inches=width_inches,
        height_inches=height_inches,
        **kwargs,
    )
    db.add(c)
    db.flush()
    return c


# ── Creation and defaults ─────────────────────────────────────────────────────

class TestContainerCreation:
    def test_create_container_persists(self):
        db = _Session()
        try:
            u = _make_user(db)
            c = _make_container(db, u)
            db.commit()
            fetched = db.get(Container, c.id)
            assert fetched is not None
            assert fetched.name == "Terra Cotta Pot"
            assert fetched.user_id == u.id
        finally:
            db.close()

    def test_shape_defaults_to_rectangle(self):
        db = _Session()
        try:
            u = _make_user(db)
            c = _make_container(db, u)
            db.commit()
            db.expire(c)
            assert db.get(Container, c.id).shape == "rectangle"
        finally:
            db.close()

    def test_x_y_default_to_zero(self):
        db = _Session()
        try:
            u = _make_user(db)
            c = _make_container(db, u)
            db.commit()
            db.expire(c)
            fetched = db.get(Container, c.id)
            assert fetched.x_inches == 0.0
            assert fetched.y_inches == 0.0
        finally:
            db.close()

    def test_created_at_auto(self):
        db = _Session()
        try:
            u = _make_user(db)
            c = _make_container(db, u)
            db.commit()
            assert c.created_at is not None
            assert isinstance(c.created_at, datetime)
        finally:
            db.close()

    def test_notes_default_none(self):
        db = _Session()
        try:
            u = _make_user(db)
            c = _make_container(db, u)
            db.commit()
            assert c.notes is None
        finally:
            db.close()

    def test_notes_stored_when_provided(self):
        db = _Session()
        try:
            u = _make_user(db)
            c = _make_container(db, u, notes="Overwintered rosemary.")
            db.commit()
            db.expire(c)
            assert db.get(Container, c.id).notes == "Overwintered rosemary."
        finally:
            db.close()

    def test_circle_shape_stored(self):
        db = _Session()
        try:
            u = _make_user(db)
            c = _make_container(db, u, shape="circle", width_inches=14.0, height_inches=14.0)
            db.commit()
            db.expire(c)
            assert db.get(Container, c.id).shape == "circle"
        finally:
            db.close()


# ── Nullable plant_id / planted_date ─────────────────────────────────────────

class TestNullablePlant:
    def test_container_without_plant_allowed(self):
        db = _Session()
        try:
            u = _make_user(db)
            c = _make_container(db, u)
            db.commit()
            db.expire(c)
            fetched = db.get(Container, c.id)
            assert fetched.plant_id is None
            assert fetched.plant is None
        finally:
            db.close()

    def test_planted_date_nullable(self):
        db = _Session()
        try:
            u = _make_user(db)
            c = _make_container(db, u)
            db.commit()
            db.expire(c)
            assert db.get(Container, c.id).planted_date is None
        finally:
            db.close()

    def test_container_with_plant_and_date(self):
        db = _Session()
        try:
            u = _make_user(db)
            plant = _first_plant(db)
            c = _make_container(
                db, u,
                plant_id=plant.id,
                planted_date=date(2026, 5, 1),
            )
            db.commit()
            db.expire(c)
            fetched = db.get(Container, c.id)
            assert fetched.plant_id == plant.id
            assert fetched.planted_date == date(2026, 5, 1)
        finally:
            db.close()


# ── CHECK constraint enforcement ──────────────────────────────────────────────

class TestCheckConstraints:
    def test_invalid_shape_rejected(self):
        db = _Session()
        try:
            u = _make_user(db)
            db.add(Container(
                user_id=u.id,
                name="Bad Shape",
                shape="triangle",
                width_inches=10.0,
                height_inches=10.0,
            ))
            with pytest.raises(IntegrityError):
                db.flush()
        finally:
            db.rollback()
            db.close()

    def test_zero_width_rejected(self):
        db = _Session()
        try:
            u = _make_user(db)
            db.add(Container(
                user_id=u.id,
                name="Zero Width",
                shape="rectangle",
                width_inches=0.0,
                height_inches=10.0,
            ))
            with pytest.raises(IntegrityError):
                db.flush()
        finally:
            db.rollback()
            db.close()

    def test_negative_width_rejected(self):
        db = _Session()
        try:
            u = _make_user(db)
            db.add(Container(
                user_id=u.id,
                name="Negative Width",
                shape="rectangle",
                width_inches=-5.0,
                height_inches=10.0,
            ))
            with pytest.raises(IntegrityError):
                db.flush()
        finally:
            db.rollback()
            db.close()

    def test_zero_height_rejected(self):
        db = _Session()
        try:
            u = _make_user(db)
            db.add(Container(
                user_id=u.id,
                name="Zero Height",
                shape="rectangle",
                width_inches=10.0,
                height_inches=0.0,
            ))
            with pytest.raises(IntegrityError):
                db.flush()
        finally:
            db.rollback()
            db.close()

    def test_negative_height_rejected(self):
        db = _Session()
        try:
            u = _make_user(db)
            db.add(Container(
                user_id=u.id,
                name="Negative Height",
                shape="rectangle",
                width_inches=10.0,
                height_inches=-1.0,
            ))
            with pytest.raises(IntegrityError):
                db.flush()
        finally:
            db.rollback()
            db.close()


# ── FK enforcement ────────────────────────────────────────────────────────────

class TestFKEnforcement:
    def test_invalid_user_id_rejected(self):
        db = _Session()
        try:
            db.add(Container(
                user_id=99999,
                name="Ghost Container",
                shape="rectangle",
                width_inches=10.0,
                height_inches=10.0,
            ))
            with pytest.raises(IntegrityError):
                db.flush()
        finally:
            db.rollback()
            db.close()


# ── Cascade deletes ───────────────────────────────────────────────────────────

class TestCascades:
    def test_delete_user_cascades_to_containers(self):
        db = _Session()
        try:
            u = _make_user(db)
            _make_container(db, u, name="Pot A")
            _make_container(db, u, name="Pot B")
            db.commit()
            user_id = u.id
            assert db.query(Container).filter(Container.user_id == user_id).count() == 2
            db.delete(u)
            db.commit()
            assert db.query(Container).filter(Container.user_id == user_id).count() == 0
        finally:
            db.close()

    def test_containers_isolated_between_users(self):
        db = _Session()
        try:
            alice = _make_user(db, "alice")
            bob = _make_user(db, "bob")
            _make_container(db, alice, name="Alice Pot")
            _make_container(db, bob, name="Bob Pot 1")
            _make_container(db, bob, name="Bob Pot 2")
            db.commit()
            bob_id = bob.id
            db.delete(bob)
            db.commit()
            assert db.query(Container).filter(Container.user_id == alice.id).count() == 1
            assert db.query(Container).filter(Container.user_id == bob_id).count() == 0
        finally:
            db.close()


# ── Relationship navigation ───────────────────────────────────────────────────

class TestRelationships:
    def test_container_user_relationship(self):
        db = _Session()
        try:
            u = _make_user(db)
            c = _make_container(db, u)
            db.commit()
            db.expire_all()
            fetched = db.get(Container, c.id)
            assert fetched.user.username == "alice"
        finally:
            db.close()

    def test_user_containers_relationship(self):
        db = _Session()
        try:
            u = _make_user(db)
            _make_container(db, u, name="Pot 1")
            _make_container(db, u, name="Pot 2")
            _make_container(db, u, name="Pot 3")
            db.commit()
            db.expire_all()
            fetched_user = db.get(User, u.id)
            assert len(fetched_user.containers) == 3
        finally:
            db.close()

    def test_container_plant_relationship(self):
        db = _Session()
        try:
            u = _make_user(db)
            plant = db.query(Plant).filter(Plant.name == "Tomatoes").one()
            c = _make_container(db, u, plant_id=plant.id, planted_date=date(2026, 5, 10))
            db.commit()
            db.expire_all()
            fetched = db.get(Container, c.id)
            assert fetched.plant.name == "Tomatoes"
        finally:
            db.close()
