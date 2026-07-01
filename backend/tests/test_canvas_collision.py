"""
Tests for whole-garden canvas collision detection between beds and containers.

Covers:
- Bed vs bed, bed vs container, container vs bed, container vs container overlap on create
- Non-overlapping create succeeds
- Update into overlap (bed and container), including shape/size-only changes
- Self-exclusion on no-op update, and unrelated-field update skipping the check entirely
- Failed update leaves original position unchanged
- Per-user isolation: different users' beds/containers may freely overlap
"""
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import app
from app.seed.plants import seed_plants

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


# ── Helpers ───────────────────────────────────────────────────────────────────

def _register_and_login(username: str, password: str = "ValidPass1") -> dict:
    client.post("/auth/register", json={"username": username, "password": password})
    r = client.post("/auth/login", json={"username": username, "password": password})
    return {"access_token": r.cookies["access_token"], "csrf_token": r.cookies["csrf_token"]}


def _auth(session: dict) -> dict:
    return {
        "cookies": {"access_token": session["access_token"], "csrf_token": session["csrf_token"]},
        "headers": {"X-CSRF-Token": session["csrf_token"]},
    }


def _create_bed(
    token: dict,
    name: str = "Bed A",
    x_inches: float = 0.0,
    y_inches: float = 0.0,
    width_inches: float = 48.0,
    height_inches: float = 48.0,
):
    payload = {
        "name": name,
        "x_inches": x_inches,
        "y_inches": y_inches,
        "width_inches": width_inches,
        "height_inches": height_inches,
    }
    return client.post("/beds", json=payload, **_auth(token))


def _create_container(
    token: dict,
    name: str = "Pot A",
    x_inches: float = 0.0,
    y_inches: float = 0.0,
    width_inches: float = 12.0,
    height_inches: float = 12.0,
    shape: str = "rectangle",
):
    payload = {
        "name": name,
        "x_inches": x_inches,
        "y_inches": y_inches,
        "width_inches": width_inches,
        "height_inches": height_inches,
        "shape": shape,
    }
    return client.post("/containers", json=payload, **_auth(token))


# ── Create: bed vs bed/container ────────────────────────────────────────────────

class TestCreateBedCollision:
    def test_bed_overlapping_existing_bed_returns_409(self):
        token = _register_and_login("alice")
        _create_bed(token, "Existing Bed", x_inches=0.0, y_inches=0.0, width_inches=48.0, height_inches=48.0)
        r = _create_bed(token, "New Bed", x_inches=10.0, y_inches=10.0, width_inches=48.0, height_inches=48.0)
        assert r.status_code == 409
        assert "Existing Bed" in r.json()["detail"]

    def test_bed_overlapping_existing_container_returns_409(self):
        token = _register_and_login("alice")
        _create_container(token, "Existing Pot", x_inches=0.0, y_inches=0.0, width_inches=12.0, height_inches=12.0)
        r = _create_bed(token, "New Bed", x_inches=0.0, y_inches=0.0, width_inches=48.0, height_inches=48.0)
        assert r.status_code == 409
        assert "Existing Pot" in r.json()["detail"]

    def test_non_overlapping_bed_succeeds(self):
        token = _register_and_login("alice")
        _create_bed(token, "Bed 1", x_inches=0.0, y_inches=0.0, width_inches=48.0, height_inches=48.0)
        r = _create_bed(token, "Bed 2", x_inches=100.0, y_inches=100.0, width_inches=48.0, height_inches=48.0)
        assert r.status_code == 201


# ── Create: container vs bed/container ──────────────────────────────────────────

