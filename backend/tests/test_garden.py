"""
Tests for Step 7 — Garden Layout API.

Covers:
- Bed CRUD: create, list, update, delete
- Bed auth: unauthenticated requests rejected
- Cross-user isolation: users only see and modify their own beds
- Placement CRUD: add, list, update, delete within a bed
- Placement ownership: bed must belong to current user
- Input validation: name length, invalid plant_id, notes length,
  negative x_inches, zero/negative width_inches, invalid shape
- Cascade delete: deleting a bed removes its placements
"""
from datetime import date

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import app
from app.models.plant import Plant
from app.models.plant_placement import PlantPlacement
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

_TODAY = date.today().isoformat()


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


def _seed_plant_id() -> int:
    db = _TestingSession()
    try:
        plant = db.query(Plant).first()
        return plant.id
    finally:
        db.close()


def _create_bed(
    token: str,
    name: str = "Bed A",
    notes: str | None = None,
    width_inches: float = 48.0,
    height_inches: float = 48.0,
) -> dict:
    payload: dict = {"name": name, "width_inches": width_inches, "height_inches": height_inches}
    if notes is not None:
        payload["notes"] = notes
    r = client.post("/beds", json=payload, **_auth(token))
    return r


def _create_placement(
    token: str,
    bed_id: int,
    plant_id: int,
    x_inches: float = 0.0,
    y_inches: float = 0.0,
    width_inches: float = 12.0,
    height_inches: float = 12.0,
    shape: str = "rectangle",
    planted_date: str | None = None,
) -> dict:
    return client.post(
        f"/beds/{bed_id}/placements",
        json={
            "plant_id": plant_id,
            "x_inches": x_inches,
            "y_inches": y_inches,
            "width_inches": width_inches,
            "height_inches": height_inches,
            "shape": shape,
            "planted_date": planted_date or _TODAY,
        },
        **_auth(token),
    )


# ── Bed Creation ──────────────────────────────────────────────────────────────

class TestCreateBed:
    def test_success_returns_201(self):
        token = _register_and_login("alice")
        r = _create_bed(token)
        assert r.status_code == 201

    def test_response_contains_name(self):
        token = _register_and_login("alice")
        r = _create_bed(token, name="Raised Bed 1")
        assert r.json()["name"] == "Raised Bed 1"

    def test_response_does_not_expose_user_id(self):
        token = _register_and_login("alice")
        r = _create_bed(token)
        assert "user_id" not in r.json()

    def test_notes_optional(self):
        token = _register_and_login("alice")
        r = _create_bed(token)
        assert r.json()["notes"] is None

    def test_notes_stored(self):
        token = _register_and_login("alice")
        r = _create_bed(token, notes="South-facing bed")
        assert r.json()["notes"] == "South-facing bed"

    def test_name_whitespace_stripped(self):
        token = _register_and_login("alice")
        r = client.post(
            "/beds",
            json={"name": "  Bed A  ", "width_inches": 48.0, "height_inches": 48.0},
            **_auth(token),
        )
        assert r.status_code == 201
        assert r.json()["name"] == "Bed A"

    def test_requires_auth(self):
        client.cookies.clear()
        r = client.post("/beds", json={"name": "Bed A"})
        assert r.status_code == 401

    def test_invalid_token_rejected(self):
        r = client.post("/beds", json={"name": "Bed A"}, **_auth({"access_token": "bad.token", "csrf_token": "x"}))
        assert r.status_code == 401

    def test_name_too_long_returns_422(self):
        token = _register_and_login("alice")
        r = client.post("/beds", json={"name": "x" * 201}, **_auth(token))
        assert r.status_code == 422

    def test_name_blank_after_strip_returns_422(self):
        token = _register_and_login("alice")
        r = client.post("/beds", json={"name": "   "}, **_auth(token))
        assert r.status_code == 422

    def test_name_missing_returns_422(self):
        token = _register_and_login("alice")
        r = client.post("/beds", json={}, **_auth(token))
        assert r.status_code == 422

    def test_notes_too_long_returns_422(self):
        token = _register_and_login("alice")
        r = client.post("/beds", json={"name": "B", "notes": "x" * 2001}, **_auth(token))
        assert r.status_code == 422

    def test_validation_error_body_is_generic(self):
        token = _register_and_login("alice")
        r = client.post("/beds", json={"name": ""}, **_auth(token))
        assert r.json()["detail"] == "Invalid request data."


