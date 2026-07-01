"""
Tests for Container CRUD — freestanding pots/planters, data-layer only
(no whole-garden canvas collision detection; out of scope here).

Covers:
- Container create: success, response fields, plant_name join, validation
- Container list: empty, populated, per-user isolation
- Container update: name/position/plant changes, plant/planted_date consistency
- Container delete: success, cascade out of list
- Auth and ownership enforcement (404 for other users' containers)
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


def _seed_plant_id(name: str = "Tomatoes") -> int:
    db = _TestingSession()
    try:
        plant = db.query(Plant).filter(Plant.name == name).first()
        return plant.id
    finally:
        db.close()


def _create_container(
    token: dict,
    *,
    name: str = "Terra Cotta Pot",
    width_inches: float = 12.0,
    height_inches: float = 12.0,
    **kwargs,
):
    payload: dict = {
        "name": name,
        "width_inches": width_inches,
        "height_inches": height_inches,
        **kwargs,
    }
    return client.post("/containers", json=payload, **_auth(token))


# ── Container Creation ────────────────────────────────────────────────────────

class TestCreateContainer:
    def test_success_returns_201(self):
        token = _register_and_login("alice")
        r = _create_container(token)
        assert r.status_code == 201

    def test_response_fields(self):
        token = _register_and_login("alice")
        plant_id = _seed_plant_id()
        r = _create_container(
            token,
            plant_id=plant_id,
            planted_date="2026-05-01",
            shape="circle",
            x_inches=3.0,
            y_inches=4.0,
            width_inches=14.0,
            height_inches=14.0,
            notes="South-facing patio",
        )
        assert r.status_code == 201
        data = r.json()
        assert data["plant_id"] == plant_id
        assert data["planted_date"] == "2026-05-01"
        assert data["shape"] == "circle"
        assert data["x_inches"] == 3.0
        assert data["y_inches"] == 4.0
        assert data["width_inches"] == 14.0
        assert data["height_inches"] == 14.0
        assert data["notes"] == "South-facing patio"

    def test_plant_name_in_response(self):
        token = _register_and_login("alice")
        plant_id = _seed_plant_id("Tomatoes")
        r = _create_container(token, plant_id=plant_id)
        assert r.status_code == 201
        assert r.json()["plant_name"] == "Tomatoes"

    def test_no_plant_name_when_no_plant(self):
        token = _register_and_login("alice")
        r = _create_container(token)
        assert r.status_code == 201
        assert r.json()["plant_id"] is None
        assert r.json()["plant_name"] is None

    def test_name_whitespace_stripped(self):
        token = _register_and_login("alice")
        r = _create_container(token, name="  My Pot  ")
        assert r.status_code == 201
        assert r.json()["name"] == "My Pot"

    def test_name_too_long_returns_422(self):
        token = _register_and_login("alice")
        r = _create_container(token, name="x" * 201)
        assert r.status_code == 422

    def test_name_blank_after_strip_returns_422(self):
        token = _register_and_login("alice")
        r = _create_container(token, name="   ")
        assert r.status_code == 422

    def test_notes_too_long_returns_422(self):
        token = _register_and_login("alice")
        r = _create_container(token, notes="x" * 2001)
        assert r.status_code == 422

    def test_invalid_shape_returns_422(self):
        token = _register_and_login("alice")
        r = _create_container(token, shape="triangle")
        assert r.status_code == 422

    def test_zero_width_returns_422(self):
        token = _register_and_login("alice")
        r = _create_container(token, width_inches=0.0)
        assert r.status_code == 422

    def test_planted_date_without_plant_returns_422(self):
        token = _register_and_login("alice")
        r = _create_container(token, planted_date="2026-05-01")
        assert r.status_code == 422

    def test_invalid_plant_id_returns_404(self):
        token = _register_and_login("alice")
        r = _create_container(token, plant_id=99999)
        assert r.status_code == 404

    def test_requires_auth(self):
        client.cookies.clear()
        r = client.post("/containers", json={"name": "Pot", "width_inches": 12.0, "height_inches": 12.0})
        assert r.status_code == 401


# ── Container List ────────────────────────────────────────────────────────────

class TestListContainers:
    def test_empty_list_for_new_user(self):
        token = _register_and_login("alice")
        r = client.get("/containers", **_auth(token))
        assert r.status_code == 200
        assert r.json() == []

    def test_returns_created_containers(self):
        token = _register_and_login("alice")
        _create_container(token, name="Pot 1")
        _create_container(token, name="Pot 2")
        r = client.get("/containers", **_auth(token))
        assert r.status_code == 200
        assert len(r.json()) == 2

    def test_only_own_containers(self):
        token_a = _register_and_login("alice")
        token_b = _register_and_login("bob")
        _create_container(token_a, name="Alice's Pot")
        _create_container(token_b, name="Bob's Pot")

        r_a = client.get("/containers", **_auth(token_a))
        r_b = client.get("/containers", **_auth(token_b))

        assert len(r_a.json()) == 1
        assert r_a.json()[0]["name"] == "Alice's Pot"
        assert len(r_b.json()) == 1
        assert r_b.json()[0]["name"] == "Bob's Pot"

    def test_requires_auth(self):
        r = client.get("/containers")
        assert r.status_code == 401


# ── Container Update ──────────────────────────────────────────────────────────

class TestUpdateContainer:
    def _setup(self, username="alice"):
        token = _register_and_login(username)
        cid = _create_container(token).json()["id"]
        return token, cid

    def test_update_name(self):
        token, cid = self._setup()
        r = client.put(f"/containers/{cid}", json={"name": "New Name"}, **_auth(token))
        assert r.status_code == 200
        assert r.json()["name"] == "New Name"

    def test_update_position(self):
        token, cid = self._setup()
        r = client.put(
            f"/containers/{cid}",
            json={"x_inches": 5.0, "y_inches": 6.0},
            **_auth(token),
        )
        assert r.status_code == 200
        assert r.json()["x_inches"] == 5.0
        assert r.json()["y_inches"] == 6.0

    def test_update_plant(self):
        token, cid = self._setup()
        plant_id = _seed_plant_id()
        r = client.put(
            f"/containers/{cid}",
            json={"plant_id": plant_id, "planted_date": "2026-05-01"},
            **_auth(token),
        )
        assert r.status_code == 200
        assert r.json()["plant_id"] == plant_id
        assert r.json()["planted_date"] == "2026-05-01"

    def test_remove_plant(self):
        token = _register_and_login("alice")
        plant_id = _seed_plant_id()
        cid = _create_container(token, plant_id=plant_id, planted_date="2026-05-01").json()["id"]
        r = client.put(
            f"/containers/{cid}",
            json={"plant_id": None, "planted_date": None},
            **_auth(token),
        )
        assert r.status_code == 200
        assert r.json()["plant_id"] is None
        assert r.json()["planted_date"] is None

    def test_empty_body_leaves_container_unchanged(self):
        token, cid = self._setup()
        original = client.get("/containers", **_auth(token)).json()[0]
        r = client.put(f"/containers/{cid}", json={}, **_auth(token))
        assert r.status_code == 200
        assert r.json()["name"] == original["name"]
        assert r.json()["x_inches"] == original["x_inches"]

    def test_planted_date_without_plant_returns_422(self):
        token, cid = self._setup()  # no plant on this container
        r = client.put(
            f"/containers/{cid}",
            json={"planted_date": "2026-05-01"},
            **_auth(token),
        )
        assert r.status_code == 422

    def test_invalid_plant_id_returns_404(self):
        token, cid = self._setup()
        r = client.put(f"/containers/{cid}", json={"plant_id": 99999}, **_auth(token))
        assert r.status_code == 404

    def test_cannot_update_other_users_container(self):
        token_a = _register_and_login("alice")
        token_b = _register_and_login("bob")
        cid = _create_container(token_a).json()["id"]
        r = client.put(f"/containers/{cid}", json={"name": "Hijacked"}, **_auth(token_b))
        assert r.status_code == 404

    def test_unknown_container_returns_404(self):
        token = _register_and_login("alice")
        r = client.put("/containers/99999", json={"name": "X"}, **_auth(token))
        assert r.status_code == 404

    def test_requires_auth(self):
        client.cookies.clear()
        r = client.put("/containers/1", json={"name": "X"})
        assert r.status_code == 401


# ── Container Delete ──────────────────────────────────────────────────────────

class TestDeleteContainer:
    def _setup(self, username="alice"):
        token = _register_and_login(username)
        cid = _create_container(token).json()["id"]
        return token, cid

    def test_delete_returns_204(self):
        token, cid = self._setup()
        r = client.delete(f"/containers/{cid}", **_auth(token))
        assert r.status_code == 204

    def test_deleted_container_not_in_list(self):
        token, cid = self._setup()
        client.delete(f"/containers/{cid}", **_auth(token))
        r = client.get("/containers", **_auth(token))
        assert r.json() == []

    def test_cannot_delete_other_users_container(self):
        token_a = _register_and_login("alice")
        token_b = _register_and_login("bob")
        cid = _create_container(token_a).json()["id"]
        r = client.delete(f"/containers/{cid}", **_auth(token_b))
        assert r.status_code == 404

    def test_unknown_container_returns_404(self):
        token = _register_and_login("alice")
        r = client.delete("/containers/99999", **_auth(token))
        assert r.status_code == 404

    def test_requires_auth(self):
        client.cookies.clear()
        r = client.delete("/containers/1")
        assert r.status_code == 401
