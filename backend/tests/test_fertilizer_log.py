"""
Tests for Step 13 — Fertilizer Log API.

Covers:
- Auth enforcement (401 without token)
- Create log with required fields only
- Create log with all optional fields
- Empty product_name rejected (422)
- Negative quantity rejected (422)
- List returns entries newest-first (by applied_date desc)
- List returns empty list when no logs exist
- Delete removes the log (204)
- Delete unknown log_id returns 404
- Delete log belonging to a different placement returns 404
- User isolation: another user cannot access a different user's bed
- 404 for non-existent bed
- 404 for non-existent placement
- 404 for placement in a different bed
- Recommendation engine reads most recent log (service-level check via /recommendations)
"""
import pytest
from datetime import date, datetime, timezone, timedelta
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import app
from app.schemas.weather import WeatherResponse
from app.seed.plants import seed_plants
from app.weather.cache import get_weather_cache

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
    get_weather_cache().invalidate_all()
    yield
    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=_TEST_ENGINE)


client = TestClient(app, raise_server_exceptions=False)
_PASSWORD = "GardenPass1"
_NO_WEATHER = WeatherResponse(available=False, reason="no_key")


def _register_and_login(username: str = "gardener") -> dict:
    client.post("/auth/register", json={"username": username, "password": _PASSWORD})
    r = client.post("/auth/login", json={"username": username, "password": _PASSWORD})
    return {
        "cookies": {"access_token": r.cookies["access_token"], "csrf_token": r.cookies["csrf_token"]},
        "headers": {"X-CSRF-Token": r.cookies["csrf_token"]},
    }


def _create_bed(headers: dict, name: str = "Raised Bed 1") -> int:
    r = client.post("/beds", json={"name": name, "width_inches": 48.0, "height_inches": 48.0}, **headers)
    assert r.status_code == 201
    return r.json()["id"]


def _plant_id(headers: dict, name: str = "Tomatoes") -> int:
    r = client.get("/plants", **headers)
    return next(p["id"] for p in r.json() if p["name"] == name)


def _create_placement(headers: dict, bed_id: int, plant_id: int) -> int:
    r = client.post(
        f"/beds/{bed_id}/placements",
        json={
            "plant_id": plant_id,
            "x_inches": 0.0,
            "y_inches": 0.0,
            "width_inches": 12.0,
            "height_inches": 12.0,
            "planted_date": "2026-01-01",
        },
        **headers,
    )
    assert r.status_code == 201
    return r.json()["id"]


def _log_url(bed_id: int, placement_id: int) -> str:
    return f"/beds/{bed_id}/placements/{placement_id}/fertilizer-logs"


def _create_log(
    headers: dict,
    bed_id: int,
    placement_id: int,
    applied_date: str = "2026-06-01",
    product_name: str = "Tomato-tone",
    **extra,
) -> dict:
    body = {"applied_date": applied_date, "product_name": product_name, **extra}
    r = client.post(_log_url(bed_id, placement_id), json=body, **headers)
    assert r.status_code == 201, r.text
    return r.json()


# ─────────────────────────────────────────────────────────────────────────────
# Auth
# ─────────────────────────────────────────────────────────────────────────────

class TestAuth:
    def _setup(self) -> tuple[dict, int, int]:
        h = _register_and_login()
        bid = _create_bed(h)
        pid = _create_placement(h, bid, _plant_id(h))
        return h, bid, pid

    def test_create_requires_auth(self):
        h, bid, pid = self._setup()
        client.cookies.clear()
        r = client.post(_log_url(bid, pid), json={"applied_date": "2026-06-01", "product_name": "X"})
        assert r.status_code == 401

    def test_list_requires_auth(self):
        h, bid, pid = self._setup()
        client.cookies.clear()
        r = client.get(_log_url(bid, pid))
        assert r.status_code == 401

    def test_delete_requires_auth(self):
        h, bid, pid = self._setup()
        log = _create_log(h, bid, pid)
        client.cookies.clear()
        r = client.delete(f"{_log_url(bid, pid)}/{log['id']}")
        assert r.status_code == 401


# ─────────────────────────────────────────────────────────────────────────────
# Create
# ─────────────────────────────────────────────────────────────────────────────