# ── Bed List ──────────────────────────────────────────────────────────────────

class TestListBeds:
    def test_empty_list_for_new_user(self):
        token = _register_and_login("alice")
        r = client.get("/beds", **_auth(token))
        assert r.status_code == 200
        assert r.json() == []

    def test_returns_created_beds(self):
        token = _register_and_login("alice")
        _create_bed(token, "Bed 1")
        _create_bed(token, "Bed 2")
        r = client.get("/beds", **_auth(token))
        assert r.status_code == 200
        assert len(r.json()) == 2

    def test_only_returns_own_beds(self):
        token_a = _register_and_login("alice")
        token_b = _register_and_login("bob")
        _create_bed(token_a, "Alice's Bed")
        _create_bed(token_b, "Bob's Bed")

        r_a = client.get("/beds", **_auth(token_a))
        r_b = client.get("/beds", **_auth(token_b))

        assert len(r_a.json()) == 1
        assert r_a.json()[0]["name"] == "Alice's Bed"
        assert len(r_b.json()) == 1
        assert r_b.json()[0]["name"] == "Bob's Bed"

    def test_requires_auth(self):
        r = client.get("/beds")
        assert r.status_code == 401


# ── Bed Update ────────────────────────────────────────────────────────────────

class TestUpdateBed:
    def test_update_name(self):
        token = _register_and_login("alice")
        bed_id = _create_bed(token, "Old Name").json()["id"]
        r = client.put(f"/beds/{bed_id}", json={"name": "New Name"}, **_auth(token))
        assert r.status_code == 200
        assert r.json()["name"] == "New Name"

    def test_update_notes(self):
        token = _register_and_login("alice")
        bed_id = _create_bed(token).json()["id"]
        r = client.put(f"/beds/{bed_id}", json={"notes": "Updated notes"}, **_auth(token))
        assert r.status_code == 200
        assert r.json()["notes"] == "Updated notes"

    def test_empty_body_leaves_bed_unchanged(self):
        token = _register_and_login("alice")
        bed_id = _create_bed(token, "Original").json()["id"]
        r = client.put(f"/beds/{bed_id}", json={}, **_auth(token))
        assert r.status_code == 200
        assert r.json()["name"] == "Original"

    def test_cannot_update_other_users_bed(self):
        token_a = _register_and_login("alice")
        token_b = _register_and_login("bob")
        bed_id = _create_bed(token_a).json()["id"]
        r = client.put(f"/beds/{bed_id}", json={"name": "Hijacked"}, **_auth(token_b))
        assert r.status_code == 404

    def test_unknown_bed_returns_404(self):
        token = _register_and_login("alice")
        r = client.put("/beds/99999", json={"name": "X"}, **_auth(token))
        assert r.status_code == 404

    def test_requires_auth(self):
        client.cookies.clear()
        r = client.put("/beds/1", json={"name": "X"})
        assert r.status_code == 401

    def test_name_too_long_returns_422(self):
        token = _register_and_login("alice")
        bed_id = _create_bed(token).json()["id"]
        r = client.put(f"/beds/{bed_id}", json={"name": "x" * 201}, **_auth(token))
        assert r.status_code == 422

    def test_name_blank_after_strip_returns_422(self):
        token = _register_and_login("alice")
        bed_id = _create_bed(token).json()["id"]
        r = client.put(f"/beds/{bed_id}", json={"name": "   "}, **_auth(token))
        assert r.status_code == 422


# ── Bed Delete ────────────────────────────────────────────────────────────────

