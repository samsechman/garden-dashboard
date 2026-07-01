"""
Tests for Step 14 — Dashboard endpoint.

Covers:
- Auth enforcement
- Empty state (no beds)
- Beds with placements returned in one aggregated response
- Moisture summary per bed (present when reading exists, absent when not)
- Recommendations embedded in response
- Cross-user isolation
- Multiple beds each with independent data
"""
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, patch

import pytest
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

_NO_WEATHER = WeatherResponse(available=False, reason="no_key")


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

_PASSWORD = "DashPass1!"


def _register_and_login(username: str = "gardener") -> dict:
    client.post("/auth/register", json={"username": username, "password": _PASSWORD})
    r = client.post("/auth/login", json={"username": username, "password": _PASSWORD})
    return {
        "cookies": {"access_token": r.cookies["access_token"], "csrf_token": r.cookies["csrf_token"]},
        "headers": {"X-CSRF-Token": r.cookies["csrf_token"]},
    }


def _create_bed(headers: dict, name: str = "Bed 1") -> int:
    r = client.post("/beds", json={"name": name, "width_inches": 48.0, "height_inches": 48.0}, **headers)
    assert r.status_code == 201
    return r.json()["id"]


def _plant_id(headers: dict, name: str) -> int:
    r = client.get("/plants", **headers)
    return next(p["id"] for p in r.json() if p["name"] == name)


def _add_placement(
    headers: dict,
    bed_id: int,
    plant_id: int,
    x_inches: float = 0.0,
    y_inches: float = 0.0,
) -> int:
    r = client.post(
        f"/beds/{bed_id}/placements",
        json={
            "plant_id": plant_id,
            "x_inches": x_inches,
            "y_inches": y_inches,
            "width_inches": 12.0,
            "height_inches": 12.0,
            "planted_date": "2026-05-01",
        },
        **headers,
    )
    assert r.status_code == 201
    return r.json()["id"]


def _post_moisture(headers: dict, bed_id: int, pct: float) -> None:
    r = client.post(
        f"/beds/{bed_id}/moisture",
        json={"moisture_pct": pct},
        **headers,
    )
    assert r.status_code == 201


def _dashboard(headers: dict):
    with patch(
        "app.recommendations.service.get_weather_for_user",
        new_callable=AsyncMock,
        return_value=_NO_WEATHER,
    ):
        return client.get("/dashboard", **headers)


# ─────────────────────────────────────────────────────────────────────────────
# Auth
# ─────────────────────────────────────────────────────────────────────────────

class TestDashboardAuth:
    def test_requires_auth(self):
        r = client.get("/dashboard")
        assert r.status_code == 401

    def test_invalid_token_rejected(self):
        r = client.get("/dashboard", cookies={"access_token": "bogus"})
        assert r.status_code == 401


# ─────────────────────────────────────────────────────────────────────────────
# Empty state
# ─────────────────────────────────────────────────────────────────────────────

class TestDashboardEmpty:
    def test_empty_beds_for_new_user(self):
        headers = _register_and_login()
        r = _dashboard(headers)
        assert r.status_code == 200
        body = r.json()
        assert body["beds"] == []
        assert body["recommendations"] == []
        assert "generated_at" in body

    def test_response_keys_present(self):
        headers = _register_and_login()
        r = _dashboard(headers)
        assert r.status_code == 200
        body = r.json()
        assert set(body.keys()) == {"beds", "recommendations", "generated_at"}


# ─────────────────────────────────────────────────────────────────────────────
# Beds with placements
# ─────────────────────────────────────────────────────────────────────────────

class TestDashboardBeds:
    def test_bed_appears_in_response(self):
        headers = _register_and_login()
        bed_id = _create_bed(headers, "Veggie Patch")
        r = _dashboard(headers)
        assert r.status_code == 200
        beds = r.json()["beds"]
        assert len(beds) == 1
        assert beds[0]["id"] == bed_id
        assert beds[0]["name"] == "Veggie Patch"

    def test_bed_includes_placements(self):
        headers = _register_and_login()
        bed_id = _create_bed(headers)
        pid = _plant_id(headers, "Tomatoes")
        placement_id = _add_placement(headers, bed_id, pid)

        r = _dashboard(headers)
        beds = r.json()["beds"]
        assert len(beds[0]["placements"]) == 1
        p = beds[0]["placements"][0]
        assert p["id"] == placement_id
        assert p["plant_name"] == "Tomatoes"
        assert p["bed_id"] == bed_id

    def test_multiple_beds_returned_in_order(self):
        headers = _register_and_login()
        id1 = _create_bed(headers, "Bed A")
        id2 = _create_bed(headers, "Bed B")
        id3 = _create_bed(headers, "Bed C")

        r = _dashboard(headers)
        ids = [b["id"] for b in r.json()["beds"]]
        assert ids == [id1, id2, id3]

    def test_multiple_placements_in_one_bed(self):
        headers = _register_and_login()
        bed_id = _create_bed(headers)
        tomato_id = _plant_id(headers, "Tomatoes")
        basil_id = _plant_id(headers, "Basil")
        _add_placement(headers, bed_id, tomato_id, x_inches=0.0, y_inches=0.0)
        _add_placement(headers, bed_id, basil_id, x_inches=24.0, y_inches=0.0)

        r = _dashboard(headers)
        placements = r.json()["beds"][0]["placements"]
        names = {p["plant_name"] for p in placements}
        assert names == {"Tomatoes", "Basil"}

    def test_bed_with_no_placements(self):
        headers = _register_and_login()
        _create_bed(headers)
        r = _dashboard(headers)
        assert r.json()["beds"][0]["placements"] == []