class TestCreateContainerCollision:
    def test_container_overlapping_existing_bed_returns_409(self):
        token = _register_and_login("alice")
        _create_bed(token, "Existing Bed", x_inches=0.0, y_inches=0.0, width_inches=48.0, height_inches=48.0)
        r = _create_container(token, "New Pot", x_inches=0.0, y_inches=0.0, width_inches=12.0, height_inches=12.0)
        assert r.status_code == 409
        assert "Existing Bed" in r.json()["detail"]

    def test_container_overlapping_existing_container_returns_409(self):
        token = _register_and_login("alice")
        _create_container(token, "Existing Pot", x_inches=0.0, y_inches=0.0, width_inches=12.0, height_inches=12.0)
        r = _create_container(token, "New Pot", x_inches=5.0, y_inches=5.0, width_inches=12.0, height_inches=12.0)
        assert r.status_code == 409
        assert "Existing Pot" in r.json()["detail"]

    def test_non_overlapping_container_succeeds(self):
        token = _register_and_login("alice")
        _create_container(token, "Pot 1", x_inches=0.0, y_inches=0.0, width_inches=12.0, height_inches=12.0)
        r = _create_container(token, "Pot 2", x_inches=100.0, y_inches=100.0, width_inches=12.0, height_inches=12.0)
        assert r.status_code == 201


# ── Update: bed ──────────────────────────────────────────────────────────────────

class TestUpdateBedCollision:
    def test_update_into_overlap_returns_409_and_leaves_original_unchanged(self):
        token = _register_and_login("alice")
        _create_bed(token, "Bed 1", x_inches=0.0, y_inches=0.0, width_inches=48.0, height_inches=48.0)
        bed2 = _create_bed(token, "Bed 2", x_inches=200.0, y_inches=200.0, width_inches=48.0, height_inches=48.0).json()

        r = client.put(
            f"/beds/{bed2['id']}",
            json={"x_inches": 10.0, "y_inches": 10.0},
            **_auth(token),
        )
        assert r.status_code == 409

        # Original bed2 position must be unchanged after the failed update.
        r_list = client.get("/beds", **_auth(token))
        refetched = next(b for b in r_list.json() if b["id"] == bed2["id"])
        assert refetched["x_inches"] == 200.0
        assert refetched["y_inches"] == 200.0

    def test_update_to_own_current_position_succeeds(self):
        token = _register_and_login("alice")
        bed = _create_bed(token, "Bed 1", x_inches=10.0, y_inches=10.0, width_inches=48.0, height_inches=48.0).json()

        r = client.put(
            f"/beds/{bed['id']}",
            json={"x_inches": 10.0, "y_inches": 10.0},
            **_auth(token),
        )
        assert r.status_code == 200

    def test_update_name_only_skips_spatial_check(self):
        token = _register_and_login("alice")
        _create_bed(token, "Bed 1", x_inches=0.0, y_inches=0.0, width_inches=48.0, height_inches=48.0)
        # Bed 2 overlaps Bed 1 already at creation time isn't possible via the API,
        # so simulate legacy overlapping data directly via the DB.
        bed2 = _create_bed(token, "Bed 2", x_inches=500.0, y_inches=500.0, width_inches=48.0, height_inches=48.0).json()

        db = _TestingSession()
        try:
            from app.models.bed import Bed
            legacy = db.get(Bed, bed2["id"])
            legacy.x_inches = 0.0
            legacy.y_inches = 0.0
            db.commit()
        finally:
            db.close()

        r = client.put(
            f"/beds/{bed2['id']}",
            json={"name": "Renamed Bed 2"},
            **_auth(token),
        )
        assert r.status_code == 200
        assert r.json()["name"] == "Renamed Bed 2"


# ── Update: container ──────────────────────────────────────────────────────────

class TestUpdateContainerCollision:
    def test_update_size_only_into_overlap_returns_409(self):
        token = _register_and_login("alice")
        # Bed occupies y:[50,98]. Pot sits above it (y:[30,45]) and shares the
        # same x-range, so growing the pot's height downward (y unchanged)
        # closes the gap and creates a new overlap without touching position.
        _create_bed(token, "Bed 1", x_inches=0.0, y_inches=50.0, width_inches=48.0, height_inches=48.0)
        pot = _create_container(
            token, "Pot 1", x_inches=0.0, y_inches=30.0, width_inches=10.0, height_inches=15.0,
        ).json()

        r = client.put(
            f"/containers/{pot['id']}",
            json={"height_inches": 25.0},
            **_auth(token),
        )
        assert r.status_code == 409

    def test_update_to_own_current_position_succeeds(self):
        token = _register_and_login("alice")
        pot = _create_container(token, "Pot 1", x_inches=10.0, y_inches=10.0, width_inches=12.0, height_inches=12.0).json()

        r = client.put(
            f"/containers/{pot['id']}",
            json={"x_inches": 10.0, "y_inches": 10.0},
            **_auth(token),
        )
        assert r.status_code == 200