class TestCreate:
    def setup_method(self):
        self.h = _register_and_login()
        self.bid = _create_bed(self.h)
        self.pid = _create_placement(self.h, self.bid, _plant_id(self.h))

    def test_create_required_fields_only(self):
        r = client.post(
            _log_url(self.bid, self.pid),
            json={"applied_date": "2026-06-15", "product_name": "Tomato-tone"},
            **self.h,
        )
        assert r.status_code == 201
        body = r.json()
        assert body["applied_date"] == "2026-06-15"
        assert body["product_name"] == "Tomato-tone"
        assert body["quantity"] is None
        assert body["unit"] is None
        assert body["notes"] is None
        assert body["placement_id"] == self.pid
        assert "id" in body
        assert "created_at" in body

    def test_create_with_all_optional_fields(self):
        r = client.post(
            _log_url(self.bid, self.pid),
            json={
                "applied_date": "2026-06-15",
                "product_name": "Fish & Kelp",
                "quantity": 2.5,
                "unit": "tbsp",
                "notes": "Diluted 1:4 in water",
            },
            **self.h,
        )
        assert r.status_code == 201
        body = r.json()
        assert body["quantity"] == 2.5
        assert body["unit"] == "tbsp"
        assert body["notes"] == "Diluted 1:4 in water"

    def test_create_strips_whitespace_from_product_name(self):
        r = client.post(
            _log_url(self.bid, self.pid),
            json={"applied_date": "2026-06-15", "product_name": "  Osmocote  "},
            **self.h,
        )
        assert r.status_code == 201
        assert r.json()["product_name"] == "Osmocote"

    def test_empty_product_name_rejected(self):
        r = client.post(
            _log_url(self.bid, self.pid),
            json={"applied_date": "2026-06-15", "product_name": ""},
            **self.h,
        )
        assert r.status_code == 422

    def test_whitespace_only_product_name_rejected(self):
        r = client.post(
            _log_url(self.bid, self.pid),
            json={"applied_date": "2026-06-15", "product_name": "   "},
            **self.h,
        )
        assert r.status_code == 422

    def test_missing_applied_date_rejected(self):
        r = client.post(
            _log_url(self.bid, self.pid),
            json={"product_name": "Tomato-tone"},
            **self.h,
        )
        assert r.status_code == 422

    def test_negative_quantity_rejected(self):
        r = client.post(
            _log_url(self.bid, self.pid),
            json={"applied_date": "2026-06-15", "product_name": "X", "quantity": -1},
            **self.h,
        )
        assert r.status_code == 422

    def test_zero_quantity_rejected(self):
        r = client.post(
            _log_url(self.bid, self.pid),
            json={"applied_date": "2026-06-15", "product_name": "X", "quantity": 0},
            **self.h,
        )
        assert r.status_code == 422

    def test_product_name_too_long_rejected(self):
        r = client.post(
            _log_url(self.bid, self.pid),
            json={"applied_date": "2026-06-15", "product_name": "X" * 201},
            **self.h,
        )
        assert r.status_code == 422


# ─────────────────────────────────────────────────────────────────────────────
# List
# ─────────────────────────────────────────────────────────────────────────────