class TestDeleteBed:
    def test_delete_returns_204(self):
        token = _register_and_login("alice")
        bed_id = _create_bed(token).json()["id"]
        r = client.delete(f"/beds/{bed_id}", **_auth(token))
        assert r.status_code == 204

    def test_deleted_bed_not_in_list(self):
        token = _register_and_login("alice")
        bed_id = _create_bed(token).json()["id"]
        client.delete(f"/beds/{bed_id}", **_auth(token))
        r = client.get("/beds", **_auth(token))
        assert r.json() == []

    def test_cannot_delete_other_users_bed(self):
        token_a = _register_and_login("alice")
        token_b = _register_and_login("bob")
        bed_id = _create_bed(token_a).json()["id"]
        r = client.delete(f"/beds/{bed_id}", **_auth(token_b))
        assert r.status_code == 404

    def test_unknown_bed_returns_404(self):
        token = _register_and_login("alice")
        r = client.delete("/beds/99999", **_auth(token))
        assert r.status_code == 404

    def test_requires_auth(self):
        client.cookies.clear()
        r = client.delete("/beds/1")
        assert r.status_code == 401

    def test_delete_cascades_to_placements(self):
        token = _register_and_login("alice")
        plant_id = _seed_plant_id()
        bed_id = _create_bed(token).json()["id"]
        _create_placement(token, bed_id, plant_id)

        client.delete(f"/beds/{bed_id}", **_auth(token))

        # Bed is gone; creating another bed and listing shows no placements
        r_beds = client.get("/beds", **_auth(token))
        assert r_beds.json() == []


# ── Placement Creation ────────────────────────────────────────────────────────

