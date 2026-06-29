"""
Tests for Step 9 — Moisture Input API.

Covers:
- Submit reading: valid values, explicit read_at, source tag
- Validation: moisture_pct out of range (< 0, > 100)
- List readings: empty, multiple, ordering (newest first), limit param
- Latest reading: no readings returns null, returns most recent by read_at
- Auth: unauthenticated requests rejected
- Ownership isolation: user B cannot access user A's bed readings
- Cascade delete: deleting a bed removes its readings
- Sensor abstraction: source_name from active sensor is stored on the reading
"""
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import app
from app.seed.plants import seed_plants
from app.sensors import set_sensor
from app.sensors.manual import ManualSensor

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
    # Reset sensor to ManualSensor after each test
    set_sensor(ManualSensor())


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


def _make_bed(token: str, name: str = "Test Bed") -> int:
    r = client.post("/beds", json={"name": name, "width_inches": 48.0, "height_inches": 48.0}, **_auth(token))
    assert r.status_code == 201
    return r.json()["id"]


def _submit(token: str, bed_id: int, pct: float, read_at: str | None = None) -> dict:
    body: dict = {"moisture_pct": pct}
    if read_at is not None:
        body["read_at"] = read_at
    r = client.post(f"/beds/{bed_id}/moisture", json=body, **_auth(token))
    return r


# ── Submit reading ─────────────────────────────────────────────────────────────

def test_submit_valid_reading():
    tok = _register_and_login("moist_user1")
    bed_id = _make_bed(tok)
    r = _submit(tok, bed_id, 55.0)
    assert r.status_code == 201
    data = r.json()
    assert data["moisture_pct"] == 55.0
    assert data["bed_id"] == bed_id
    assert data["source"] == "manual"
    assert "read_at" in data
    assert "created_at" in data


def test_submit_boundary_values():
    tok = _register_and_login("moist_user2")
    bed_id = _make_bed(tok)
    assert _submit(tok, bed_id, 0.0).status_code == 201
    assert _submit(tok, bed_id, 100.0).status_code == 201


def test_submit_with_explicit_read_at():
    tok = _register_and_login("moist_user3")
    bed_id = _make_bed(tok)
    ts = "2025-06-01T08:00:00+00:00"
    r = _submit(tok, bed_id, 42.5, read_at=ts)
    assert r.status_code == 201
    # read_at stored and returned
    assert "2025-06-01" in r.json()["read_at"]


def test_submit_defaults_read_at_to_now():
    tok = _register_and_login("moist_user4")
    bed_id = _make_bed(tok)
    r = _submit(tok, bed_id, 60.0)
    assert r.status_code == 201
    read_at = datetime.fromisoformat(r.json()["read_at"])
    # SQLite returns tz-naive; normalise before comparing
    if read_at.tzinfo is None:
        read_at = read_at.replace(tzinfo=timezone.utc)
    now = datetime.now(timezone.utc)
    assert abs((now - read_at).total_seconds()) < 10


def test_submit_invalid_pct_below_zero():
    tok = _register_and_login("moist_user5")
    bed_id = _make_bed(tok)
    r = _submit(tok, bed_id, -1.0)
    assert r.status_code == 422


def test_submit_invalid_pct_above_100():
    tok = _register_and_login("moist_user6")
    bed_id = _make_bed(tok)
    r = _submit(tok, bed_id, 100.1)
    assert r.status_code == 422


def test_submit_unauthenticated():
    tok = _register_and_login("moist_user7")
    bed_id = _make_bed(tok)
    client.cookies.clear()
    r = client.post(f"/beds/{bed_id}/moisture", json={"moisture_pct": 50.0})
    assert r.status_code == 401


def test_submit_wrong_bed():
    tok = _register_and_login("moist_user8")
    r = client.post("/beds/99999/moisture", json={"moisture_pct": 50.0}, **_auth(tok))
    assert r.status_code == 404


# ── List readings ─────────────────────────────────────────────────────────────

def test_list_readings_empty():
    tok = _register_and_login("moist_user9")
    bed_id = _make_bed(tok)
    r = client.get(f"/beds/{bed_id}/moisture", **_auth(tok))
    assert r.status_code == 200
    assert r.json() == []


def test_list_readings_multiple_ordered_newest_first():
    tok = _register_and_login("moist_user10")
    bed_id = _make_bed(tok)
    now = datetime.now(timezone.utc)
    ts_old = (now - timedelta(hours=2)).isoformat()
    ts_mid = (now - timedelta(hours=1)).isoformat()
    ts_new = now.isoformat()
    _submit(tok, bed_id, 30.0, read_at=ts_old)
    _submit(tok, bed_id, 50.0, read_at=ts_mid)
    _submit(tok, bed_id, 70.0, read_at=ts_new)
    r = client.get(f"/beds/{bed_id}/moisture", **_auth(tok))
    assert r.status_code == 200
    data = r.json()
    assert len(data) == 3
    assert data[0]["moisture_pct"] == 70.0
    assert data[1]["moisture_pct"] == 50.0
    assert data[2]["moisture_pct"] == 30.0


def test_list_readings_limit():
    tok = _register_and_login("moist_user11")
    bed_id = _make_bed(tok)
    for i in range(5):
        _submit(tok, bed_id, float(i * 10))
    r = client.get(f"/beds/{bed_id}/moisture?limit=3", **_auth(tok))
    assert r.status_code == 200
    assert len(r.json()) == 3