# ── Per-user isolation ───────────────────────────────────────────────────────────

class TestCrossUserIsolation:
    def test_different_users_beds_may_overlap(self):
        token_a = _register_and_login("alice")
        token_b = _register_and_login("bob")
        _create_bed(token_a, "Alice Bed", x_inches=0.0, y_inches=0.0, width_inches=48.0, height_inches=48.0)
        r = _create_bed(token_b, "Bob Bed", x_inches=0.0, y_inches=0.0, width_inches=48.0, height_inches=48.0)
        assert r.status_code == 201

    def test_different_users_containers_may_overlap(self):
        token_a = _register_and_login("alice")
        token_b = _register_and_login("bob")
        _create_container(token_a, "Alice Pot", x_inches=0.0, y_inches=0.0, width_inches=12.0, height_inches=12.0)
        r = _create_container(token_b, "Bob Pot", x_inches=0.0, y_inches=0.0, width_inches=12.0, height_inches=12.0)
        assert r.status_code == 201


# ── Auto-placement when position is omitted ─────────────────────────────────────

def _create_bed_no_position(token: dict, name: str = "Bed", width_inches: float = 48.0, height_inches: float = 48.0):
    payload = {"name": name, "width_inches": width_inches, "height_inches": height_inches}
    return client.post("/beds", json=payload, **_auth(token))


def _create_container_no_position(token: dict, name: str = "Pot", width_inches: float = 12.0, height_inches: float = 12.0):
    payload = {"name": name, "width_inches": width_inches, "height_inches": height_inches}
    return client.post("/containers", json=payload, **_auth(token))


class TestAutoPlacement:
    def test_bed_with_no_position_auto_places_without_overlap(self):
        token = _register_and_login("alice")
        first = _create_bed(token, "Bed 1", x_inches=0.0, y_inches=0.0, width_inches=48.0, height_inches=48.0).json()

        r = _create_bed_no_position(token, "Bed 2", width_inches=48.0, height_inches=48.0)
        assert r.status_code == 201
        assert r.json()["x_inches"] >= first["x_inches"] + first["width_inches"]

    def test_container_with_no_position_auto_places_without_overlap(self):
        token = _register_and_login("alice")
        first = _create_container(token, "Pot 1", x_inches=0.0, y_inches=0.0, width_inches=12.0, height_inches=12.0).json()

        r = _create_container_no_position(token, "Pot 2", width_inches=12.0, height_inches=12.0)
        assert r.status_code == 201
        assert r.json()["x_inches"] >= first["x_inches"] + first["width_inches"]

    def test_three_beds_with_no_position_never_collide(self):
        token = _register_and_login("alice")
        r1 = _create_bed_no_position(token, "Bed 1")
        r2 = _create_bed_no_position(token, "Bed 2")
        r3 = _create_bed_no_position(token, "Bed 3")
        assert r1.status_code == 201
        assert r2.status_code == 201
        assert r3.status_code == 201

    def test_explicit_overlapping_position_still_returns_409_despite_auto_placement(self):
        token = _register_and_login("alice")
        _create_bed(token, "Bed 1", x_inches=0.0, y_inches=0.0, width_inches=48.0, height_inches=48.0)
        r = _create_bed(token, "Bed 2", x_inches=10.0, y_inches=10.0, width_inches=48.0, height_inches=48.0)
        assert r.status_code == 409

    def test_first_bed_with_no_position_defaults_to_origin(self):
        token = _register_and_login("alice")
        r = _create_bed_no_position(token, "Bed 1")
        assert r.status_code == 201
        assert r.json()["x_inches"] == 0.0
        assert r.json()["y_inches"] == 0.0
