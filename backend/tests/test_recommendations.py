"""
Tests for Step 12 — Recommendation Engine.

Covers:
- Unit tests for each rule function (pure, no DB required)
- HTTP integration tests for GET /recommendations
- Auth enforcement
- Watering: low moisture triggers water rec
- Watering: rain forecast tomorrow suppresses watering (no_water_rain)
- Watering: rain in day 3 does NOT suppress watering (only days 1-2 count)
- Frost: frost-sensitive plant + frost in forecast → cover_frost
- Frost: frost-tolerant plant → no frost rec regardless of forecast
- Frost: no frost in next 3 days → no frost rec
- Fertilizer: never fertilized → fertilize rec
- Fertilizer: overdue → fertilize rec
- Fertilizer: recently fertilized → no rec
- Fertilizer: fertilizer_type="none" → no rec
- Zone: plant outside user zone → zone_warning
- Zone: plant inside user zone → no warning
- No recs when everything is fine
- Empty response when user has no beds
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
from app.models.bed import Bed
from app.models.fertilizer_log import FertilizerLog
from app.models.moisture_reading import MoistureReading
from app.models.plant import Plant
from app.models.plant_placement import PlantPlacement
from app.models.rainfall_log import RainfallLog
from app.recommendations.engine import (
    RAINFALL_LOOKBACK_DAYS,
    fertilizer_recs,
    frost_recs,
    generate_recommendations,
    heat_recs,
    watering_recs,
    zone_recs,
)
from app.recommendations.service import _recent_rainfall_per_bed
from app.schemas.weather import ForecastDay, WeatherResponse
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


# ─────────────────────────────────────────────────────────────────────────────
# Engine unit-test helpers
# ─────────────────────────────────────────────────────────────────────────────

def _plant(**overrides) -> Plant:
    defaults: dict = dict(
        id=1,
        name="Tomatoes",
        days_between_watering=4,
        moisture_threshold=40,
        fertilizer_type="phosphorus-rich",
        fertilizer_interval_days=14,
        zone_min="4a",
        zone_max="11b",
        frost_sensitive=True,
        heat_sensitive=False,
        notes="",
    )
    defaults.update(overrides)
    return Plant(**defaults)


def _moisture(pct: float, bed_id: int = 1) -> MoistureReading:
    now = datetime.now(timezone.utc)
    return MoistureReading(
        id=1,
        bed_id=bed_id,
        moisture_pct=pct,
        source="manual",
        read_at=now,
        created_at=now,
    )


def _fert_log(applied_date: date, placement_id: int = 1) -> FertilizerLog:
    return FertilizerLog(
        id=1,
        placement_id=placement_id,
        applied_date=applied_date,
        product_name="Generic",
        created_at=datetime.now(timezone.utc),
    )


def _forecast_day(
    date_str: str,
    description: str = "Clear sky",
    min_f: float = 50.0,
    max_f: float = 70.0,
    frost_risk: bool = False,
    heat_risk: bool = False,
    precip_mm: float = 0.0,
    pop: float = 0.0,
) -> ForecastDay:
    return ForecastDay(
        date=date_str,
        min_f=min_f,
        max_f=max_f,
        description=description,
        icon="01d",
        frost_risk=frost_risk,
        heat_risk=heat_risk,
        precip_mm=precip_mm,
        pop=pop,
    )


def _kinds(recs) -> set:
    return {r.kind for r in recs}


# ─────────────────────────────────────────────────────────────────────────────
# Watering rule unit tests
# ─────────────────────────────────────────────────────────────────────────────

class TestWateringRuleUnit:
    def test_no_rec_when_moisture_above_threshold(self):
        plant = _plant(moisture_threshold=40)
        reading = _moisture(pct=55.0)
        assert watering_recs(plant, reading, [], 0.0) == []

    def test_no_rec_when_moisture_equals_threshold(self):
        plant = _plant(moisture_threshold=40)
        reading = _moisture(pct=40.0)
        assert watering_recs(plant, reading, [], 0.0) == []

    def test_water_rec_when_moisture_below_threshold(self):
        plant = _plant(moisture_threshold=40)
        reading = _moisture(pct=25.0)
        recs = watering_recs(plant, reading, [], 0.0)
        assert len(recs) == 1
        assert recs[0].kind == "water"
        assert recs[0].priority == "high"
        assert "25%" in recs[0].message
        assert "40%" in recs[0].message

    def test_water_rec_when_no_moisture_reading(self):
        plant = _plant()
        recs = watering_recs(plant, None, [], 0.0)
        assert len(recs) == 1
        assert recs[0].kind == "water"

    def test_rain_tomorrow_suppresses_watering(self):
        plant = _plant(moisture_threshold=40)
        reading = _moisture(pct=20.0)
        tomorrow = (date.today() + timedelta(days=1)).isoformat()
        forecast = [_forecast_day(tomorrow, description="Light rain")]
        recs = watering_recs(plant, reading, forecast, 0.0)
        assert len(recs) == 1
        assert recs[0].kind == "no_water_rain"
        assert recs[0].priority == "low"
        assert tomorrow in recs[0].message

    def test_rain_day_after_tomorrow_suppresses_watering(self):
        plant = _plant(moisture_threshold=40)
        reading = _moisture(pct=20.0)
        day1 = (date.today() + timedelta(days=1)).isoformat()
        day2 = (date.today() + timedelta(days=2)).isoformat()
        forecast = [
            _forecast_day(day1, description="Clear sky"),
            _forecast_day(day2, description="Heavy rain"),
        ]
        recs = watering_recs(plant, reading, forecast, 0.0)
        assert len(recs) == 1
        assert recs[0].kind == "no_water_rain"

    def test_rain_in_day_3_does_not_suppress_watering(self):
        # Days 1 and 2 are clear; rain only on day 3. The engine only looks at
        # positions 0 and 1 in the list (next 2 days), so this should still water.
        plant = _plant(moisture_threshold=40)
        reading = _moisture(pct=20.0)
        forecast = [
            _forecast_day((date.today() + timedelta(days=1)).isoformat(), description="Clear sky"),
            _forecast_day((date.today() + timedelta(days=2)).isoformat(), description="Clear sky"),
            _forecast_day((date.today() + timedelta(days=3)).isoformat(), description="Rain"),
        ]
        recs = watering_recs(plant, reading, forecast, 0.0)
        assert len(recs) == 1
        assert recs[0].kind == "water"

    def test_thunderstorm_counts_as_rain(self):
        plant = _plant(moisture_threshold=40)
        reading = _moisture(pct=20.0)
        tomorrow = (date.today() + timedelta(days=1)).isoformat()
        forecast = [_forecast_day(tomorrow, description="Thunderstorm with rain")]
        recs = watering_recs(plant, reading, forecast, 0.0)
        assert recs[0].kind == "no_water_rain"

    def test_drizzle_counts_as_rain(self):
        plant = _plant(moisture_threshold=40)
        reading = _moisture(pct=20.0)
        tomorrow = (date.today() + timedelta(days=1)).isoformat()
        forecast = [_forecast_day(tomorrow, description="Light drizzle")]
        recs = watering_recs(plant, reading, forecast, 0.0)
        assert recs[0].kind == "no_water_rain"

    def test_precip_mm_alone_suppresses_watering(self):
        # Non-rainy description, but measurable precipitation → hold off watering.
        plant = _plant(moisture_threshold=40)
        reading = _moisture(pct=20.0)
        tomorrow = (date.today() + timedelta(days=1)).isoformat()
        forecast = [_forecast_day(tomorrow, description="Clear sky", precip_mm=5.0)]
        recs = watering_recs(plant, reading, forecast, 0.0)
        assert len(recs) == 1
        assert recs[0].kind == "no_water_rain"

    def test_pop_alone_suppresses_watering(self):
        # Non-rainy description and no precip amount, but high probability → hold off.
        plant = _plant(moisture_threshold=40)
        reading = _moisture(pct=20.0)
        tomorrow = (date.today() + timedelta(days=1)).isoformat()
        forecast = [_forecast_day(tomorrow, description="Clear sky", pop=0.5)]
        recs = watering_recs(plant, reading, forecast, 0.0)
        assert len(recs) == 1
        assert recs[0].kind == "no_water_rain"

    def test_description_path_still_works_with_zero_precip_and_pop(self):
        # No regression: rainy description alone triggers even with 0 precip/pop.
        plant = _plant(moisture_threshold=40)
        reading = _moisture(pct=20.0)
        tomorrow = (date.today() + timedelta(days=1)).isoformat()
        forecast = [_forecast_day(tomorrow, description="Light rain", precip_mm=0.0, pop=0.0)]
        recs = watering_recs(plant, reading, forecast, 0.0)
        assert recs[0].kind == "no_water_rain"

    def test_low_precip_and_low_pop_do_not_suppress_watering(self):
        # Below both AUTHOR-DEFINED thresholds (precip <= 1.0 mm, pop < 0.5) and
        # a clear description → should still water.
        plant = _plant(moisture_threshold=40)
        reading = _moisture(pct=20.0)
        tomorrow = (date.today() + timedelta(days=1)).isoformat()
        forecast = [_forecast_day(tomorrow, description="Clear sky", precip_mm=0.5, pop=0.3)]
        recs = watering_recs(plant, reading, forecast, 0.0)
        assert recs[0].kind == "water"

    def test_recent_rainfall_above_threshold_suppresses_watering_with_dry_forecast(self):
        # Enough actual logged rainfall should suppress watering even when the
        # forecast itself is bone dry (no rain days at all).
        plant = _plant(moisture_threshold=40)
        reading = _moisture(pct=20.0)
        forecast = [_forecast_day((date.today() + timedelta(days=1)).isoformat(), description="Clear sky")]
        recs = watering_recs(plant, reading, forecast, 0.5)
        assert len(recs) == 1
        assert recs[0].kind == "no_water_rain"
        assert recs[0].priority == "low"
        assert "0.50" in recs[0].message

    def test_recent_rainfall_exactly_at_threshold_does_not_suppress(self):
        # AUTHOR-DEFINED threshold is 0.25in and the rule uses "exceeds" — so a
        # value exactly at the threshold should NOT suppress.
        plant = _plant(moisture_threshold=40)
        reading = _moisture(pct=20.0)
        recs = watering_recs(plant, reading, [], 0.25)
        assert recs[0].kind == "water"

    def test_too_little_recent_rainfall_does_not_suppress_watering(self):
        plant = _plant(moisture_threshold=40)
        reading = _moisture(pct=20.0)
        recs = watering_recs(plant, reading, [], 0.1)
        assert len(recs) == 1
        assert recs[0].kind == "water"

    def test_forecast_rain_and_recent_rainfall_only_produce_one_rec(self):
        # Both signals apply at once — must not stack two "hold off" recs.
        plant = _plant(moisture_threshold=40)
        reading = _moisture(pct=20.0)
        tomorrow = (date.today() + timedelta(days=1)).isoformat()
        forecast = [_forecast_day(tomorrow, description="Light rain")]
        recs = watering_recs(plant, reading, forecast, 0.5)
        assert len(recs) == 1
        assert recs[0].kind == "no_water_rain"

    def test_recent_rainfall_suppression_with_no_moisture_reading(self):
        plant = _plant()
        recs = watering_recs(plant, None, [], 0.5)
        assert len(recs) == 1
        assert recs[0].kind == "no_water_rain"
        assert "0.50" in recs[0].message


# ─────────────────────────────────────────────────────────────────────────────
# Frost rule unit tests
# ─────────────────────────────────────────────────────────────────────────────

class TestFrostRuleUnit:
    def test_frost_rec_for_sensitive_plant_with_frost_forecast(self):
        plant = _plant(frost_sensitive=True)
        tomorrow = (date.today() + timedelta(days=1)).isoformat()
        forecast = [_forecast_day(tomorrow, frost_risk=True, min_f=28.0)]
        recs = frost_recs(plant, forecast)
        assert len(recs) == 1
        assert recs[0].kind == "cover_frost"
        assert recs[0].priority == "high"
        assert tomorrow in recs[0].message
        assert "28" in recs[0].message

    def test_no_frost_rec_for_tolerant_plant(self):
        plant = _plant(frost_sensitive=False)
        tomorrow = (date.today() + timedelta(days=1)).isoformat()
        forecast = [_forecast_day(tomorrow, frost_risk=True, min_f=28.0)]
        assert frost_recs(plant, forecast) == []

    def test_no_frost_rec_when_no_frost_in_forecast(self):
        plant = _plant(frost_sensitive=True)
        tomorrow = (date.today() + timedelta(days=1)).isoformat()
        forecast = [_forecast_day(tomorrow, frost_risk=False, min_f=50.0)]
        assert frost_recs(plant, forecast) == []

    def test_frost_rec_uses_earliest_frost_day(self):
        plant = _plant(frost_sensitive=True, name="Basil")
        day2 = (date.today() + timedelta(days=2)).isoformat()
        day3 = (date.today() + timedelta(days=3)).isoformat()
        forecast = [
            _forecast_day((date.today() + timedelta(days=1)).isoformat(), frost_risk=False),
            _forecast_day(day2, frost_risk=True, min_f=29.0),
            _forecast_day(day3, frost_risk=True, min_f=27.0),
        ]
        recs = frost_recs(plant, forecast)
        assert len(recs) == 1
        assert day2 in recs[0].message

    def test_frost_on_day_4_not_in_window(self):
        plant = _plant(frost_sensitive=True)
        day4 = (date.today() + timedelta(days=4)).isoformat()
        forecast = [
            _forecast_day((date.today() + timedelta(days=i + 1)).isoformat(), frost_risk=False)
            for i in range(3)
        ] + [_forecast_day(day4, frost_risk=True, min_f=28.0)]
        assert frost_recs(plant, forecast) == []

    def test_no_frost_rec_with_empty_forecast(self):
        plant = _plant(frost_sensitive=True)
        assert frost_recs(plant, []) == []


# ─────────────────────────────────────────────────────────────────────────────
# Heat rule unit tests
# ─────────────────────────────────────────────────────────────────────────────

class TestHeatRuleUnit:
    def test_heat_rec_for_sensitive_plant_with_heat_forecast(self):
        plant = _plant(heat_sensitive=True)
        tomorrow = (date.today() + timedelta(days=1)).isoformat()
        forecast = [_forecast_day(tomorrow, heat_risk=True, max_f=95.0)]
        recs = heat_recs(plant, forecast)
        assert len(recs) == 1
        assert recs[0].kind == "heat_stress"
        assert recs[0].priority == "high"
        assert tomorrow in recs[0].message
        assert "95" in recs[0].message

    def test_no_heat_rec_for_tolerant_plant(self):
        plant = _plant(heat_sensitive=False)
        tomorrow = (date.today() + timedelta(days=1)).isoformat()
        forecast = [_forecast_day(tomorrow, heat_risk=True, max_f=95.0)]
        assert heat_recs(plant, forecast) == []

    def test_no_heat_rec_when_no_heat_in_forecast(self):
        plant = _plant(heat_sensitive=True)
        tomorrow = (date.today() + timedelta(days=1)).isoformat()
        forecast = [_forecast_day(tomorrow, heat_risk=False, max_f=70.0)]
        assert heat_recs(plant, forecast) == []

    def test_heat_rec_uses_earliest_heat_day(self):
        plant = _plant(heat_sensitive=True, name="Lettuce")
        day2 = (date.today() + timedelta(days=2)).isoformat()
        day3 = (date.today() + timedelta(days=3)).isoformat()
        forecast = [
            _forecast_day((date.today() + timedelta(days=1)).isoformat(), heat_risk=False),
            _forecast_day(day2, heat_risk=True, max_f=93.0),
            _forecast_day(day3, heat_risk=True, max_f=97.0),
        ]
        recs = heat_recs(plant, forecast)
        assert len(recs) == 1
        assert day2 in recs[0].message

    def test_heat_on_day_4_not_in_window(self):
        plant = _plant(heat_sensitive=True)
        day4 = (date.today() + timedelta(days=4)).isoformat()
        forecast = [
            _forecast_day((date.today() + timedelta(days=i + 1)).isoformat(), heat_risk=False)
            for i in range(3)
        ] + [_forecast_day(day4, heat_risk=True, max_f=95.0)]
        assert heat_recs(plant, forecast) == []

    def test_no_heat_rec_with_empty_forecast(self):
        plant = _plant(heat_sensitive=True)
        assert heat_recs(plant, []) == []


# ─────────────────────────────────────────────────────────────────────────────
# Fertilizer rule unit tests
# ─────────────────────────────────────────────────────────────────────────────

class TestFertilizerRuleUnit:
    def test_fertilize_rec_when_no_history(self):
        plant = _plant(fertilizer_type="balanced", fertilizer_interval_days=14)
        recs = fertilizer_recs(plant, None, date.today())
        assert len(recs) == 1
        assert recs[0].kind == "fertilize"
        assert recs[0].priority == "medium"
        assert "balanced" in recs[0].message

    def test_fertilize_rec_when_overdue(self):
        plant = _plant(fertilizer_type="balanced", fertilizer_interval_days=14)
        last = _fert_log(applied_date=date.today() - timedelta(days=20))
        recs = fertilizer_recs(plant, last, date.today())
        assert len(recs) == 1
        assert recs[0].kind == "fertilize"
        assert "20 days" in recs[0].message

    def test_fertilize_rec_exactly_at_interval(self):
        plant = _plant(fertilizer_type="balanced", fertilizer_interval_days=14)
        last = _fert_log(applied_date=date.today() - timedelta(days=14))
        recs = fertilizer_recs(plant, last, date.today())
        assert len(recs) == 1
        assert recs[0].kind == "fertilize"

    def test_no_fertilize_rec_when_recent(self):
        plant = _plant(fertilizer_type="balanced", fertilizer_interval_days=14)
        last = _fert_log(applied_date=date.today() - timedelta(days=5))
        assert fertilizer_recs(plant, last, date.today()) == []

    def test_no_fertilize_rec_for_none_type(self):
        plant = _plant(fertilizer_type="none", fertilizer_interval_days=0)
        assert fertilizer_recs(plant, None, date.today()) == []

    def test_no_fertilize_rec_for_zero_interval(self):
        # Defensive: if somehow interval is 0 but type is not "none"
        plant = _plant(fertilizer_type="balanced", fertilizer_interval_days=0)
        assert fertilizer_recs(plant, None, date.today()) == []


# ─────────────────────────────────────────────────────────────────────────────
# Zone rule unit tests
# ─────────────────────────────────────────────────────────────────────────────

class TestZoneRuleUnit:
    def test_zone_warning_for_incompatible_plant(self):
        # Rosemary: zone_min 7a; user is in 6a
        plant = _plant(name="Rosemary", zone_min="7a", zone_max="11b")
        recs = zone_recs(plant, "6a")
        assert len(recs) == 1
        assert recs[0].kind == "zone_warning"
        assert recs[0].priority == "low"
        assert "6a" in recs[0].message

    def test_no_zone_warning_for_compatible_plant(self):
        plant = _plant(name="Tomatoes", zone_min="4a", zone_max="11b")
        assert zone_recs(plant, "6a") == []

    def test_zone_warning_at_lower_boundary(self):
        # Plant zone 5a–9b; user in 4b (one step below min)
        plant = _plant(zone_min="5a", zone_max="9b")
        recs = zone_recs(plant, "4b")
        assert len(recs) == 1
        assert recs[0].kind == "zone_warning"

    def test_no_warning_at_zone_min_boundary(self):
        plant = _plant(zone_min="5a", zone_max="9b")
        assert zone_recs(plant, "5a") == []

    def test_no_warning_at_zone_max_boundary(self):
        plant = _plant(zone_min="5a", zone_max="9b")
        assert zone_recs(plant, "9b") == []

    def test_zone_warning_above_zone_max(self):
        plant = _plant(name="Spinach", zone_min="3a", zone_max="9b")
        recs = zone_recs(plant, "10a")
        assert len(recs) == 1
        assert recs[0].kind == "zone_warning"


# ─────────────────────────────────────────────────────────────────────────────
# generate_recommendations combiner
# ─────────────────────────────────────────────────────────────────────────────

class TestGenerateRecommendations:
    def test_all_rules_fire_independently(self):
        # A Rosemary (zone 7a+) in zone 6a with low moisture, no fertilizer history,
        # and frost in the forecast should produce all four kinds.
        plant = _plant(
            name="Rosemary",
            zone_min="7a",
            zone_max="11b",
            frost_sensitive=True,
            moisture_threshold=40,
            fertilizer_type="light",
            fertilizer_interval_days=60,
        )
        reading = _moisture(pct=10.0)
        tomorrow = (date.today() + timedelta(days=1)).isoformat()
        forecast = [_forecast_day(tomorrow, frost_risk=True, min_f=29.0)]
        recs = generate_recommendations(plant, "6a", reading, None, forecast, date.today(), 0.0)
        kinds = _kinds(recs)
        assert "water" in kinds
        assert "cover_frost" in kinds
        assert "fertilize" in kinds
        assert "zone_warning" in kinds

    def test_no_recs_when_all_conditions_met(self):
        # Good moisture, no frost, recently fertilized, compatible zone
        plant = _plant(
            moisture_threshold=40,
            frost_sensitive=False,
            fertilizer_type="balanced",
            fertilizer_interval_days=14,
            zone_min="4a",
            zone_max="11b",
        )
        reading = _moisture(pct=60.0)
        last_fert = _fert_log(applied_date=date.today() - timedelta(days=3))
        forecast = [
            _forecast_day((date.today() + timedelta(days=i + 1)).isoformat())
            for i in range(7)
        ]
        recs = generate_recommendations(plant, "6a", reading, last_fert, forecast, date.today(), 0.0)
        assert recs == []


# ─────────────────────────────────────────────────────────────────────────────
# HTTP integration tests
# ─────────────────────────────────────────────────────────────────────────────

def _get_plant_id(headers: dict, name: str) -> int:
    r = client.get("/plants", **headers)
    return next(p["id"] for p in r.json() if p["name"] == name)


def _create_bed(headers: dict, name: str = "Test Bed") -> int:
    r = client.post("/beds", json={"name": name, "width_inches": 48.0, "height_inches": 48.0}, **headers)
    assert r.status_code == 201
    return r.json()["id"]


def _add_placement(headers: dict, bed_id: int, plant_id: int) -> int:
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


def _post_moisture(headers: dict, bed_id: int, pct: float):
    r = client.post(
        f"/beds/{bed_id}/moisture",
        json={
            "moisture_pct": pct,
            "source": "manual",
            "read_at": datetime.now(timezone.utc).isoformat(),
        },
        **headers,
    )
    assert r.status_code == 201


def _add_fertilizer_log(placement_id: int, applied_date: date):
    """Insert a fertilizer log directly into the test DB (no API endpoint yet)."""
    db = _TestingSession()
    try:
        log = FertilizerLog(
            placement_id=placement_id,
            applied_date=applied_date,
            product_name="Test Fertilizer",
            created_at=datetime.now(timezone.utc),
        )
        db.add(log)
        db.commit()
    finally:
        db.close()


class TestRecommendationsEndpoint:
    def test_requires_auth(self):
        r = client.get("/recommendations")
        assert r.status_code == 401

    def test_empty_when_no_beds(self):
        headers = _register_and_login()
        with patch(
            "app.recommendations.service.get_weather_for_user",
            new_callable=AsyncMock,
            return_value=_NO_WEATHER,
        ):
            r = client.get("/recommendations", **headers)
        assert r.status_code == 200
        body = r.json()
        assert body["beds"] == []
        assert "generated_at" in body

    def test_response_structure(self):
        headers = _register_and_login()
        bed_id = _create_bed(headers)
        plant_id = _get_plant_id(headers, "Spinach")
        placement_id = _add_placement(headers, bed_id, plant_id)
        _post_moisture(headers, bed_id, 60.0)  # above threshold

        with patch(
            "app.recommendations.service.get_weather_for_user",
            new_callable=AsyncMock,
            return_value=_NO_WEATHER,
        ):
            r = client.get("/recommendations", **headers)

        assert r.status_code == 200
        body = r.json()
        assert len(body["beds"]) == 1
        bed = body["beds"][0]
        assert bed["bed_id"] == bed_id
        assert len(bed["placements"]) == 1
        p = bed["placements"][0]
        assert p["placement_id"] == placement_id
        assert p["plant_name"] == "Spinach"

    def test_water_rec_for_low_moisture(self):
        headers = _register_and_login()
        bed_id = _create_bed(headers)
        plant_id = _get_plant_id(headers, "Tomatoes")  # threshold 40%
        _add_placement(headers, bed_id, plant_id)
        _post_moisture(headers, bed_id, 20.0)  # below 40%

        with patch(
            "app.recommendations.service.get_weather_for_user",
            new_callable=AsyncMock,
            return_value=_NO_WEATHER,
        ):
            r = client.get("/recommendations", **headers)

        recs = r.json()["beds"][0]["placements"][0]["recommendations"]
        kinds = {rec["kind"] for rec in recs}
        assert "water" in kinds
        water = next(rec for rec in recs if rec["kind"] == "water")
        assert water["priority"] == "high"

    def test_no_water_rec_for_adequate_moisture(self):
        headers = _register_and_login()
        bed_id = _create_bed(headers)
        plant_id = _get_plant_id(headers, "Tomatoes")  # threshold 40%
        _add_placement(headers, bed_id, plant_id)
        _post_moisture(headers, bed_id, 65.0)  # above 40%

        # Give it a recent fertilizer log so fertilize rec doesn't interfere
        placement_id = _get_placement_id(bed_id)
        _add_fertilizer_log(placement_id, date.today() - timedelta(days=1))

        with patch(
            "app.recommendations.service.get_weather_for_user",
            new_callable=AsyncMock,
            return_value=_NO_WEATHER,
        ):
            r = client.get("/recommendations", **headers)

        recs = r.json()["beds"][0]["placements"][0]["recommendations"]
        kinds = {rec["kind"] for rec in recs}
        assert "water" not in kinds

    def test_rain_suppresses_watering_rec(self):
        headers = _register_and_login()
        bed_id = _create_bed(headers)
        plant_id = _get_plant_id(headers, "Tomatoes")
        _add_placement(headers, bed_id, plant_id)
        _post_moisture(headers, bed_id, 10.0)  # very dry

        tomorrow = (date.today() + timedelta(days=1)).isoformat()
        rain_forecast = WeatherResponse(
            available=True,
            location_name="Test Town",
            forecast=[
                ForecastDay(
                    date=tomorrow,
                    min_f=50.0,
                    max_f=65.0,
                    description="Light rain",
                    icon="10d",
                    frost_risk=False,
                    heat_risk=False,
                )
            ] + [
                ForecastDay(
                    date=(date.today() + timedelta(days=i + 2)).isoformat(),
                    min_f=55.0,
                    max_f=70.0,
                    description="Clear sky",
                    icon="01d",
                    frost_risk=False,
                    heat_risk=False,
                )
                for i in range(6)
            ],
            frost_alert=False,
            frost_threshold_f=36.0,
        )
        with patch(
            "app.recommendations.service.get_weather_for_user",
            new_callable=AsyncMock,
            return_value=rain_forecast,
        ):
            r = client.get("/recommendations", **headers)

        recs = r.json()["beds"][0]["placements"][0]["recommendations"]
        kinds = {rec["kind"] for rec in recs}
        assert "water" not in kinds
        assert "no_water_rain" in kinds

    def test_recent_rainfall_suppresses_watering_rec_via_endpoint(self):
        """End-to-end: logged rainfall (no forecast) suppresses watering through /recommendations."""
        headers = _register_and_login()
        bed_id = _create_bed(headers)
        plant_id = _get_plant_id(headers, "Tomatoes")
        _add_placement(headers, bed_id, plant_id)
        _post_moisture(headers, bed_id, 10.0)  # very dry

        now = datetime.now(timezone.utc)
        _add_rainfall_log(bed_id, 0.15, now - timedelta(hours=2))
        _add_rainfall_log(bed_id, 0.15, now - timedelta(days=1))  # sums to 0.30in, > 0.25in threshold

        with patch(
            "app.recommendations.service.get_weather_for_user",
            new_callable=AsyncMock,
            return_value=_NO_WEATHER,
        ):
            r = client.get("/recommendations", **headers)

        recs = r.json()["beds"][0]["placements"][0]["recommendations"]
        kinds = {rec["kind"] for rec in recs}
        assert "water" not in kinds
        assert "no_water_rain" in kinds

    def test_frost_rec_for_sensitive_plant(self):
        headers = _register_and_login()
        bed_id = _create_bed(headers)
        plant_id = _get_plant_id(headers, "Tomatoes")  # frost_sensitive=True
        _add_placement(headers, bed_id, plant_id)
        _post_moisture(headers, bed_id, 65.0)  # moisture OK

        tomorrow = (date.today() + timedelta(days=1)).isoformat()
        frost_forecast = WeatherResponse(
            available=True,
            location_name="Test Town",
            forecast=[
                ForecastDay(
                    date=tomorrow,
                    min_f=28.0,
                    max_f=40.0,
                    description="Clear sky",
                    icon="01d",
                    frost_risk=True,
                    heat_risk=False,
                )
            ] + [
                ForecastDay(
                    date=(date.today() + timedelta(days=i + 2)).isoformat(),
                    min_f=55.0,
                    max_f=70.0,
                    description="Clear sky",
                    icon="01d",
                    frost_risk=False,
                    heat_risk=False,
                )
                for i in range(6)
            ],
            frost_alert=True,
            frost_threshold_f=36.0,
        )
        with patch(
            "app.recommendations.service.get_weather_for_user",
            new_callable=AsyncMock,
            return_value=frost_forecast,
        ):
            r = client.get("/recommendations", **headers)

        recs = r.json()["beds"][0]["placements"][0]["recommendations"]
        kinds = {rec["kind"] for rec in recs}
        assert "cover_frost" in kinds
        frost_rec = next(rec for rec in recs if rec["kind"] == "cover_frost")
        assert frost_rec["priority"] == "high"

    def test_no_frost_rec_for_tolerant_plant(self):
        headers = _register_and_login()
        bed_id = _create_bed(headers)
        plant_id = _get_plant_id(headers, "Spinach")  # frost_sensitive=False
        placement_id = _add_placement(headers, bed_id, plant_id)
        _post_moisture(headers, bed_id, 65.0)
        _add_fertilizer_log(placement_id, date.today() - timedelta(days=1))

        tomorrow = (date.today() + timedelta(days=1)).isoformat()
        frost_forecast = WeatherResponse(
            available=True,
            location_name="Test Town",
            forecast=[
                ForecastDay(
                    date=tomorrow,
                    min_f=28.0,
                    max_f=40.0,
                    description="Clear sky",
                    icon="01d",
                    frost_risk=True,
                    heat_risk=False,
                )
            ],
            frost_alert=True,
            frost_threshold_f=36.0,
        )
        with patch(
            "app.recommendations.service.get_weather_for_user",
            new_callable=AsyncMock,
            return_value=frost_forecast,
        ):
            r = client.get("/recommendations", **headers)

        recs = r.json()["beds"][0]["placements"][0]["recommendations"]
        kinds = {rec["kind"] for rec in recs}
        assert "cover_frost" not in kinds

    def test_fertilize_rec_when_never_fertilized(self):
        headers = _register_and_login()
        bed_id = _create_bed(headers)
        plant_id = _get_plant_id(headers, "Tomatoes")
        _add_placement(headers, bed_id, plant_id)
        _post_moisture(headers, bed_id, 65.0)  # moisture OK

        with patch(
            "app.recommendations.service.get_weather_for_user",
            new_callable=AsyncMock,
            return_value=_NO_WEATHER,
        ):
            r = client.get("/recommendations", **headers)

        recs = r.json()["beds"][0]["placements"][0]["recommendations"]
        kinds = {rec["kind"] for rec in recs}
        assert "fertilize" in kinds

    def test_fertilize_rec_when_overdue(self):
        headers = _register_and_login()
        bed_id = _create_bed(headers)
        plant_id = _get_plant_id(headers, "Tomatoes")  # interval 14 days
        placement_id = _add_placement(headers, bed_id, plant_id)
        _post_moisture(headers, bed_id, 65.0)
        _add_fertilizer_log(placement_id, date.today() - timedelta(days=20))

        with patch(
            "app.recommendations.service.get_weather_for_user",
            new_callable=AsyncMock,
            return_value=_NO_WEATHER,
        ):
            r = client.get("/recommendations", **headers)

        recs = r.json()["beds"][0]["placements"][0]["recommendations"]
        kinds = {rec["kind"] for rec in recs}
        assert "fertilize" in kinds

    def test_no_fertilize_rec_after_recent_log(self):
        headers = _register_and_login()
        bed_id = _create_bed(headers)
        plant_id = _get_plant_id(headers, "Tomatoes")  # interval 14 days
        placement_id = _add_placement(headers, bed_id, plant_id)
        _post_moisture(headers, bed_id, 65.0)
        _add_fertilizer_log(placement_id, date.today() - timedelta(days=3))

        with patch(
            "app.recommendations.service.get_weather_for_user",
            new_callable=AsyncMock,
            return_value=_NO_WEATHER,
        ):
            r = client.get("/recommendations", **headers)

        recs = r.json()["beds"][0]["placements"][0]["recommendations"]
        kinds = {rec["kind"] for rec in recs}
        assert "fertilize" not in kinds

    def test_no_fertilize_rec_for_nasturtiums(self):
        headers = _register_and_login()
        bed_id = _create_bed(headers)
        plant_id = _get_plant_id(headers, "Nasturtiums")  # fertilizer_type="none"
        _add_placement(headers, bed_id, plant_id)
        _post_moisture(headers, bed_id, 65.0)

        with patch(
            "app.recommendations.service.get_weather_for_user",
            new_callable=AsyncMock,
            return_value=_NO_WEATHER,
        ):
            r = client.get("/recommendations", **headers)

        recs = r.json()["beds"][0]["placements"][0]["recommendations"]
        kinds = {rec["kind"] for rec in recs}
        assert "fertilize" not in kinds

    def test_zone_warning_for_rosemary_in_zone_6a(self):
        """Rosemary zone_min is 7a; user in 6a should get a warning."""
        headers = _register_and_login()
        bed_id = _create_bed(headers)
        plant_id = _get_plant_id(headers, "Rosemary")  # zone_min=7a
        placement_id = _add_placement(headers, bed_id, plant_id)
        _post_moisture(headers, bed_id, 65.0)
        _add_fertilizer_log(placement_id, date.today() - timedelta(days=1))

        with patch(
            "app.recommendations.service.get_weather_for_user",
            new_callable=AsyncMock,
            return_value=_NO_WEATHER,
        ):
            r = client.get("/recommendations", **headers)

        recs = r.json()["beds"][0]["placements"][0]["recommendations"]
        kinds = {rec["kind"] for rec in recs}
        assert "zone_warning" in kinds
        warning = next(rec for rec in recs if rec["kind"] == "zone_warning")
        assert "6a" in warning["message"]

    def test_no_zone_warning_for_compatible_plant(self):
        """Tomatoes zone 4a-11b; user in 6a should have no warning."""
        headers = _register_and_login()
        bed_id = _create_bed(headers)
        plant_id = _get_plant_id(headers, "Tomatoes")
        placement_id = _add_placement(headers, bed_id, plant_id)
        _post_moisture(headers, bed_id, 65.0)
        _add_fertilizer_log(placement_id, date.today() - timedelta(days=1))

        with patch(
            "app.recommendations.service.get_weather_for_user",
            new_callable=AsyncMock,
            return_value=_NO_WEATHER,
        ):
            r = client.get("/recommendations", **headers)

        recs = r.json()["beds"][0]["placements"][0]["recommendations"]
        kinds = {rec["kind"] for rec in recs}
        assert "zone_warning" not in kinds

    def test_weather_unavailable_skips_frost_and_rain_rules(self):
        """When weather is unavailable, only moisture/fertilizer/zone rules fire."""
        headers = _register_and_login()
        bed_id = _create_bed(headers)
        plant_id = _get_plant_id(headers, "Tomatoes")
        placement_id = _add_placement(headers, bed_id, plant_id)
        _post_moisture(headers, bed_id, 65.0)
        _add_fertilizer_log(placement_id, date.today() - timedelta(days=1))

        with patch(
            "app.recommendations.service.get_weather_for_user",
            new_callable=AsyncMock,
            return_value=_NO_WEATHER,
        ):
            r = client.get("/recommendations", **headers)

        recs = r.json()["beds"][0]["placements"][0]["recommendations"]
        kinds = {rec["kind"] for rec in recs}
        assert "cover_frost" not in kinds
        assert "no_water_rain" not in kinds

    def test_user_isolation(self):
        """User A's recommendations do not include User B's beds."""
        h_a = _register_and_login("alice")
        h_b = _register_and_login("bob")

        bed_id = _create_bed(h_a)
        plant_id = _get_plant_id(h_a, "Tomatoes")
        _add_placement(h_a, bed_id, plant_id)

        with patch(
            "app.recommendations.service.get_weather_for_user",
            new_callable=AsyncMock,
            return_value=_NO_WEATHER,
        ):
            r = client.get("/recommendations", **h_b)

        assert r.json()["beds"] == []


def _add_rainfall_log(bed_id: int, rainfall_in: float, logged_at: datetime):
    """Insert a rainfall log directly into the test DB (no API endpoint yet)."""
    db = _TestingSession()
    try:
        log = RainfallLog(
            bed_id=bed_id,
            rainfall_in=rainfall_in,
            source="manual",
            logged_at=logged_at,
            created_at=datetime.now(timezone.utc),
        )
        db.add(log)
        db.commit()
    finally:
        db.close()


class TestRecentRainfallPerBed:
    """Service-layer aggregation: _recent_rainfall_per_bed sums logs within the window."""

    def test_sums_multiple_logs_within_window(self):
        headers = _register_and_login()
        bed_id = _create_bed(headers)
        now = datetime.now(timezone.utc)
        _add_rainfall_log(bed_id, 0.10, now - timedelta(hours=1))
        _add_rainfall_log(bed_id, 0.20, now - timedelta(days=1))

        db = _TestingSession()
        try:
            rainfall_map = _recent_rainfall_per_bed(db, [bed_id])
        finally:
            db.close()

        assert rainfall_map[bed_id] == pytest.approx(0.30)

    def test_excludes_logs_outside_window(self):
        headers = _register_and_login()
        bed_id = _create_bed(headers)
        now = datetime.now(timezone.utc)
        _add_rainfall_log(bed_id, 0.10, now - timedelta(hours=1))  # inside window
        _add_rainfall_log(
            bed_id, 5.0, now - timedelta(days=RAINFALL_LOOKBACK_DAYS + 1)
        )  # outside window

        db = _TestingSession()
        try:
            rainfall_map = _recent_rainfall_per_bed(db, [bed_id])
        finally:
            db.close()

        assert rainfall_map[bed_id] == pytest.approx(0.10)

    def test_bed_with_only_old_logs_is_absent_from_map(self):
        headers = _register_and_login()
        bed_id = _create_bed(headers)
        now = datetime.now(timezone.utc)
        _add_rainfall_log(bed_id, 1.0, now - timedelta(days=RAINFALL_LOOKBACK_DAYS + 5))

        db = _TestingSession()
        try:
            rainfall_map = _recent_rainfall_per_bed(db, [bed_id])
        finally:
            db.close()

        assert bed_id not in rainfall_map

    def test_no_bed_ids_returns_empty_map(self):
        db = _TestingSession()
        try:
            assert _recent_rainfall_per_bed(db, []) == {}
        finally:
            db.close()


def _get_placement_id(bed_id: int) -> int:
    db = _TestingSession()
    try:
        placement = db.query(PlantPlacement).filter(PlantPlacement.bed_id == bed_id).first()
        return placement.id
    finally:
        db.close()