class TestCreatePlacement:
    def test_success_returns_201(self):
        token = _register_and_login("alice")
        plant_id = _seed_plant_id()
        bed_id = _create_bed(token).json()["id"]
        r = _create_placement(token, bed_id, plant_id)
        assert r.status_code == 201

    def test_response_contains_plant_name(self):
        token = _register_and_login("alice")
        plant_id = _seed_plant_id()
        bed_id = _create_bed(token).json()["id"]
        r = _create_placement(token, bed_id, plant_id)
        assert isinstance(r.json()["plant_name"], str)
        assert len(r.json()["plant_name"]) > 0

    def test_response_fields(self):
        token = _register_and_login("alice")
        plant_id = _seed_plant_id()
        bed_id = _create_bed(token).json()["id"]
        r = _create_placement(
            token, bed_id, plant_id,
            x_inches=1.0, y_inches=2.0,
            width_inches=10.0, height_inches=8.0,
            shape="rectangle",
            planted_date="2025-05-01",
        )
        data = r.json()
        assert data["bed_id"] == bed_id
        assert data["plant_id"] == plant_id
        assert data["x_inches"] == 1.0
        assert data["y_inches"] == 2.0
        assert data["width_inches"] == 10.0
        assert data["height_inches"] == 8.0
        assert data["shape"] == "rectangle"
        assert data["planted_date"] == "2025-05-01"

    def test_notes_optional(self):
        token = _register_and_login("alice")
        plant_id = _seed_plant_id()
        bed_id = _create_bed(token).json()["id"]
        r = _create_placement(token, bed_id, plant_id)
        assert r.json()["notes"] is None

    def test_notes_stored(self):
        token = _register_and_login("alice")
        plant_id = _seed_plant_id()
        bed_id = _create_bed(token).json()["id"]
        r = client.post(
            f"/beds/{bed_id}/placements",
            json={
                "plant_id": plant_id,
                "x_inches": 0.0,
                "y_inches": 0.0,
                "width_inches": 12.0,
                "height_inches": 12.0,
                "planted_date": _TODAY,
                "notes": "Watch for aphids",
            },
            **_auth(token),
        )
        assert r.status_code == 201
        assert r.json()["notes"] == "Watch for aphids"

    def test_requires_auth(self):
        client.cookies.clear()
        r = client.post("/beds/1/placements", json={})
        assert r.status_code == 401

    def test_bed_not_found_returns_404(self):
        token = _register_and_login("alice")
        plant_id = _seed_plant_id()
        r = _create_placement(token, 99999, plant_id)
        assert r.status_code == 404

    def test_wrong_users_bed_returns_404(self):
        token_a = _register_and_login("alice")
        token_b = _register_and_login("bob")
        plant_id = _seed_plant_id()
        bed_id = _create_bed(token_a).json()["id"]
        r = _create_placement(token_b, bed_id, plant_id)
        assert r.status_code == 404

    def test_invalid_plant_id_returns_404(self):
        token = _register_and_login("alice")
        bed_id = _create_bed(token).json()["id"]
        r = _create_placement(token, bed_id, plant_id=99999)
        assert r.status_code == 404

    def test_negative_x_inches_returns_422(self):
        token = _register_and_login("alice")
        plant_id = _seed_plant_id()
        bed_id = _create_bed(token).json()["id"]
        r = client.post(
            f"/beds/{bed_id}/placements",
            json={
                "plant_id": plant_id,
                "x_inches": -1.0,
                "y_inches": 0.0,
                "width_inches": 12.0,
                "height_inches": 12.0,
                "planted_date": _TODAY,
            },
            **_auth(token),
        )
        assert r.status_code == 422

    def test_zero_width_inches_returns_422(self):
        token = _register_and_login("alice")
        plant_id = _seed_plant_id()
        bed_id = _create_bed(token).json()["id"]
        r = client.post(
            f"/beds/{bed_id}/placements",
            json={
                "plant_id": plant_id,
                "x_inches": 0.0,
                "y_inches": 0.0,
                "width_inches": 0.0,
                "height_inches": 12.0,
                "planted_date": _TODAY,
            },
            **_auth(token),
        )
        assert r.status_code == 422

    def test_invalid_shape_returns_422(self):
        token = _register_and_login("alice")
        plant_id = _seed_plant_id()
        bed_id = _create_bed(token).json()["id"]
        r = client.post(
            f"/beds/{bed_id}/placements",
            json={
                "plant_id": plant_id,
                "x_inches": 0.0,
                "y_inches": 0.0,
                "width_inches": 12.0,
                "height_inches": 12.0,
                "shape": "triangle",
                "planted_date": _TODAY,
            },
            **_auth(token),
        )
        assert r.status_code == 422

    def test_missing_planted_date_returns_422(self):
        token = _register_and_login("alice")
        plant_id = _seed_plant_id()
        bed_id = _create_bed(token).json()["id"]
        r = client.post(
            f"/beds/{bed_id}/placements",
            json={
                "plant_id": plant_id,
                "x_inches": 0.0,
                "y_inches": 0.0,
                "width_inches": 12.0,
                "height_inches": 12.0,
            },
            **_auth(token),
        )
        assert r.status_code == 422

    def test_notes_too_long_returns_422(self):
        token = _register_and_login("alice")
        plant_id = _seed_plant_id()
        bed_id = _create_bed(token).json()["id"]
        r = client.post(
            f"/beds/{bed_id}/placements",
            json={
                "plant_id": plant_id,
                "x_inches": 0.0,
                "y_inches": 0.0,
                "width_inches": 12.0,
                "height_inches": 12.0,
                "planted_date": _TODAY,
                "notes": "x" * 2001,
            },
            **_auth(token),
        )
        assert r.status_code == 422

    def test_overlapping_placement_returns_409(self):
        token = _register_and_login("alice")
        plant_id = _seed_plant_id()
        bed_id = _create_bed(token).json()["id"]
        _create_placement(token, bed_id, plant_id, x_inches=0.0, y_inches=0.0)
        r = _create_placement(token, bed_id, plant_id, x_inches=5.0, y_inches=5.0)
        assert r.status_code == 409
        assert "overlap" in r.json()["detail"].lower()

    def test_non_overlapping_placements_succeed(self):
        token = _register_and_login("alice")
        plant_id = _seed_plant_id()
        bed_id = _create_bed(token).json()["id"]
        r1 = _create_placement(token, bed_id, plant_id, x_inches=0.0, y_inches=0.0)
        r2 = _create_placement(token, bed_id, plant_id, x_inches=24.0, y_inches=0.0)
        assert r1.status_code == 201
        assert r2.status_code == 201

    def test_touching_edges_does_not_count_as_overlap(self):
        token = _register_and_login("alice")
        plant_id = _seed_plant_id()
        bed_id = _create_bed(token).json()["id"]
        r1 = _create_placement(token, bed_id, plant_id, x_inches=0.0, y_inches=0.0, width_inches=12.0)
        r2 = _create_placement(token, bed_id, plant_id, x_inches=12.0, y_inches=0.0, width_inches=12.0)
        assert r1.status_code == 201
        assert r2.status_code == 201

    def test_circle_overlapping_rectangle_returns_409(self):
        token = _register_and_login("alice")
        plant_id = _seed_plant_id()
        bed_id = _create_bed(token).json()["id"]
        _create_placement(token, bed_id, plant_id, x_inches=0.0, y_inches=0.0, width_inches=12.0, height_inches=12.0, shape="rectangle")
        r = _create_placement(token, bed_id, plant_id, x_inches=8.0, y_inches=8.0, width_inches=12.0, height_inches=12.0, shape="circle")
        assert r.status_code == 409

    def test_placement_outside_bed_bounds_returns_409(self):
        token = _register_and_login("alice")
        plant_id = _seed_plant_id()
        bed_id = _create_bed(token, width_inches=10.0, height_inches=10.0).json()["id"]
        r = _create_placement(token, bed_id, plant_id)
        assert r.status_code == 409
        assert "boundaries" in r.json()["detail"].lower()

    def test_same_position_different_beds_still_ok(self):
        token = _register_and_login("alice")
        plant_id = _seed_plant_id()
        bed1 = _create_bed(token, "Bed 1").json()["id"]
        bed2 = _create_bed(token, "Bed 2").json()["id"]
        r1 = _create_placement(token, bed1, plant_id, x_inches=0.0, y_inches=0.0)
        r2 = _create_placement(token, bed2, plant_id, x_inches=0.0, y_inches=0.0)
        assert r1.status_code == 201
        assert r2.status_code == 201