# ─────────────────────────────────────────────────────────────────────────────
# Moisture summary
# ─────────────────────────────────────────────────────────────────────────────

class TestDashboardMoisture:
    def test_moisture_null_when_no_readings(self):
        headers = _register_and_login()
        _create_bed(headers)
        r = _dashboard(headers)
        assert r.json()["beds"][0]["moisture"] is None

    def test_moisture_present_when_reading_exists(self):
        headers = _register_and_login()
        bed_id = _create_bed(headers)
        _post_moisture(headers, bed_id, 42.0)

        r = _dashboard(headers)
        moisture = r.json()["beds"][0]["moisture"]
        assert moisture is not None
        assert moisture["moisture_pct"] == 42.0
        assert "source" in moisture
        assert "read_at" in moisture

    def test_moisture_is_latest_reading(self):
        headers = _register_and_login()
        bed_id = _create_bed(headers)
        _post_moisture(headers, bed_id, 20.0)
        _post_moisture(headers, bed_id, 80.0)  # most recent

        r = _dashboard(headers)
        moisture = r.json()["beds"][0]["moisture"]
        assert moisture["moisture_pct"] == 80.0

    def test_moisture_independent_per_bed(self):
        headers = _register_and_login()
        bed1 = _create_bed(headers, "Bed 1")
        bed2 = _create_bed(headers, "Bed 2")
        _post_moisture(headers, bed1, 30.0)
        # bed2 has no readings

        r = _dashboard(headers)
        beds = r.json()["beds"]
        bed1_data = next(b for b in beds if b["id"] == bed1)
        bed2_data = next(b for b in beds if b["id"] == bed2)
        assert bed1_data["moisture"]["moisture_pct"] == 30.0
        assert bed2_data["moisture"] is None


# ─────────────────────────────────────────────────────────────────────────────
# Recommendations
# ─────────────────────────────────────────────────────────────────────────────

class TestDashboardRecommendations:
    def test_recommendations_empty_when_no_beds(self):
        headers = _register_and_login()
        r = _dashboard(headers)
        assert r.json()["recommendations"] == []

    def test_recommendations_structure(self):
        headers = _register_and_login()
        bed_id = _create_bed(headers)
        pid = _plant_id(headers, "Tomatoes")
        _add_placement(headers, bed_id, pid)

        r = _dashboard(headers)
        recs = r.json()["recommendations"]
        assert len(recs) == 1
        bed_recs = recs[0]
        assert bed_recs["bed_id"] == bed_id
        assert bed_recs["bed_name"] == "Bed 1"
        assert len(bed_recs["placements"]) == 1

    def test_water_rec_shows_in_dashboard(self):
        headers = _register_and_login()
        bed_id = _create_bed(headers)
        pid = _plant_id(headers, "Tomatoes")  # moisture_threshold=40
        _add_placement(headers, bed_id, pid)
        _post_moisture(headers, bed_id, 10.0)  # well below threshold

        r = _dashboard(headers)
        placement_recs = r.json()["recommendations"][0]["placements"][0]["recommendations"]
        kinds = {rec["kind"] for rec in placement_recs}
        assert "water" in kinds

    def test_no_recs_when_moisture_ok_and_recently_fertilized(self):
        headers = _register_and_login()
        bed_id = _create_bed(headers)
        # Spinach: frost_sensitive=False, zone_min=3a (compatible with 6a), threshold=60
        pid = _plant_id(headers, "Spinach")
        placement_id = _add_placement(headers, bed_id, pid)
        _post_moisture(headers, bed_id, 75.0)  # above Spinach's threshold (60)

        # Log recent fertilizer via API
        client.post(
            f"/beds/{bed_id}/placements/{placement_id}/fertilizer-logs",
            json={"applied_date": datetime.now().strftime("%Y-%m-%d"), "product_name": "Test"},
            **headers,
        )

        r = _dashboard(headers)
        recs = r.json()["recommendations"][0]["placements"][0]["recommendations"]
        # No water, no frost (no weather), no fertilize (recent), no zone warning
        kinds = {rec["kind"] for rec in recs}
        assert "water" not in kinds
        assert "cover_frost" not in kinds
        assert "fertilize" not in kinds
        assert "zone_warning" not in kinds


# ─────────────────────────────────────────────────────────────────────────────
# Cross-user isolation
# ─────────────────────────────────────────────────────────────────────────────

class TestDashboardIsolation:
    def test_user_sees_only_own_beds(self):
        h_a = _register_and_login("alice")
        h_b = _register_and_login("bob")

        _create_bed(h_a, "Alice's Bed")

        r_b = _dashboard(h_b)
        assert r_b.json()["beds"] == []
        assert r_b.json()["recommendations"] == []

    def test_user_a_does_not_see_user_b_moisture(self):
        h_a = _register_and_login("alice")
        h_b = _register_and_login("bob")

        bed_a = _create_bed(h_a)
        bed_b = _create_bed(h_b)
        _post_moisture(h_b, bed_b, 55.0)

        r_a = _dashboard(h_a)
        beds_a = r_a.json()["beds"]
        assert len(beds_a) == 1
        assert beds_a[0]["id"] == bed_a
        assert beds_a[0]["moisture"] is None

    def test_two_users_independent_gardens(self):
        h_a = _register_and_login("alice")
        h_b = _register_and_login("bob")

        _create_bed(h_a, "Alice Bed 1")
        _create_bed(h_a, "Alice Bed 2")
        _create_bed(h_b, "Bob Bed")

        r_a = _dashboard(h_a)
        r_b = _dashboard(h_b)

        assert len(r_a.json()["beds"]) == 2
        assert len(r_b.json()["beds"]) == 1
        assert r_b.json()["beds"][0]["name"] == "Bob Bed"
