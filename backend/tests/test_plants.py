"""
Tests for Step 5 — Plant Database.

Covers:
- All 31 plants are seeded with correct names
- Seed function is idempotent (no duplicates on repeated calls)
- Every plant has valid field values (watering days > 0, moisture threshold 0-100,
  valid zone strings, fertilizer_interval_days == 0 iff fertilizer_type == "none")
- GET /plants requires authentication
- GET /plants returns all 31 plants (no zone filter)
- GET /plants?zone=<z> returns only plants compatible with that zone
- GET /plants?zone=<invalid> returns 422
- Zone filter is inclusive at zone_min and zone_max boundaries
- GET /plants/{id} requires authentication
- GET /plants/{id} returns the correct plant with all fields
- GET /plants/{id} with unknown id returns 404
"""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import app
from app.models.plant import Plant
from app.schemas.settings import VALID_ZONES
from app.seed.plants import EXPECTED_PLANT_NAMES, seed_plants

_TEST_ENGINE = create_engine(
    "sqlite:///:memory:",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
_TestingSession = sessionmaker(autocommit=False, autoflush=False, bind=_TEST_ENGINE)


def _get_test_db():
    db = _TestingSession()
    try:
        yield db
    finally:
        db.close()


@pytest.fixture(autouse=True)
def _fresh_db():
    Base.metadata.create_all(bind=_TEST_ENGINE)
    app.dependency_overrides[get_db] = _get_test_db
    db = _TestingSession()
    try:
        seed_plants(db)
    finally:
        db.close()
    yield
    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=_TEST_ENGINE)


client = TestClient(app, raise_server_exceptions=False)

_PASSWORD = "GardenPass1"


def _register_and_login(username: str = "gardener") -> dict:
    client.post("/auth/register", json={"username": username, "password": _PASSWORD})
    r = client.post("/auth/login", json={"username": username, "password": _PASSWORD})
    return {
        "cookies": {"access_token": r.cookies["access_token"], "csrf_token": r.cookies["csrf_token"]},
        "headers": {"X-CSRF-Token": r.cookies["csrf_token"]},
    }


def _all_plants() -> list[Plant]:
    db = _TestingSession()
    try:
        return db.query(Plant).all()
    finally:
        db.close()


# ── Seed verification ─────────────────────────────────────────────────────────

class TestSeed:
    def test_all_31_plants_present(self):
        assert len(_all_plants()) == 31

    def test_exact_plant_names(self):
        names = {p.name for p in _all_plants()}
        assert names == set(EXPECTED_PLANT_NAMES)

    def test_seed_idempotent(self):
        db = _TestingSession()
        try:
            seed_plants(db)
            seed_plants(db)
        finally:
            db.close()
        assert len(_all_plants()) == 31

    def test_all_names_unique(self):
        names = [p.name for p in _all_plants()]
        assert len(names) == len(set(names))


# ── Field validation ──────────────────────────────────────────────────────────

class TestPlantFields:
    def test_days_between_watering_positive(self):
        for p in _all_plants():
            assert p.days_between_watering > 0, f"{p.name}: days_between_watering must be > 0"

    def test_moisture_threshold_in_range(self):
        for p in _all_plants():
            assert 0 <= p.moisture_threshold <= 100, (
                f"{p.name}: moisture_threshold {p.moisture_threshold} out of 0-100"
            )

    def test_zone_strings_valid(self):
        for p in _all_plants():
            assert p.zone_min in VALID_ZONES, f"{p.name}: zone_min '{p.zone_min}' not in VALID_ZONES"
            assert p.zone_max in VALID_ZONES, f"{p.name}: zone_max '{p.zone_max}' not in VALID_ZONES"

    def test_zone_min_le_zone_max(self):
        zone_idx = {z: i for i, z in enumerate(VALID_ZONES)}
        for p in _all_plants():
            assert zone_idx[p.zone_min] <= zone_idx[p.zone_max], (
                f"{p.name}: zone_min {p.zone_min} is warmer than zone_max {p.zone_max}"
            )

    def test_fertilizer_interval_zero_iff_none(self):
        for p in _all_plants():
            if p.fertilizer_type == "none":
                assert p.fertilizer_interval_days == 0, (
                    f"{p.name}: fertilizer_type 'none' but interval is {p.fertilizer_interval_days}"
                )
            else:
                assert p.fertilizer_interval_days > 0, (
                    f"{p.name}: fertilizer_type '{p.fertilizer_type}' but interval is 0"
                )

    def test_nasturtiums_no_fertilizer(self):
        db = _TestingSession()
        try:
            p = db.query(Plant).filter(Plant.name == "Nasturtiums").one()
        finally:
            db.close()
        assert p.fertilizer_type == "none"
        assert p.fertilizer_interval_days == 0

    def test_all_plants_have_notes(self):
        for p in _all_plants():
            assert p.notes.strip(), f"{p.name}: notes field is empty"

    def test_fertilizer_types_from_known_set(self):
        valid = {"balanced", "nitrogen-rich", "phosphorus-rich", "light", "none"}
        for p in _all_plants():
            assert p.fertilizer_type in valid, (
                f"{p.name}: unknown fertilizer_type '{p.fertilizer_type}'"
            )