class TestList:
    def setup_method(self):
        self.h = _register_and_login()
        self.bid = _create_bed(self.h)
        self.pid = _create_placement(self.h, self.bid, _plant_id(self.h))

    def test_list_empty(self):
        r = client.get(_log_url(self.bid, self.pid), **self.h)
        assert r.status_code == 200
        assert r.json() == []

    def test_list_returns_all_logs(self):
        _create_log(self.h, self.bid, self.pid, applied_date="2026-06-01")
        _create_log(self.h, self.bid, self.pid, applied_date="2026-06-15")
        r = client.get(_log_url(self.bid, self.pid), **self.h)
        assert r.status_code == 200
        assert len(r.json()) == 2

    def test_list_newest_first(self):
        _create_log(self.h, self.bid, self.pid, applied_date="2026-05-01", product_name="Old")
        _create_log(self.h, self.bid, self.pid, applied_date="2026-06-15", product_name="New")
        r = client.get(_log_url(self.bid, self.pid), **self.h)
        assert r.status_code == 200
        logs = r.json()
        assert logs[0]["product_name"] == "New"
        assert logs[1]["product_name"] == "Old"

    def test_list_response_fields(self):
        _create_log(self.h, self.bid, self.pid, quantity=1.5, unit="oz", notes="Test note")
        r = client.get(_log_url(self.bid, self.pid), **self.h)
        log = r.json()[0]
        assert set(log.keys()) >= {
            "id", "placement_id", "applied_date", "product_name",
            "quantity", "unit", "notes", "created_at",
        }
        assert log["quantity"] == 1.5
        assert log["unit"] == "oz"
        assert log["notes"] == "Test note"

    def test_logs_isolated_per_placement(self):
        # Create a second placement (different spot) and add a log to it
        r = client.post(
            f"/beds/{self.bid}/placements",
            json={
                "plant_id": _plant_id(self.h, "Spinach"),
                "x_inches": 24.0, "y_inches": 0.0,
                "width_inches": 12.0, "height_inches": 12.0,
                "planted_date": "2026-01-01",
            },
            **self.h,
        )
        assert r.status_code == 201
        pid2 = r.json()["id"]
        _create_log(self.h, self.bid, self.pid)
        _create_log(self.h, self.bid, pid2, product_name="Spinach fert")

        r1 = client.get(_log_url(self.bid, self.pid), **self.h)
        r2 = client.get(_log_url(self.bid, pid2), **self.h)
        # Each placement sees only its own logs
        assert len(r1.json()) == 1
        assert len(r2.json()) == 1
        assert r1.json()[0]["product_name"] == "Tomato-tone"
        assert r2.json()[0]["product_name"] == "Spinach fert"


# ─────────────────────────────────────────────────────────────────────────────
# Delete
# ─────────────────────────────────────────────────────────────────────────────

class TestDelete:
    def setup_method(self):
        self.h = _register_and_login()
        self.bid = _create_bed(self.h)
        self.pid = _create_placement(self.h, self.bid, _plant_id(self.h))

    def test_delete_returns_204(self):
        log = _create_log(self.h, self.bid, self.pid)
        r = client.delete(f"{_log_url(self.bid, self.pid)}/{log['id']}", **self.h)
        assert r.status_code == 204

    def test_delete_removes_from_list(self):
        log = _create_log(self.h, self.bid, self.pid)
        client.delete(f"{_log_url(self.bid, self.pid)}/{log['id']}", **self.h)
        r = client.get(_log_url(self.bid, self.pid), **self.h)
        assert r.json() == []

    def test_delete_nonexistent_log_is_404(self):
        r = client.delete(f"{_log_url(self.bid, self.pid)}/99999", **self.h)
        assert r.status_code == 404

    def test_delete_log_from_wrong_placement_is_404(self):
        # Create a second placement (different spot) and a log for it; try to delete via first
        r = client.post(
            f"/beds/{self.bid}/placements",
            json={
                "plant_id": _plant_id(self.h, "Spinach"),
                "x_inches": 24.0, "y_inches": 0.0,
                "width_inches": 12.0, "height_inches": 12.0,
                "planted_date": "2026-01-01",
            },
            **self.h,
        )
        assert r.status_code == 201
        pid2 = r.json()["id"]
        log2 = _create_log(self.h, self.bid, pid2, product_name="Spinach fert")
        r = client.delete(
            f"{_log_url(self.bid, self.pid)}/{log2['id']}", **self.h
        )
        assert r.status_code == 404


# ─────────────────────────────────────────────────────────────────────────────
# 404 for non-existent resources
# ─────────────────────────────────────────────────────────────────────────────

class TestNotFound:
    def setup_method(self):
        self.h = _register_and_login()
        self.bid = _create_bed(self.h)
        self.pid = _create_placement(self.h, self.bid, _plant_id(self.h))

    def test_create_nonexistent_bed(self):
        r = client.post(
            _log_url(99999, self.pid),
            json={"applied_date": "2026-06-01", "product_name": "X"},
            **self.h,
        )
        assert r.status_code == 404

    def test_create_nonexistent_placement(self):
        r = client.post(
            _log_url(self.bid, 99999),
            json={"applied_date": "2026-06-01", "product_name": "X"},
            **self.h,
        )
        assert r.status_code == 404

    def test_list_nonexistent_bed(self):
        r = client.get(_log_url(99999, self.pid), **self.h)
        assert r.status_code == 404

    def test_list_nonexistent_placement(self):
        r = client.get(_log_url(self.bid, 99999), **self.h)
        assert r.status_code == 404

    def test_placement_belonging_to_different_bed(self):
        # Create a second bed and placement; use wrong bed_id to access it
        bid2 = _create_bed(self.h, "Bed 2")
        pid2 = _create_placement(self.h, bid2, _plant_id(self.h, "Spinach"))
        r = client.get(_log_url(self.bid, pid2), **self.h)
        assert r.status_code == 404