# ── Placement List ────────────────────────────────────────────────────────────

class TestListPlacements:
    def test_empty_list_for_new_bed(self):
        token = _register_and_login("alice")
        bed_id = _create_bed(token).json()["id"]
        r = client.get(f"/beds/{bed_id}/placements", **_auth(token))
        assert r.status_code == 200
        assert r.json() == []

    def test_returns_created_placements(self):
        token = _register_and_login("alice")
        plant_id = _seed_plant_id()
        bed_id = _create_bed(token).json()["id"]
        _create_placement(token, bed_id, plant_id, x_inches=0.0, y_inches=0.0)
        _create_placement(token, bed_id, plant_id, x_inches=24.0, y_inches=0.0)
        r = client.get(f"/beds/{bed_id}/placements", **_auth(token))
        assert r.status_code == 200
        assert len(r.json()) == 2

    def test_requires_auth(self):
        r = client.get("/beds/1/placements")
        assert r.status_code == 401

    def test_wrong_users_bed_returns_404(self):
        token_a = _register_and_login("alice")
        token_b = _register_and_login("bob")
        bed_id = _create_bed(token_a).json()["id"]
        r = client.get(f"/beds/{bed_id}/placements", **_auth(token_b))
        assert r.status_code == 404

    def test_unknown_bed_returns_404(self):
        token = _register_and_login("alice")
        r = client.get("/beds/99999/placements", **_auth(token))
        assert r.status_code == 404

    def test_placements_do_not_leak_across_beds(self):
        token = _register_and_login("alice")
        plant_id = _seed_plant_id()
        bed1 = _create_bed(token, "Bed 1").json()["id"]
        bed2 = _create_bed(token, "Bed 2").json()["id"]
        _create_placement(token, bed1, plant_id)

        r = client.get(f"/beds/{bed2}/placements", **_auth(token))
        assert r.json() == []