# ── GET /plants ───────────────────────────────────────────────────────────────

class TestListPlants:
    def test_requires_auth(self):
        assert client.get("/plants").status_code == 401

    def test_returns_all_31(self):
        headers = _register_and_login()
        r = client.get("/plants", **headers)
        assert r.status_code == 200
        assert len(r.json()) == 31

    def test_response_fields_present(self):
        headers = _register_and_login()
        r = client.get("/plants", **headers)
        plant = r.json()[0]
        for field in (
            "id", "name", "days_between_watering", "moisture_threshold",
            "fertilizer_type", "fertilizer_interval_days", "zone_min", "zone_max", "notes",
        ):
            assert field in plant, f"Field '{field}' missing from response"

    def test_ordered_by_name(self):
        headers = _register_and_login()
        names = [p["name"] for p in client.get("/plants", **headers).json()]
        assert names == sorted(names)

    def test_zone_filter_6a_excludes_rosemary(self):
        # Rosemary zone_min is 7a — should not appear for 6a
        headers = _register_and_login()
        names = [p["name"] for p in client.get("/plants?zone=6a", **headers).json()]
        assert "Rosemary" not in names

    def test_zone_filter_7a_includes_rosemary(self):
        headers = _register_and_login()
        names = [p["name"] for p in client.get("/plants?zone=7a", **headers).json()]
        assert "Rosemary" in names

    def test_zone_filter_6a_includes_lavender(self):
        # Lavender is 5a–9b — 6a is within range
        headers = _register_and_login()
        names = [p["name"] for p in client.get("/plants?zone=6a", **headers).json()]
        assert "Lavender" in names

    def test_zone_filter_6a_excludes_winter_savory_at_boundary(self):
        # Winter Savory is 5a–8b — 6a is within range, should be included
        headers = _register_and_login()
        names = [p["name"] for p in client.get("/plants?zone=6a", **headers).json()]
        assert "Winter Savory" in names

    def test_zone_filter_9a_excludes_winter_savory(self):
        # Winter Savory zone_max is 8b — 9a is outside range
        headers = _register_and_login()
        names = [p["name"] for p in client.get("/plants?zone=9a", **headers).json()]
        assert "Winter Savory" not in names

    def test_zone_filter_invalid_returns_422(self):
        headers = _register_and_login()
        r = client.get("/plants?zone=99z", **headers)
        assert r.status_code == 422

    def test_zone_filter_at_zone_min_boundary_inclusive(self):
        # Lavender zone_min = 5a; querying 5a should include it
        headers = _register_and_login()
        names = [p["name"] for p in client.get("/plants?zone=5a", **headers).json()]
        assert "Lavender" in names

    def test_zone_filter_at_zone_max_boundary_inclusive(self):
        # Spinach zone_max = 9b; querying 9b should include it
        headers = _register_and_login()
        names = [p["name"] for p in client.get("/plants?zone=9b", **headers).json()]
        assert "Spinach" in names

    def test_zone_filter_beyond_zone_max_excludes(self):
        # Spinach zone_max = 9b; querying 10a should exclude it
        headers = _register_and_login()
        names = [p["name"] for p in client.get("/plants?zone=10a", **headers).json()]
        assert "Spinach" not in names

    def test_no_zone_filter_returns_all(self):
        headers = _register_and_login()
        r = client.get("/plants", **headers)
        assert len(r.json()) == 31


# ── GET /plants/{id} ─────────────────────────────────────────────────────────

class TestGetPlant:
    def test_requires_auth(self):
        db = _TestingSession()
        try:
            p = db.query(Plant).first()
            plant_id = p.id
        finally:
            db.close()
        assert client.get(f"/plants/{plant_id}").status_code == 401

    def test_returns_correct_plant(self):
        db = _TestingSession()
        try:
            p = db.query(Plant).filter(Plant.name == "Tomatoes").one()
            plant_id = p.id
        finally:
            db.close()
        headers = _register_and_login()
        r = client.get(f"/plants/{plant_id}", **headers)
        assert r.status_code == 200
        body = r.json()
        assert body["name"] == "Tomatoes"
        assert body["fertilizer_type"] == "phosphorus-rich"
        assert body["zone_min"] == "4a"
        assert body["zone_max"] == "11b"

    def test_all_fields_present(self):
        db = _TestingSession()
        try:
            plant_id = db.query(Plant).first().id
        finally:
            db.close()
        headers = _register_and_login()
        body = client.get(f"/plants/{plant_id}", **headers).json()
        for field in (
            "id", "name", "days_between_watering", "moisture_threshold",
            "fertilizer_type", "fertilizer_interval_days", "zone_min", "zone_max", "notes",
        ):
            assert field in body

    def test_not_found_returns_404(self):
        headers = _register_and_login()
        assert client.get("/plants/99999", **headers).status_code == 404

    def test_specific_plant_watering_data(self):
        db = _TestingSession()
        try:
            p = db.query(Plant).filter(Plant.name == "Lavender").one()
            plant_id = p.id
        finally:
            db.close()
        headers = _register_and_login()
        body = client.get(f"/plants/{plant_id}", **headers).json()
        assert body["days_between_watering"] == 14
        assert body["moisture_threshold"] == 20
        assert body["fertilizer_interval_days"] == 90
