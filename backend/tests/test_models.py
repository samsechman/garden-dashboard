"""
Tests for Step 6 — Database Models.

Covers:
- Bed: creation, required fields, created_at default, multiple beds per user,
  CHECK constraints on width_inches and height_inches
- PlantPlacement: creation, position stored in inches, planted_date is a date not datetime,
  CHECK constraints on shape/width/height
- MoistureReading: creation, moisture_pct stored as float, read_at required
- FertilizerLog: creation, nullable quantity/unit/notes, applied_date is a date
- Cascade deletes:
    deleting a User cascades to Beds
    deleting a Bed cascades to PlantPlacements and MoistureReadings
    deleting a PlantPlacement cascades to FertilizerLogs
- Relationship navigation:
    bed.user, bed.placements, bed.moisture_readings
    placement.bed, placement.plant, placement.fertilizer_logs
    log.placement, reading.bed
- FK enforcement: inserting with a non-existent FK raises an IntegrityError
"""
from datetime import date, datetime, timezone

import pytest
from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base
from app.models.bed import Bed
from app.models.fertilizer_log import FertilizerLog
from app.models.moisture_reading import MoistureReading
from app.models.plant import Plant
from app.models.plant_placement import PlantPlacement
from app.models.user import User
from app.seed.plants import seed_plants