# ─────────────────────────────────────────────────────────────────────────────
# User isolation
# ─────────────────────────────────────────────────────────────────────────────

class TestUserIsolation:
    def test_cannot_create_log_in_another_users_bed(self):
        h_alice = _register_and_login("alice")
        h_bob = _register_and_login("bob")
        bid = _create_bed(h_alice)
        pid = _create_placement(h_alice, bid, _plant_id(h_alice))
        r = client.post(
            _log_url(bid, pid),
            json={"applied_date": "2026-06-01", "product_name": "X"},
            **h_bob,
        )
        assert r.status_code == 404

    def test_cannot_list_logs_in_another_users_bed(self):
        h_alice = _register_and_login("alice")
        h_bob = _register_and_login("bob")
        bid = _create_bed(h_alice)
        pid = _create_placement(h_alice, bid, _plant_id(h_alice))
        _create_log(h_alice, bid, pid)
        r = client.get(_log_url(bid, pid), **h_bob)
        assert r.status_code == 404

    def test_cannot_delete_log_in_another_users_bed(self):
        h_alice = _register_and_login("alice")
        h_bob = _register_and_login("bob")
        bid = _create_bed(h_alice)
        pid = _create_placement(h_alice, bid, _plant_id(h_alice))
        log = _create_log(h_alice, bid, pid)
        r = client.delete(f"{_log_url(bid, pid)}/{log['id']}", **h_bob)
        assert r.status_code == 404


# ─────────────────────────────────────────────────────────────────────────────
# Recommendation engine reads fertilizer logs
# ─────────────────────────────────────────────────────────────────────────────

class TestRecommendationIntegration:
    def setup_method(self):
        self.h = _register_and_login()
        self.bid = _create_bed(self.h)
        # Tomatoes: fertilizer_interval_days=14
        self.pid = _create_placement(self.h, self.bid, _plant_id(self.h, "Tomatoes"))
        # Post adequate moisture so watering rec doesn't appear
        client.post(
            f"/beds/{self.bid}/moisture",
            json={
                "moisture_pct": 65.0,
                "source": "manual",
                "read_at": datetime.now(timezone.utc).isoformat(),
            },
            **self.h,
        )

    def _get_rec_kinds(self) -> set[str]:
        with patch(
            "app.recommendations.service.get_weather_for_user",
            new_callable=AsyncMock,
            return_value=_NO_WEATHER,
        ):
            r = client.get("/recommendations", **self.h)
        assert r.status_code == 200
        recs = r.json()["beds"][0]["placements"][0]["recommendations"]
        return {rec["kind"] for rec in recs}

    def test_fertilize_rec_appears_when_no_logs(self):
        kinds = self._get_rec_kinds()
        assert "fertilize" in kinds

    def test_fertilize_rec_suppressed_by_recent_log(self):
        # Log applied today — within 14-day interval
        _create_log(self.h, self.bid, self.pid, applied_date=date.today().isoformat())
        kinds = self._get_rec_kinds()
        assert "fertilize" not in kinds

    def test_fertilize_rec_reappears_when_log_is_overdue(self):
        # Log applied 20 days ago — past the 14-day interval
        old_date = (date.today() - timedelta(days=20)).isoformat()
        _create_log(self.h, self.bid, self.pid, applied_date=old_date)
        kinds = self._get_rec_kinds()
        assert "fertilize" in kinds

    def test_only_most_recent_log_is_used(self):
        # Add an old log (20 days ago) then a recent one (1 day ago)
        old_date = (date.today() - timedelta(days=20)).isoformat()
        recent_date = (date.today() - timedelta(days=1)).isoformat()
        _create_log(self.h, self.bid, self.pid, applied_date=old_date, product_name="Old")
        _create_log(self.h, self.bid, self.pid, applied_date=recent_date, product_name="Recent")
        # The recent log is within the 14-day interval, so no fertilize rec
        kinds = self._get_rec_kinds()
        assert "fertilize" not in kinds