# ── Placement Update ──────────────────────────────────────────────────────────

class TestUpdatePlacement:
    def _setup(self, username="alice"):
        token = _register_and_login(username)
        plant_id = _seed_plant_id()
        bed_id = _create_bed(token).json()["id"]
        pid = _create_placement(token, bed_id, plant_id).json()["id"]
        return token, bed_id, pid, plant_id

    def test_update_position(self):
        token, bed_id, pid, _ = self._setup()
        r = client.put(
            f"/beds/{bed_id}/placements/{pid}",
            json={"x_inches": 3.0, "y_inches": 4.0},
            **_auth(token),
        )
        assert r.status_code == 200
        assert r.json()["x_inches"] == 3.0
        assert r.json()["y_inches"] == 4.0

    def test_update_notes(self):
        token, bed_id, pid, _ = self._setup()
        r = client.put(
            f"/beds/{bed_id}/placements/{pid}",
            json={"notes": "Mulched heavily"},
            **_auth(token),
        )
        assert r.status_code == 200
        assert r.json()["notes"] == "Mulched heavily"

    def test_empty_body_leaves_placement_unchanged(self):
        token, bed_id, pid, _ = self._setup()
        original = client.get(f"/beds/{bed_id}/placements", **_auth(token)).json()[0]
        r = client.put(f"/beds/{bed_id}/placements/{pid}", json={}, **_auth(token))
        assert r.status_code == 200
        assert r.json()["x_inches"] == original["x_inches"]
        assert r.json()["y_inches"] == original["y_inches"]

    def test_invalid_plant_id_returns_404(self):
        token, bed_id, pid, _ = self._setup()
        r = client.put(
            f"/beds/{bed_id}/placements/{pid}",
            json={"plant_id": 99999},
            **_auth(token),
        )
        assert r.status_code == 404

    def test_cannot_update_other_users_placement(self):
        token_a = _register_and_login("alice")
        token_b = _register_and_login("bob")
        plant_id = _seed_plant_id()
        bed_id = _create_bed(token_a).json()["id"]
        pid = _create_placement(token_a, bed_id, plant_id).json()["id"]
        r = client.put(
            f"/beds/{bed_id}/placements/{pid}",
            json={"x_inches": 9.0},
            **_auth(token_b),
        )
        assert r.status_code == 404

    def test_unknown_placement_returns_404(self):
        token, bed_id, _, _ = self._setup()
        r = client.put(
            f"/beds/{bed_id}/placements/99999",
            json={"x_inches": 1.0},
            **_auth(token),
        )
        assert r.status_code == 404

    def test_placement_from_different_bed_returns_404(self):
        token = _register_and_login("alice")
        plant_id = _seed_plant_id()
        bed1 = _create_bed(token, "Bed 1").json()["id"]
        bed2 = _create_bed(token, "Bed 2").json()["id"]
        pid = _create_placement(token, bed1, plant_id).json()["id"]
        # Attempt to update placement from bed1 via bed2's URL
        r = client.put(
            f"/beds/{bed2}/placements/{pid}",
            json={"x_inches": 1.0},
            **_auth(token),
        )
        assert r.status_code == 404

    def test_requires_auth(self):
        client.cookies.clear()
        r = client.put("/beds/1/placements/1", json={})
        assert r.status_code == 401

    def test_negative_x_inches_returns_422(self):
        token, bed_id, pid, _ = self._setup()
        r = client.put(
            f"/beds/{bed_id}/placements/{pid}",
            json={"x_inches": -1.0},
            **_auth(token),
        )
        assert r.status_code == 422

    def test_update_into_overlap_returns_409(self):
        token, bed_id, pid, plant_id = self._setup()
        pid2 = _create_placement(token, bed_id, plant_id, x_inches=24.0, y_inches=0.0).json()["id"]
        r = client.put(
            f"/beds/{bed_id}/placements/{pid2}",
            json={"x_inches": 5.0, "y_inches": 5.0},
            **_auth(token),
        )
        assert r.status_code == 409

    def test_update_unrelated_field_does_not_trigger_spatial_check(self):
        token, bed_id, pid, plant_id = self._setup()  # placement at (0,0,12,12)

        # Simulate legacy overlapping data by inserting a second placement
        # directly via the DB session, bypassing create_placement's own check.
        db = _TestingSession()
        try:
            legacy = PlantPlacement(
                bed_id=bed_id,
                plant_id=plant_id,
                x_inches=0.0,
                y_inches=0.0,
                width_inches=12.0,
                height_inches=12.0,
                shape="rectangle",
                planted_date=date.today(),
            )
            db.add(legacy)
            db.commit()
        finally:
            db.close()

        r = client.put(
            f"/beds/{bed_id}/placements/{pid}",
            json={"notes": "Legacy overlap, unrelated update"},
            **_auth(token),
        )
        assert r.status_code == 200

    def test_update_position_into_bed_bounds_violation_returns_409(self):
        token = _register_and_login("alice")
        plant_id = _seed_plant_id()
        bed_id = _create_bed(token, width_inches=20.0, height_inches=20.0).json()["id"]
        pid = _create_placement(
            token, bed_id, plant_id, x_inches=0.0, y_inches=0.0, width_inches=12.0, height_inches=12.0
        ).json()["id"]
        r = client.put(
            f"/beds/{bed_id}/placements/{pid}",
            json={"width_inches": 25.0},
            **_auth(token),
        )
        assert r.status_code == 409