_TEST_ENGINE = create_engine(
    "sqlite:///:memory:",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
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
    u = User(
        username=username,
        hashed_password="hashed",
        zone="6a",
        is_active=True,
    )
    db.add(u)
    db.flush()
    return u


def _make_bed(
    db,
    user: User,
    name: str = "Raised Bed 1",
    width_inches: float = 48.0,
    height_inches: float = 48.0,
) -> Bed:
    b = Bed(user_id=user.id, name=name, width_inches=width_inches, height_inches=height_inches)
    db.add(b)
    db.flush()
    return b


def _first_plant(db) -> Plant:
    return db.query(Plant).first()


def _make_placement(
    db,
    bed: Bed,
    plant: Plant,
    x_inches: float = 0.0,
    y_inches: float = 0.0,
    width_inches: float = 12.0,
    height_inches: float = 12.0,
    shape: str = "rectangle",
) -> PlantPlacement:
    p = PlantPlacement(
        bed_id=bed.id,
        plant_id=plant.id,
        x_inches=x_inches,
        y_inches=y_inches,
        width_inches=width_inches,
        height_inches=height_inches,
        shape=shape,
        planted_date=date(2026, 5, 1),
    )
    db.add(p)
    db.flush()
    return p


def _make_reading(db, bed: Bed, pct: float = 42.5) -> MoistureReading:
    r = MoistureReading(
        bed_id=bed.id,
        moisture_pct=pct,
        read_at=datetime.now(timezone.utc),
    )
    db.add(r)
    db.flush()
    return r


def _make_log(db, placement: PlantPlacement) -> FertilizerLog:
    log = FertilizerLog(
        placement_id=placement.id,
        applied_date=date(2026, 5, 15),
        product_name="Fish Emulsion 5-1-1",
        quantity=30.0,
        unit="ml",
        notes="Diluted 1:10 in water.",
    )
    db.add(log)
    db.flush()
    return log


# ── Bed tests ─────────────────────────────────────────────────────────────────

class TestBed:
    def test_create_bed_persists(self):
        db = _Session()
        try:
            u = _make_user(db)
            b = _make_bed(db, u)
            db.commit()
            fetched = db.get(Bed, b.id)
            assert fetched is not None
            assert fetched.name == "Raised Bed 1"
            assert fetched.user_id == u.id
        finally:
            db.close()

    def test_bed_created_at_auto(self):
        db = _Session()
        try:
            u = _make_user(db)
            b = _make_bed(db, u)
            db.commit()
            assert b.created_at is not None
            assert isinstance(b.created_at, datetime)
        finally:
            db.close()

    def test_bed_notes_nullable(self):
        db = _Session()
        try:
            u = _make_user(db)
            b = _make_bed(db, u)
            db.commit()
            assert b.notes is None
        finally:
            db.close()

    def test_bed_notes_stored(self):
        db = _Session()
        try:
            u = _make_user(db)
            b = Bed(user_id=u.id, name="Herb Garden", width_inches=24.0, height_inches=36.0, notes="North-facing wall.")
            db.add(b)
            db.commit()
            assert db.get(Bed, b.id).notes == "North-facing wall."
        finally:
            db.close()

    def test_multiple_beds_per_user(self):
        db = _Session()
        try:
            u = _make_user(db)
            _make_bed(db, u, "Bed A")
            _make_bed(db, u, "Bed B")
            _make_bed(db, u, "Bed C")
            db.commit()
            assert db.query(Bed).filter(Bed.user_id == u.id).count() == 3
        finally:
            db.close()

    def test_bed_name_required(self):
        db = _Session()
        try:
            u = _make_user(db)
            db.add(Bed(user_id=u.id, width_inches=48.0, height_inches=48.0))  # missing name
            with pytest.raises(IntegrityError):
                db.flush()
        finally:
            db.rollback()
            db.close()

    def test_bed_user_id_fk_enforced(self):
        db = _Session()
        try:
            db.add(Bed(user_id=99999, name="Ghost Bed", width_inches=48.0, height_inches=48.0))
            with pytest.raises(IntegrityError):
                db.flush()
        finally:
            db.rollback()
            db.close()

    def test_bed_width_must_be_positive(self):
        db = _Session()
        try:
            u = _make_user(db)
            db.add(Bed(user_id=u.id, name="Zero Width", width_inches=0.0, height_inches=48.0))
            with pytest.raises(IntegrityError):
                db.flush()
        finally:
            db.rollback()
            db.close()

    def test_bed_height_must_be_positive(self):
        db = _Session()
        try:
            u = _make_user(db)
            db.add(Bed(user_id=u.id, name="Zero Height", width_inches=48.0, height_inches=0.0))
            with pytest.raises(IntegrityError):
                db.flush()
        finally:
            db.rollback()
            db.close()


# ── PlantPlacement tests ──────────────────────────────────────────────────────

class TestPlantPlacement:
    def test_create_placement_persists(self):
        db = _Session()
        try:
            u = _make_user(db)
            b = _make_bed(db, u)
            plant = _first_plant(db)
            p = _make_placement(db, b, plant)
            db.commit()
            fetched = db.get(PlantPlacement, p.id)
            assert fetched.bed_id == b.id
            assert fetched.plant_id == plant.id
        finally:
            db.close()

    def test_placement_stores_position(self):
        db = _Session()
        try:
            u = _make_user(db)
            b = _make_bed(db, u)
            plant = _first_plant(db)
            p = _make_placement(db, b, plant, x_inches=3.5, y_inches=7.0, width_inches=10.0, height_inches=8.0)
            db.commit()
            db.expire(p)
            fetched = db.get(PlantPlacement, p.id)
            assert fetched.x_inches == 3.5
            assert fetched.y_inches == 7.0
            assert fetched.width_inches == 10.0
            assert fetched.height_inches == 8.0
        finally:
            db.close()

    def test_planted_date_is_date_not_datetime(self):
        db = _Session()
        try:
            u = _make_user(db)
            b = _make_bed(db, u)
            p = _make_placement(db, b, _first_plant(db))
            db.commit()
            db.expire(p)
            fetched = db.get(PlantPlacement, p.id)
            assert isinstance(fetched.planted_date, date)
            assert not isinstance(fetched.planted_date, datetime)
        finally:
            db.close()

    def test_placement_notes_nullable(self):
        db = _Session()
        try:
            u = _make_user(db)
            b = _make_bed(db, u)
            p = _make_placement(db, b, _first_plant(db))
            db.commit()
            assert p.notes is None
        finally:
            db.close()

    def test_placement_bed_fk_enforced(self):
        db = _Session()
        try:
            plant = _first_plant(db)
            db.add(PlantPlacement(
                bed_id=99999, plant_id=plant.id,
                x_inches=0.0, y_inches=0.0,
                width_inches=12.0, height_inches=12.0,
                shape="rectangle",
                planted_date=date(2026, 5, 1),
            ))
            with pytest.raises(IntegrityError):
                db.flush()
        finally:
            db.rollback()
            db.close()

    def test_placement_plant_fk_enforced(self):
        db = _Session()
        try:
            u = _make_user(db)
            b = _make_bed(db, u)
            db.add(PlantPlacement(
                bed_id=b.id, plant_id=99999,
                x_inches=0.0, y_inches=0.0,
                width_inches=12.0, height_inches=12.0,
                shape="rectangle",
                planted_date=date(2026, 5, 1),
            ))
            with pytest.raises(IntegrityError):
                db.flush()
        finally:
            db.rollback()
            db.close()

    def test_placement_invalid_shape_rejected(self):
        db = _Session()
        try:
            u = _make_user(db)
            b = _make_bed(db, u)
            db.add(PlantPlacement(
                bed_id=b.id, plant_id=_first_plant(db).id,
                x_inches=0.0, y_inches=0.0,
                width_inches=12.0, height_inches=12.0,
                shape="triangle",
                planted_date=date(2026, 5, 1),
            ))
            with pytest.raises(IntegrityError):
                db.flush()
        finally:
            db.rollback()
            db.close()

    def test_placement_width_must_be_positive(self):
        db = _Session()
        try:
            u = _make_user(db)
            b = _make_bed(db, u)
            db.add(PlantPlacement(
                bed_id=b.id, plant_id=_first_plant(db).id,
                x_inches=0.0, y_inches=0.0,
                width_inches=0.0, height_inches=12.0,
                shape="rectangle",
                planted_date=date(2026, 5, 1),
            ))
            with pytest.raises(IntegrityError):
                db.flush()
        finally:
            db.rollback()
            db.close()

    def test_placement_height_must_be_positive(self):
        db = _Session()
        try:
            u = _make_user(db)
            b = _make_bed(db, u)
            db.add(PlantPlacement(
                bed_id=b.id, plant_id=_first_plant(db).id,
                x_inches=0.0, y_inches=0.0,
                width_inches=12.0, height_inches=0.0,
                shape="rectangle",
                planted_date=date(2026, 5, 1),
            ))
            with pytest.raises(IntegrityError):
                db.flush()
        finally:
            db.rollback()
            db.close()


# ── MoistureReading tests ─────────────────────────────────────────────────────

class TestMoistureReading:
    def test_create_reading_persists(self):
        db = _Session()
        try:
            u = _make_user(db)
            b = _make_bed(db, u)
            r = _make_reading(db, b, pct=55.3)
            db.commit()
            fetched = db.get(MoistureReading, r.id)
            assert fetched.bed_id == b.id
            assert abs(fetched.moisture_pct - 55.3) < 0.01
        finally:
            db.close()

    def test_moisture_pct_stored_as_float(self):
        db = _Session()
        try:
            u = _make_user(db)
            b = _make_bed(db, u)
            r = _make_reading(db, b, pct=33.7)
            db.commit()
            db.expire(r)
            assert isinstance(db.get(MoistureReading, r.id).moisture_pct, float)
        finally:
            db.close()

    def test_read_at_stored(self):
        db = _Session()
        try:
            u = _make_user(db)
            b = _make_bed(db, u)
            ts = datetime(2026, 6, 1, 12, 0, 0, tzinfo=timezone.utc)
            r = MoistureReading(bed_id=b.id, moisture_pct=48.0, read_at=ts)
            db.add(r)
            db.commit()
            db.expire(r)
            assert db.get(MoistureReading, r.id).read_at is not None
        finally:
            db.close()

    def test_multiple_readings_per_bed(self):
        db = _Session()
        try:
            u = _make_user(db)
            b = _make_bed(db, u)
            for pct in [10.0, 30.0, 50.0, 70.0]:
                _make_reading(db, b, pct=pct)
            db.commit()
            assert db.query(MoistureReading).filter(MoistureReading.bed_id == b.id).count() == 4
        finally:
            db.close()

    def test_reading_bed_fk_enforced(self):
        db = _Session()
        try:
            db.add(MoistureReading(
                bed_id=99999,
                moisture_pct=50.0,
                read_at=datetime.now(timezone.utc),
            ))
            with pytest.raises(IntegrityError):
                db.flush()
        finally:
            db.rollback()
            db.close()


# ── FertilizerLog tests ───────────────────────────────────────────────────────

class TestFertilizerLog:
    def test_create_log_persists(self):
        db = _Session()
        try:
            u = _make_user(db)
            b = _make_bed(db, u)
            p = _make_placement(db, b, _first_plant(db))
            log = _make_log(db, p)
            db.commit()
            fetched = db.get(FertilizerLog, log.id)
            assert fetched.placement_id == p.id
            assert fetched.product_name == "Fish Emulsion 5-1-1"
        finally:
            db.close()

    def test_applied_date_is_date_not_datetime(self):
        db = _Session()
        try:
            u = _make_user(db)
            b = _make_bed(db, u)
            p = _make_placement(db, b, _first_plant(db))
            log = _make_log(db, p)
            db.commit()
            db.expire(log)
            fetched = db.get(FertilizerLog, log.id)
            assert isinstance(fetched.applied_date, date)
            assert not isinstance(fetched.applied_date, datetime)
        finally:
            db.close()

    def test_quantity_and_unit_stored(self):
        db = _Session()
        try:
            u = _make_user(db)
            b = _make_bed(db, u)
            p = _make_placement(db, b, _first_plant(db))
            log = _make_log(db, p)
            db.commit()
            fetched = db.get(FertilizerLog, log.id)
            assert abs(fetched.quantity - 30.0) < 0.01
            assert fetched.unit == "ml"
        finally:
            db.close()

    def test_quantity_nullable(self):
        db = _Session()
        try:
            u = _make_user(db)
            b = _make_bed(db, u)
            p = _make_placement(db, b, _first_plant(db))
            log = FertilizerLog(
                placement_id=p.id,
                applied_date=date(2026, 5, 15),
                product_name="Compost",
            )
            db.add(log)
            db.commit()
            assert log.quantity is None
            assert log.unit is None
        finally:
            db.close()

    def test_notes_nullable(self):
        db = _Session()
        try:
            u = _make_user(db)
            b = _make_bed(db, u)
            p = _make_placement(db, b, _first_plant(db))
            log = FertilizerLog(
                placement_id=p.id,
                applied_date=date(2026, 5, 15),
                product_name="Blood Meal",
            )
            db.add(log)
            db.commit()
            assert log.notes is None
        finally:
            db.close()

    def test_log_placement_fk_enforced(self):
        db = _Session()
        try:
            db.add(FertilizerLog(
                placement_id=99999,
                applied_date=date(2026, 5, 15),
                product_name="Test",
            ))
            with pytest.raises(IntegrityError):
                db.flush()
        finally:
            db.rollback()
            db.close()


# ── Cascade delete tests ──────────────────────────────────────────────────────

class TestCascades:
    def test_delete_bed_cascades_to_placements(self):
        db = _Session()
        try:
            u = _make_user(db)
            b = _make_bed(db, u)
            _make_placement(db, b, _first_plant(db))
            _make_placement(db, b, _first_plant(db))
            db.commit()
            assert db.query(PlantPlacement).filter(PlantPlacement.bed_id == b.id).count() == 2
            db.delete(b)
            db.commit()
            assert db.query(PlantPlacement).filter(PlantPlacement.bed_id == b.id).count() == 0
        finally:
            db.close()

    def test_delete_bed_cascades_to_moisture_readings(self):
        db = _Session()
        try:
            u = _make_user(db)
            b = _make_bed(db, u)
            _make_reading(db, b, 40.0)
            _make_reading(db, b, 60.0)
            db.commit()
            assert db.query(MoistureReading).filter(MoistureReading.bed_id == b.id).count() == 2
            db.delete(b)
            db.commit()
            assert db.query(MoistureReading).filter(MoistureReading.bed_id == b.id).count() == 0
        finally:
            db.close()

    def test_delete_placement_cascades_to_fertilizer_logs(self):
        db = _Session()
        try:
            u = _make_user(db)
            b = _make_bed(db, u)
            p = _make_placement(db, b, _first_plant(db))
            _make_log(db, p)
            _make_log(db, p)
            db.commit()
            log_count_before = db.query(FertilizerLog).filter(
                FertilizerLog.placement_id == p.id
            ).count()
            assert log_count_before == 2
            db.delete(p)
            db.commit()
            assert db.query(FertilizerLog).filter(
                FertilizerLog.placement_id == p.id
            ).count() == 0
        finally:
            db.close()

    def test_delete_user_cascades_to_beds(self):
        db = _Session()
        try:
            u = _make_user(db)
            _make_bed(db, u, "Bed 1")
            _make_bed(db, u, "Bed 2")
            db.commit()
            user_id = u.id
            db.delete(u)
            db.commit()
            assert db.query(Bed).filter(Bed.user_id == user_id).count() == 0
        finally:
            db.close()

    def test_delete_user_cascades_through_full_chain(self):
        """User → Bed → PlantPlacement → FertilizerLog all gone after user delete."""
        db = _Session()
        try:
            u = _make_user(db)
            b = _make_bed(db, u)
            p = _make_placement(db, b, _first_plant(db))
            log = _make_log(db, p)
            reading = _make_reading(db, b)
            db.commit()
            log_id = log.id
            reading_id = reading.id
            db.delete(u)
            db.commit()
            assert db.get(FertilizerLog, log_id) is None
            assert db.get(MoistureReading, reading_id) is None
        finally:
            db.close()


# ── Relationship navigation tests ─────────────────────────────────────────────

class TestRelationships:
    def test_bed_user_relationship(self):
        db = _Session()
        try:
            u = _make_user(db)
            b = _make_bed(db, u)
            db.commit()
            db.expire_all()
            fetched = db.get(Bed, b.id)
            assert fetched.user.username == "alice"
        finally:
            db.close()

    def test_user_beds_relationship(self):
        db = _Session()
        try:
            u = _make_user(db)
            _make_bed(db, u, "A")
            _make_bed(db, u, "B")
            db.commit()
            db.expire_all()
            fetched_user = db.get(User, u.id)
            assert len(fetched_user.beds) == 2
        finally:
            db.close()

    def test_bed_placements_relationship(self):
        db = _Session()
        try:
            u = _make_user(db)
            b = _make_bed(db, u)
            plant = _first_plant(db)
            _make_placement(db, b, plant)
            _make_placement(db, b, plant, x_inches=1.0, y_inches=1.0)
            db.commit()
            db.expire_all()
            fetched = db.get(Bed, b.id)
            assert len(fetched.placements) == 2
        finally:
            db.close()

    def test_placement_plant_relationship(self):
        db = _Session()
        try:
            u = _make_user(db)
            b = _make_bed(db, u)
            plant = db.query(Plant).filter(Plant.name == "Tomatoes").one()
            p = _make_placement(db, b, plant)
            db.commit()
            db.expire_all()
            fetched = db.get(PlantPlacement, p.id)
            assert fetched.plant.name == "Tomatoes"
        finally:
            db.close()

    def test_placement_fertilizer_logs_relationship(self):
        db = _Session()
        try:
            u = _make_user(db)
            b = _make_bed(db, u)
            p = _make_placement(db, b, _first_plant(db))
            _make_log(db, p)
            _make_log(db, p)
            db.commit()
            db.expire_all()
            fetched = db.get(PlantPlacement, p.id)
            assert len(fetched.fertilizer_logs) == 2
        finally:
            db.close()

    def test_bed_moisture_readings_relationship(self):
        db = _Session()
        try:
            u = _make_user(db)
            b = _make_bed(db, u)
            for pct in [20.0, 40.0, 60.0]:
                _make_reading(db, b, pct)
            db.commit()
            db.expire_all()
            fetched = db.get(Bed, b.id)
            assert len(fetched.moisture_readings) == 3
        finally:
            db.close()

    def test_fertilizer_log_placement_relationship(self):
        db = _Session()
        try:
            u = _make_user(db)
            b = _make_bed(db, u)
            p = _make_placement(db, b, _first_plant(db))
            log = _make_log(db, p)
            db.commit()
            db.expire_all()
            fetched = db.get(FertilizerLog, log.id)
            assert fetched.placement.bed_id == b.id
        finally:
            db.close()

    def test_moisture_reading_bed_relationship(self):
        db = _Session()
        try:
            u = _make_user(db)
            b = _make_bed(db, u, "Veggie Patch")
            r = _make_reading(db, b)
            db.commit()
            db.expire_all()
            fetched = db.get(MoistureReading, r.id)
            assert fetched.bed.name == "Veggie Patch"
        finally:
            db.close()