def test_list_readings_unauthenticated():
    tok = _register_and_login("moist_user12")
    bed_id = _make_bed(tok)
    client.cookies.clear()
    r = client.get(f"/beds/{bed_id}/moisture")
    assert r.status_code == 401


# ── Latest reading ─────────────────────────────────────────────────────────────

def test_latest_no_readings():
    tok = _register_and_login("moist_user13")
    bed_id = _make_bed(tok)
    r = client.get(f"/beds/{bed_id}/moisture/latest", **_auth(tok))
    assert r.status_code == 200
    assert r.json() is None


def test_latest_returns_most_recent_by_read_at():
    tok = _register_and_login("moist_user14")
    bed_id = _make_bed(tok)
    now = datetime.now(timezone.utc)
    ts_old = (now - timedelta(hours=3)).isoformat()
    ts_new = (now - timedelta(hours=1)).isoformat()
    # Submit older one second, then newer one first — submission order shouldn't matter
    _submit(tok, bed_id, 20.0, read_at=ts_new)
    _submit(tok, bed_id, 10.0, read_at=ts_old)
    r = client.get(f"/beds/{bed_id}/moisture/latest", **_auth(tok))
    assert r.status_code == 200
    assert r.json()["moisture_pct"] == 20.0


def test_latest_unauthenticated():
    tok = _register_and_login("moist_user15")
    bed_id = _make_bed(tok)
    client.cookies.clear()
    r = client.get(f"/beds/{bed_id}/moisture/latest")
    assert r.status_code == 401


# ── Ownership isolation ────────────────────────────────────────────────────────

def test_other_user_cannot_submit_to_foreign_bed():
    tok_a = _register_and_login("moist_alice1")
    tok_b = _register_and_login("moist_bob1")
    bed_id = _make_bed(tok_a)
    r = _submit(tok_b, bed_id, 50.0)
    assert r.status_code == 404


def test_other_user_cannot_list_foreign_bed_readings():
    tok_a = _register_and_login("moist_alice2")
    tok_b = _register_and_login("moist_bob2")
    bed_id = _make_bed(tok_a)
    _submit(tok_a, bed_id, 50.0)
    r = client.get(f"/beds/{bed_id}/moisture", **_auth(tok_b))
    assert r.status_code == 404


def test_other_user_cannot_get_latest_from_foreign_bed():
    tok_a = _register_and_login("moist_alice3")
    tok_b = _register_and_login("moist_bob3")
    bed_id = _make_bed(tok_a)
    r = client.get(f"/beds/{bed_id}/moisture/latest", **_auth(tok_b))
    assert r.status_code == 404


# ── Cascade delete ─────────────────────────────────────────────────────────────

def test_readings_cascade_on_bed_delete():
    tok = _register_and_login("moist_user16")
    bed_id = _make_bed(tok)
    _submit(tok, bed_id, 45.0)
    _submit(tok, bed_id, 55.0)
    # Delete the bed
    client.delete(f"/beds/{bed_id}", **_auth(tok))
    # Recreate a bed to verify old readings are gone (DB-level cascade)
    new_bed_id = _make_bed(tok, "New Bed")
    r = client.get(f"/beds/{new_bed_id}/moisture", **_auth(tok))
    assert r.status_code == 200
    assert r.json() == []


# ── Sensor abstraction ────────────────────────────────────────────────────────

def test_source_name_from_active_sensor():
    """Source stored on reading reflects get_sensor().source_name."""
    from app.sensors.base import MoistureSensor

    class FakeSensor(MoistureSensor):
        async def read(self, bed_id: int) -> float | None:
            return None

        @property
        def source_name(self) -> str:
            return "test_ble"

    set_sensor(FakeSensor())
    tok = _register_and_login("moist_user17")
    bed_id = _make_bed(tok)
    r = _submit(tok, bed_id, 60.0)
    assert r.status_code == 201
    assert r.json()["source"] == "test_ble"


def test_manual_sensor_read_returns_none():
    """ManualSensor.read() always returns None — values come from API."""
    import asyncio
    sensor = ManualSensor()
    assert asyncio.run(sensor.read(1)) is None
    assert sensor.source_name == "manual"


def test_submit_future_read_at_rejected():
    """read_at more than 5 minutes in the future must be rejected with 422."""
    tok = _register_and_login("moist_future1")
    bed_id = _make_bed(tok)
    future_ts = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
    r = _submit(tok, bed_id, 50.0, read_at=future_ts)
    assert r.status_code == 422


def test_list_readings_limit_too_high_rejected():
    """limit > 500 must be rejected with 422."""
    tok = _register_and_login("moist_limituser1")
    bed_id = _make_bed(tok)
    r = client.get(f"/beds/{bed_id}/moisture?limit=501", **_auth(tok))
    assert r.status_code == 422


def test_list_readings_limit_zero_rejected():
    """limit=0 must be rejected with 422 (ge=1)."""
    tok = _register_and_login("moist_limituser2")
    bed_id = _make_bed(tok)
    r = client.get(f"/beds/{bed_id}/moisture?limit=0", **_auth(tok))
    assert r.status_code == 422