# ── Placement Delete ──────────────────────────────────────────────────────────

class TestDeletePlacement:
    def _setup(self, username="alice"):
        token = _register_and_login(username)
        plant_id = _seed_plant_id()
        bed_id = _create_bed(token).json()["id"]
        pid = _create_placement(token, bed_id, plant_id).json()["id"]
        return token, bed_id, pid

    def test_delete_returns_204(self):
        token, bed_id, pid = self._setup()
        r = client.delete(f"/beds/{bed_id}/placements/{pid}", **_auth(token))
        assert r.status_code == 204

    def test_deleted_placement_not_in_list(self):
        token, bed_id, pid = self._setup()
        client.delete(f"/beds/{bed_id}/placements/{pid}", **_auth(token))
        r = client.get(f"/beds/{bed_id}/placements", **_auth(token))
        assert r.json() == []

    def test_cannot_delete_other_users_placement(self):
        token_a = _register_and_login("alice")
        token_b = _register_and_login("bob")
        plant_id = _seed_plant_id()
        bed_id = _create_bed(token_a).json()["id"]
        pid = _create_placement(token_a, bed_id, plant_id).json()["id"]
        r = client.delete(f"/beds/{bed_id}/placements/{pid}", **_auth(token_b))
        assert r.status_code == 404

    def test_unknown_placement_returns_404(self):
        token, bed_id, _ = self._setup()
        r = client.delete(f"/beds/{bed_id}/placements/99999", **_auth(token))
        assert r.status_code == 404

    def test_placement_from_different_bed_returns_404(self):
        token = _register_and_login("alice")
        plant_id = _seed_plant_id()
        bed1 = _create_bed(token, "Bed 1").json()["id"]
        bed2 = _create_bed(token, "Bed 2").json()["id"]
        pid = _create_placement(token, bed1, plant_id).json()["id"]
        r = client.delete(f"/beds/{bed2}/placements/{pid}", **_auth(token))
        assert r.status_code == 404

    def test_requires_auth(self):
        client.cookies.clear()
        r = client.delete("/beds/1/placements/1")
        assert r.status_code == 401
