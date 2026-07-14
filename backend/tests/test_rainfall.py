"""
Tests for the Rainfall Log API.

Covers:
- Submit log: valid values, explicit logged_at, source tag
- Validation: rainfall_in below zero
- List logs: empty, multiple, ordering (newest first), limit param
- Auth: unauthenticated requests rejected
- Ownership isolation: user B cannot access user A's bed logs
- Cascade delete: deleting a bed removes its logs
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


def _make_bed(token: str, name: str = "Test Bed") -> int:
    r = client.post("/beds", json={"name": name, "width_inches": 48.0, "height_inches": 48.0}, **_auth(token))
    assert r.status_code == 201
    return r.json()["id"]


def _submit(token: str, bed_id: int, rainfall_in: float, logged_at: str | None = None) -> dict:
    body: dict = {"rainfall_in": rainfall_in}
    if logged_at is not None:
        body["logged_at"] = logged_at
    r = client.post(f"/beds/{bed_id}/rainfall", json=body, **_auth(token))
    return r


# ── Submit log ──────────────────────────────────────────────────────────────────

def test_submit_valid_log():
    tok = _register_and_login("rain_user1")
    bed_id = _make_bed(tok)
    r = _submit(tok, bed_id, 0.5)
    assert r.status_code == 201
    data = r.json()
    assert data["rainfall_in"] == 0.5
    assert data["bed_id"] == bed_id
    assert data["source"] == "manual"
    assert "logged_at" in data
    assert "created_at" in data


def test_submit_boundary_value_zero():
    tok = _register_and_login("rain_user2")
    bed_id = _make_bed(tok)
    assert _submit(tok, bed_id, 0.0).status_code == 201


def test_submit_with_explicit_logged_at():
    tok = _register_and_login("rain_user3")
    bed_id = _make_bed(tok)
    ts = "2025-06-01T08:00:00+00:00"
    r = _submit(tok, bed_id, 1.25, logged_at=ts)
    assert r.status_code == 201
    assert "2025-06-01" in r.json()["logged_at"]


def test_submit_defaults_logged_at_to_now():
    tok = _register_and_login("rain_user4")
    bed_id = _make_bed(tok)
    r = _submit(tok, bed_id, 0.75)
    assert r.status_code == 201
    logged_at = datetime.fromisoformat(r.json()["logged_at"])
    # SQLite returns tz-naive; normalise before comparing
    if logged_at.tzinfo is None:
        logged_at = logged_at.replace(tzinfo=timezone.utc)
    now = datetime.now(timezone.utc)
    assert abs((now - logged_at).total_seconds()) < 10


def test_submit_invalid_rainfall_below_zero():
    tok = _register_and_login("rain_user5")
    bed_id = _make_bed(tok)
    r = _submit(tok, bed_id, -0.1)
    assert r.status_code == 422


def test_submit_unauthenticated():
    tok = _register_and_login("rain_user6")
    bed_id = _make_bed(tok)
    client.cookies.clear()
    r = client.post(f"/beds/{bed_id}/rainfall", json={"rainfall_in": 0.5})
    assert r.status_code == 401


def test_submit_wrong_bed():
    tok = _register_and_login("rain_user7")
    r = client.post("/beds/99999/rainfall", json={"rainfall_in": 0.5}, **_auth(tok))
    assert r.status_code == 404


# ── List logs ─────────────────────────────────────────────────────────────────

def test_list_logs_empty():
    tok = _register_and_login("rain_user8")
    bed_id = _make_bed(tok)
    r = client.get(f"/beds/{bed_id}/rainfall", **_auth(tok))
    assert r.status_code == 200
    assert r.json() == []


def test_list_logs_multiple_ordered_newest_first():
    tok = _register_and_login("rain_user9")
    bed_id = _make_bed(tok)
    now = datetime.now(timezone.utc)
    ts_old = (now - timedelta(hours=2)).isoformat()
    ts_mid = (now - timedelta(hours=1)).isoformat()
    ts_new = now.isoformat()
    _submit(tok, bed_id, 0.1, logged_at=ts_old)
    _submit(tok, bed_id, 0.2, logged_at=ts_mid)
    _submit(tok, bed_id, 0.3, logged_at=ts_new)
    r = client.get(f"/beds/{bed_id}/rainfall", **_auth(tok))
    assert r.status_code == 200
    data = r.json()
    assert len(data) == 3
    assert data[0]["rainfall_in"] == 0.3
    assert data[1]["rainfall_in"] == 0.2
    assert data[2]["rainfall_in"] == 0.1


def test_list_logs_limit():
    tok = _register_and_login("rain_user10")
    bed_id = _make_bed(tok)
    for i in range(5):
        _submit(tok, bed_id, float(i) * 0.1)
    r = client.get(f"/beds/{bed_id}/rainfall?limit=3", **_auth(tok))
    assert r.status_code == 200
    assert len(r.json()) == 3


def test_list_logs_unauthenticated():
    tok = _register_and_login("rain_user11")
    bed_id = _make_bed(tok)
    client.cookies.clear()
    r = client.get(f"/beds/{bed_id}/rainfall")
    assert r.status_code == 401


def test_list_logs_limit_too_high_rejected():
    """limit > 500 must be rejected with 422."""
    tok = _register_and_login("rain_limituser1")
    bed_id = _make_bed(tok)
    r = client.get(f"/beds/{bed_id}/rainfall?limit=501", **_auth(tok))
    assert r.status_code == 422


def test_list_logs_limit_zero_rejected():
    """limit=0 must be rejected with 422 (ge=1)."""
    tok = _register_and_login("rain_limituser2")
    bed_id = _make_bed(tok)
    r = client.get(f"/beds/{bed_id}/rainfall?limit=0", **_auth(tok))
    assert r.status_code == 422


# ── Ownership isolation ────────────────────────────────────────────────────────

def test_other_user_cannot_submit_to_foreign_bed():
    tok_a = _register_and_login("rain_alice1")
    tok_b = _register_and_login("rain_bob1")
    bed_id = _make_bed(tok_a)
    r = _submit(tok_b, bed_id, 0.5)
    assert r.status_code == 404


def test_other_user_cannot_list_foreign_bed_logs():
    tok_a = _register_and_login("rain_alice2")
    tok_b = _register_and_login("rain_bob2")
    bed_id = _make_bed(tok_a)
    _submit(tok_a, bed_id, 0.5)
    r = client.get(f"/beds/{bed_id}/rainfall", **_auth(tok_b))
    assert r.status_code == 404


# ── Cascade delete ─────────────────────────────────────────────────────────────

def test_logs_cascade_on_bed_delete():
    tok = _register_and_login("rain_user12")
    bed_id = _make_bed(tok)
    _submit(tok, bed_id, 0.4)
    _submit(tok, bed_id, 0.6)
    # Delete the bed
    client.delete(f"/beds/{bed_id}", **_auth(tok))
    # Recreate a bed to verify old logs are gone (DB-level cascade)
    new_bed_id = _make_bed(tok, "New Bed")
    r = client.get(f"/beds/{new_bed_id}/rainfall", **_auth(tok))
    assert r.status_code == 200
    assert r.json() == []


def test_submit_future_logged_at_rejected():
    """logged_at more than 5 minutes in the future must be rejected with 422."""
    tok = _register_and_login("rain_future1")
    bed_id = _make_bed(tok)
    future_ts = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
    r = _submit(tok, bed_id, 0.5, logged_at=future_ts)
    assert r.status_code == 422
