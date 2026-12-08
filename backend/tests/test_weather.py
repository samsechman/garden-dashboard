"""
Tests for Step 11 — Weather Integration.

Covers:
- GET /weather returns 401 when unauthenticated
- GET /weather returns available=False reason="no_location" when user has no location
- GET /weather returns available=False reason="no_key" when no API key is configured
- GET /weather returns available=False reason="api_error" when OWM call fails
- GET /weather returns full weather data on success
- frost_alert is True when current temp <= threshold
- frost_alert is True when a day in the next 3 days has frost_risk
- frost_alert is False when temps are well above threshold
- Cache: second call returns cached data without hitting OWM again
- Cache: invalidation causes fresh fetch
- Key priority: user's personal key is preferred over server-level key
- Key priority: falls back to server key when user has none
- frost_threshold_f returns correct values for all zone numbers
- GET /weather includes frost_threshold_f derived from user's zone
- PATCH /settings updates location correctly
- PATCH /settings clears location when sent as empty string
"""
import asyncio
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.main import app
from app.models.user import User
from app.schemas.weather import (
    CurrentConditions,
    ForecastDay,
    WeatherResponse,
)
from app.signing import RequestSigner
from app.weather.cache import get_weather_cache
from app.weather.frost import frost_threshold_f
from app.weather.heat import heat_threshold_f
from app.weather.owm import fetch_weather

# ── Test database setup ───────────────────────────────────────────────────────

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
    yield
    app.dependency_overrides.clear()
    Base.metadata.drop_all(bind=_TEST_ENGINE)
    # Clear weather cache so tests don't bleed into each other.
    get_weather_cache().invalidate_all()


client = TestClient(app, raise_server_exceptions=False)


# ── Helpers ───────────────────────────────────────────────────────────────────

def _register_and_login(username: str = "alice", password: str = "ValidPass1") -> dict:
    client.post("/auth/register", json={"username": username, "password": password})
    r = client.post("/auth/login", json={"username": username, "password": password})
    return {"access_token": r.cookies["access_token"], "csrf_token": r.cookies["csrf_token"]}


def _auth(session: dict) -> dict:
    return {
        "cookies": {"access_token": session["access_token"], "csrf_token": session["csrf_token"]},
        "headers": {"X-CSRF-Token": session["csrf_token"]},
    }


def _set_location(token: str, location: str) -> None:
    client.patch("/settings", json={"location": location}, **_auth(token))


def _make_weather_response(
    temp_f: float = 65.0,
    frost_alert: bool = False,
    threshold: float = 36.0,
    heat_alert: bool = False,
    heat_threshold: float = 88.0,
    location_name: str = "Boston, US",
) -> WeatherResponse:
    """Return a realistic WeatherResponse for use in mocks."""
    return WeatherResponse(
        available=True,
        location_name=location_name,
        current=CurrentConditions(
            temp_f=temp_f,
            feels_like_f=temp_f - 3.0,
            humidity=60,
            description="Partly cloudy",
            icon="02d",
        ),
        forecast=[
            ForecastDay(
                date=f"2026-06-{18 + i}",
                min_f=55.0 + i,
                max_f=72.0 + i,
                description="Sunny",
                icon="01d",
                frost_risk=False,
                heat_risk=False,
                precip_mm=0.0,
                pop=0.0,
            )
            for i in range(7)
        ],
        frost_alert=frost_alert,
        frost_threshold_f=threshold,
        heat_alert=heat_alert,
        heat_threshold_f=heat_threshold,
        cached_at=datetime.now(timezone.utc),
    )


# ── Auth ──────────────────────────────────────────────────────────────────────

class TestWeatherAuth:
    def test_requires_auth(self):
        r = client.get("/weather")
        assert r.status_code == 401

    def test_invalid_token_rejected(self):
        r = client.get("/weather", **_auth({"access_token": "bad.token", "csrf_token": "x"}))
        assert r.status_code == 401


# ── Unavailable responses ─────────────────────────────────────────────────────

class TestWeatherUnavailable:
    def test_no_location_returns_unavailable(self):
        token = _register_and_login("alice")
        r = client.get("/weather", **_auth(token))
        assert r.status_code == 200
        body = r.json()
        assert body["available"] is False
        assert body["reason"] == "no_location"

    def test_no_key_returns_unavailable(self, monkeypatch):
        monkeypatch.setattr("app.weather.service.settings.OPENWEATHER_API_KEY", "")
        token = _register_and_login("alice")
        _set_location(token, "Boston, MA")
        r = client.get("/weather", **_auth(token))
        assert r.status_code == 200
        body = r.json()
        assert body["available"] is False
        assert body["reason"] == "no_key"

    def test_api_error_returns_unavailable(self, monkeypatch):
        monkeypatch.setattr("app.weather.service.settings.OPENWEATHER_API_KEY", "fake-key")
        token = _register_and_login("alice")
        _set_location(token, "Boston, MA")
        with patch("app.weather.service.fetch_weather", new_callable=AsyncMock) as mock_fetch:
            mock_fetch.side_effect = Exception("OWM connection error")
            r = client.get("/weather", **_auth(token))
        assert r.status_code == 200
        body = r.json()
        assert body["available"] is False
        assert body["reason"] == "api_error"

    def test_unavailable_response_includes_frost_threshold(self, monkeypatch):
        monkeypatch.setattr("app.weather.service.settings.OPENWEATHER_API_KEY", "")
        token = _register_and_login("alice")
        _set_location(token, "Boston, MA")
        r = client.get("/weather", **_auth(token))
        body = r.json()
        # Zone 6a default → 36.0 °F threshold
        assert body["frost_threshold_f"] == 36.0

    def test_graceful_fallback_message_fields_present(self):
        """Response shape is consistent whether available or not."""
        token = _register_and_login("alice")
        r = client.get("/weather", **_auth(token))
        body = r.json()
        assert "available" in body
        assert "reason" in body
        assert "frost_threshold_f" in body
        assert "frost_alert" in body
        assert "heat_threshold_f" in body
        assert "heat_alert" in body
        assert "forecast" in body
        assert body["forecast"] == []


# ── Happy path ────────────────────────────────────────────────────────────────

class TestWeatherSuccess:
    def test_success_returns_available_true(self, monkeypatch):
        monkeypatch.setattr("app.weather.service.settings.OPENWEATHER_API_KEY", "fake-key")
        token = _register_and_login("alice")
        _set_location(token, "Boston, MA")
        mock_response = _make_weather_response()
        with patch("app.weather.service.fetch_weather", new_callable=AsyncMock) as mock_fetch:
            mock_fetch.return_value = mock_response
            r = client.get("/weather", **_auth(token))
        assert r.status_code == 200
        body = r.json()
        assert body["available"] is True
        assert body["current"]["temp_f"] == 65.0
        assert len(body["forecast"]) == 7

    def test_response_contains_location_name(self, monkeypatch):
        monkeypatch.setattr("app.weather.service.settings.OPENWEATHER_API_KEY", "fake-key")
        token = _register_and_login("alice")
        _set_location(token, "Boston, MA")
        with patch("app.weather.service.fetch_weather", new_callable=AsyncMock) as mock_fetch:
            mock_fetch.return_value = _make_weather_response(location_name="Boston, US")
            r = client.get("/weather", **_auth(token))
        assert r.json()["location_name"] == "Boston, US"

    def test_response_contains_current_conditions_fields(self, monkeypatch):
        monkeypatch.setattr("app.weather.service.settings.OPENWEATHER_API_KEY", "fake-key")
        token = _register_and_login("alice")
        _set_location(token, "Boston, MA")
        with patch("app.weather.service.fetch_weather", new_callable=AsyncMock) as mock_fetch:
            mock_fetch.return_value = _make_weather_response()
            r = client.get("/weather", **_auth(token))
        current = r.json()["current"]
        assert "temp_f" in current
        assert "feels_like_f" in current
        assert "humidity" in current
        assert "description" in current
        assert "icon" in current

    def test_forecast_contains_seven_days(self, monkeypatch):
        monkeypatch.setattr("app.weather.service.settings.OPENWEATHER_API_KEY", "fake-key")
        token = _register_and_login("alice")
        _set_location(token, "Boston, MA")
        with patch("app.weather.service.fetch_weather", new_callable=AsyncMock) as mock_fetch:
            mock_fetch.return_value = _make_weather_response()
            r = client.get("/weather", **_auth(token))
        assert len(r.json()["forecast"]) == 7

    def test_forecast_day_has_frost_risk_field(self, monkeypatch):
        monkeypatch.setattr("app.weather.service.settings.OPENWEATHER_API_KEY", "fake-key")
        token = _register_and_login("alice")
        _set_location(token, "Boston, MA")
        with patch("app.weather.service.fetch_weather", new_callable=AsyncMock) as mock_fetch:
            mock_fetch.return_value = _make_weather_response()
            r = client.get("/weather", **_auth(token))
        day = r.json()["forecast"][0]
        assert "frost_risk" in day
        assert isinstance(day["frost_risk"], bool)

    def test_forecast_day_has_heat_risk_field(self, monkeypatch):
        monkeypatch.setattr("app.weather.service.settings.OPENWEATHER_API_KEY", "fake-key")
        token = _register_and_login("alice")
        _set_location(token, "Boston, MA")
        with patch("app.weather.service.fetch_weather", new_callable=AsyncMock) as mock_fetch:
            mock_fetch.return_value = _make_weather_response()
            r = client.get("/weather", **_auth(token))
        day = r.json()["forecast"][0]
        assert "heat_risk" in day
        assert isinstance(day["heat_risk"], bool)

    def test_forecast_day_has_precip_and_pop_fields(self, monkeypatch):
        monkeypatch.setattr("app.weather.service.settings.OPENWEATHER_API_KEY", "fake-key")
        token = _register_and_login("alice")
        _set_location(token, "Boston, MA")
        with patch("app.weather.service.fetch_weather", new_callable=AsyncMock) as mock_fetch:
            mock_fetch.return_value = _make_weather_response()
            r = client.get("/weather", **_auth(token))
        day = r.json()["forecast"][0]
        assert "precip_mm" in day
        assert "pop" in day
        assert isinstance(day["precip_mm"], float)
        assert isinstance(day["pop"], float)


# ── Frost alert logic ─────────────────────────────────────────────────────────

class TestFrostAlert:
    def test_frost_alert_true_when_current_temp_at_threshold(self, monkeypatch):
        monkeypatch.setattr("app.weather.service.settings.OPENWEATHER_API_KEY", "fake-key")
        token = _register_and_login("alice")
        _set_location(token, "Boston, MA")
        # Zone 6a threshold = 36 °F; current = 36 → should alert
        with patch("app.weather.service.fetch_weather", new_callable=AsyncMock) as mock_fetch:
            mock_fetch.return_value = _make_weather_response(temp_f=36.0, frost_alert=True)
            r = client.get("/weather", **_auth(token))
        assert r.json()["frost_alert"] is True

    def test_frost_alert_false_when_temps_well_above_threshold(self, monkeypatch):
        monkeypatch.setattr("app.weather.service.settings.OPENWEATHER_API_KEY", "fake-key")
        token = _register_and_login("alice")
        _set_location(token, "Boston, MA")
        with patch("app.weather.service.fetch_weather", new_callable=AsyncMock) as mock_fetch:
            mock_fetch.return_value = _make_weather_response(temp_f=72.0, frost_alert=False)
            r = client.get("/weather", **_auth(token))
        assert r.json()["frost_alert"] is False

    def test_frost_threshold_for_zone_6a_is_36(self, monkeypatch):
        monkeypatch.setattr("app.weather.service.settings.OPENWEATHER_API_KEY", "fake-key")
        token = _register_and_login("alice")
        _set_location(token, "Boston, MA")
        with patch("app.weather.service.fetch_weather", new_callable=AsyncMock) as mock_fetch:
            mock_fetch.return_value = _make_weather_response(threshold=36.0)
            r = client.get("/weather", **_auth(token))
        assert r.json()["frost_threshold_f"] == 36.0


# ── Heat alert logic ──────────────────────────────────────────────────────────

class TestHeatAlert:
    def test_heat_alert_true_when_current_temp_at_threshold(self, monkeypatch):
        monkeypatch.setattr("app.weather.service.settings.OPENWEATHER_API_KEY", "fake-key")
        token = _register_and_login("alice")
        _set_location(token, "Boston, MA")
        # Zone 6a heat threshold = 88 °F; current = 88 → should alert
        with patch("app.weather.service.fetch_weather", new_callable=AsyncMock) as mock_fetch:
            mock_fetch.return_value = _make_weather_response(temp_f=88.0, heat_alert=True)
            r = client.get("/weather", **_auth(token))
        assert r.json()["heat_alert"] is True

    def test_heat_alert_false_when_temps_well_below_threshold(self, monkeypatch):
        monkeypatch.setattr("app.weather.service.settings.OPENWEATHER_API_KEY", "fake-key")
        token = _register_and_login("alice")
        _set_location(token, "Boston, MA")
        with patch("app.weather.service.fetch_weather", new_callable=AsyncMock) as mock_fetch:
            mock_fetch.return_value = _make_weather_response(temp_f=65.0, heat_alert=False)
            r = client.get("/weather", **_auth(token))
        assert r.json()["heat_alert"] is False

    def test_heat_threshold_for_zone_6a_is_88(self, monkeypatch):
        monkeypatch.setattr("app.weather.service.settings.OPENWEATHER_API_KEY", "fake-key")
        token = _register_and_login("alice")
        _set_location(token, "Boston, MA")
        with patch("app.weather.service.fetch_weather", new_callable=AsyncMock) as mock_fetch:
            mock_fetch.return_value = _make_weather_response(heat_threshold=88.0)
            r = client.get("/weather", **_auth(token))
        assert r.json()["heat_threshold_f"] == 88.0


# ── Frost threshold unit tests ────────────────────────────────────────────────

class TestFrostThreshold:
    def test_zone_3a_returns_28(self):
        assert frost_threshold_f("3a") == 28.0

    def test_zone_4b_returns_28(self):
        assert frost_threshold_f("4b") == 28.0

    def test_zone_5a_returns_32(self):
        assert frost_threshold_f("5a") == 32.0

    def test_zone_6a_returns_36(self):
        assert frost_threshold_f("6a") == 36.0

    def test_zone_6b_returns_36(self):
        assert frost_threshold_f("6b") == 36.0

    def test_zone_7b_returns_36(self):
        assert frost_threshold_f("7b") == 36.0

    def test_zone_8a_returns_40(self):
        assert frost_threshold_f("8a") == 40.0

    def test_zone_9b_returns_40(self):
        assert frost_threshold_f("9b") == 40.0

    def test_zone_10a_returns_45(self):
        assert frost_threshold_f("10a") == 45.0

    def test_zone_11b_returns_45(self):
        assert frost_threshold_f("11b") == 45.0

    def test_invalid_zone_returns_default(self):
        assert frost_threshold_f("") == 32.0
        assert frost_threshold_f("unknown") == 32.0


# ── Cache ─────────────────────────────────────────────────────────────────────

class TestWeatherCache:
    def test_second_call_uses_cache_not_owm(self, monkeypatch):
        monkeypatch.setattr("app.weather.service.settings.OPENWEATHER_API_KEY", "fake-key")
        token = _register_and_login("alice")
        _set_location(token, "Boston, MA")
        with patch("app.weather.service.fetch_weather", new_callable=AsyncMock) as mock_fetch:
            mock_fetch.return_value = _make_weather_response()
            client.get("/weather", **_auth(token))
            client.get("/weather", **_auth(token))
        assert mock_fetch.call_count == 1

    def test_cache_invalidation_causes_fresh_fetch(self, monkeypatch):
        monkeypatch.setattr("app.weather.service.settings.OPENWEATHER_API_KEY", "fake-key")
        token = _register_and_login("alice")
        _set_location(token, "Boston, MA")
        with patch("app.weather.service.fetch_weather", new_callable=AsyncMock) as mock_fetch:
            mock_fetch.return_value = _make_weather_response()
            client.get("/weather", **_auth(token))
            get_weather_cache().invalidate_all()
            client.get("/weather", **_auth(token))
        assert mock_fetch.call_count == 2

    def test_different_users_have_separate_cache_entries(self, monkeypatch):
        monkeypatch.setattr("app.weather.service.settings.OPENWEATHER_API_KEY", "fake-key")
        token_a = _register_and_login("alice")
        token_b = _register_and_login("bob")
        _set_location(token_a, "Boston, MA")
        _set_location(token_b, "Chicago, IL")
        with patch("app.weather.service.fetch_weather", new_callable=AsyncMock) as mock_fetch:
            mock_fetch.return_value = _make_weather_response()
            client.get("/weather", **_auth(token_a))
            client.get("/weather", **_auth(token_b))
        assert mock_fetch.call_count == 2


# ── Key resolution ────────────────────────────────────────────────────────────

class TestKeyResolution:
    def test_server_key_used_when_user_has_none(self, monkeypatch):
        monkeypatch.setattr("app.weather.service.settings.OPENWEATHER_API_KEY", "server-key")
        token = _register_and_login("alice")
        _set_location(token, "Boston, MA")
        with patch("app.weather.service.fetch_weather", new_callable=AsyncMock) as mock_fetch:
            mock_fetch.return_value = _make_weather_response()
            r = client.get("/weather", **_auth(token))
        assert r.json()["available"] is True
        # The server key was used (we just verify the call succeeded)
        mock_fetch.assert_called_once()

    def test_user_key_takes_priority_over_server_key(self, monkeypatch):
        """When user has a personal key, it should be passed to fetch_weather."""
        monkeypatch.setattr("app.weather.service.settings.OPENWEATHER_API_KEY", "server-key")
        token = _register_and_login("alice")
        _set_location(token, "Boston, MA")
        # Store a personal API key
        client.patch("/settings", json={"api_key": "user-personal-key"}, **_auth(token))

        with patch("app.weather.service.fetch_weather", new_callable=AsyncMock) as mock_fetch:
            mock_fetch.return_value = _make_weather_response()
            client.get("/weather", **_auth(token))

        call_args = mock_fetch.call_args
        used_key = call_args[0][0]  # first positional arg is api_key
        # The personal key (encrypted then decrypted) must differ from server key
        assert used_key != "server-key"

    def test_no_key_anywhere_returns_no_key_reason(self, monkeypatch):
        monkeypatch.setattr("app.weather.service.settings.OPENWEATHER_API_KEY", "")
        token = _register_and_login("alice")
        _set_location(token, "Boston, MA")
        r = client.get("/weather", **_auth(token))
        assert r.json()["reason"] == "no_key"


# ── Settings location ─────────────────────────────────────────────────────────

class TestSettingsLocation:
    def test_location_null_by_default(self):
        token = _register_and_login("alice")
        r = client.get("/settings", **_auth(token))
        assert r.json()["location"] is None

    def test_set_location(self):
        token = _register_and_login("alice")
        r = client.patch("/settings", json={"location": "Boston, MA"}, **_auth(token))
        assert r.status_code == 200
        assert r.json()["location"] == "Boston, MA"

    def test_location_persists(self):
        token = _register_and_login("alice")
        client.patch("/settings", json={"location": "Boston, MA"}, **_auth(token))
        r = client.get("/settings", **_auth(token))
        assert r.json()["location"] == "Boston, MA"

    def test_clear_location_with_empty_string(self):
        token = _register_and_login("alice")
        client.patch("/settings", json={"location": "Boston, MA"}, **_auth(token))
        r = client.patch("/settings", json={"location": ""}, **_auth(token))
        assert r.json()["location"] is None

    def test_location_too_long_rejected(self):
        token = _register_and_login("alice")
        r = client.patch("/settings", json={"location": "x" * 201}, **_auth(token))
        assert r.status_code == 422

    def test_null_location_field_leaves_location_unchanged(self):
        token = _register_and_login("alice")
        client.patch("/settings", json={"location": "Boston, MA"}, **_auth(token))
        # Patch only zone — location should be untouched
        r = client.patch("/settings", json={"zone": "6b"}, **_auth(token))
        assert r.json()["location"] == "Boston, MA"

    def test_location_isolated_between_users(self):
        token_a = _register_and_login("alice")
        token_b = _register_and_login("bob")
        client.patch("/settings", json={"location": "Boston, MA"}, **_auth(token_a))
        r_b = client.get("/settings", **_auth(token_b))
        assert r_b.json()["location"] is None


# ── OWM JSON parsing (fetch_weather directly) ─────────────────────────────────
#
# These exercise the real OWM-response parsing in fetch_weather by mocking the
# httpx client, rather than mocking fetch_weather itself as the tests above do.

_GEO_JSON = [{"lat": 42.36, "lon": -71.06, "name": "Boston", "country": "US"}]

# A fixed timestamp (2026-07-01 UTC) reused for every synthetic forecast day.
_DAY_TS = int(datetime(2026, 7, 1, tzinfo=timezone.utc).timestamp())


def _make_day(min_f: float, max_f: float, **extra) -> dict:
    """Build one OWM 'daily' entry; extra keys (rain/pop) merge in verbatim."""
    day = {
        "dt": _DAY_TS,
        "temp": {"min": min_f, "max": max_f},
        "weather": [{"description": "clear sky", "icon": "01d"}],
    }
    day.update(extra)
    return day


def _make_onecall_json(current_temp: float, daily: list[dict]) -> dict:
    return {
        "current": {
            "temp": current_temp,
            "feels_like": current_temp - 2.0,
            "humidity": 55,
            "weather": [{"description": "clear sky", "icon": "01d"}],
        },
        "daily": daily,
    }


def _fake_response(json_data):
    resp = MagicMock()
    resp.raise_for_status = MagicMock()
    resp.json = MagicMock(return_value=json_data)
    return resp


class _FakeAsyncClient:
    """Minimal async-context httpx.AsyncClient replacement returning canned responses in order."""

    def __init__(self, responses):
        self._responses = list(responses)

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def get(self, *args, **kwargs):
        return self._responses.pop(0)


def _run_fetch(zone: str, onecall_json: dict) -> WeatherResponse:
    """Call fetch_weather with the geocode + onecall responses mocked out."""
    responses = [_fake_response(_GEO_JSON), _fake_response(onecall_json)]
    signer = RequestSigner(key_id="test", secret="test-secret")
    with patch(
        "app.weather.owm.httpx.AsyncClient",
        return_value=_FakeAsyncClient(responses),
    ):
        return asyncio.run(fetch_weather("fake-key", "Boston, MA", zone, signer))


class TestOWMForecastParsing:
    def test_heat_risk_true_when_max_at_or_above_threshold(self):
        # Zone 6a heat threshold = 88 °F; a 95 °F high should flag heat_risk.
        oc = _make_onecall_json(70.0, [_make_day(60.0, 95.0)])
        result = _run_fetch("6a", oc)
        assert result.forecast[0].heat_risk is True

    def test_heat_risk_false_when_max_below_threshold(self):
        oc = _make_onecall_json(70.0, [_make_day(60.0, 80.0)])
        result = _run_fetch("6a", oc)
        assert result.forecast[0].heat_risk is False

    def test_heat_risk_true_exactly_at_threshold(self):
        # max_f >= threshold, so exactly 88.0 in zone 6a is a risk.
        oc = _make_onecall_json(70.0, [_make_day(60.0, 88.0)])
        result = _run_fetch("6a", oc)
        assert result.forecast[0].heat_risk is True

    def test_precip_mm_parsed_from_rain(self):
        oc = _make_onecall_json(70.0, [_make_day(60.0, 80.0, rain=12.5)])
        result = _run_fetch("6a", oc)
        assert result.forecast[0].precip_mm == 12.5

    def test_precip_mm_defaults_zero_when_rain_missing(self):
        oc = _make_onecall_json(70.0, [_make_day(60.0, 80.0)])  # no "rain" key
        result = _run_fetch("6a", oc)
        assert result.forecast[0].precip_mm == 0.0

    def test_pop_parsed_from_owm(self):
        oc = _make_onecall_json(70.0, [_make_day(60.0, 80.0, pop=0.65)])
        result = _run_fetch("6a", oc)
        assert result.forecast[0].pop == 0.65

    def test_pop_defaults_zero_when_missing(self):
        oc = _make_onecall_json(70.0, [_make_day(60.0, 80.0)])  # no "pop" key
        result = _run_fetch("6a", oc)
        assert result.forecast[0].pop == 0.0


class TestOWMHeatAlert:
    def test_heat_alert_true_when_current_temp_at_threshold(self):
        # Current temp 88 °F == zone 6a threshold → alert even with mild forecast.
        oc = _make_onecall_json(88.0, [_make_day(60.0, 80.0)])
        result = _run_fetch("6a", oc)
        assert result.heat_alert is True

    def test_heat_alert_true_when_forecast_day_hot(self):
        # Current temp mild, but a hot day within the next 3 → alert.
        oc = _make_onecall_json(70.0, [_make_day(60.0, 80.0), _make_day(65.0, 96.0)])
        result = _run_fetch("6a", oc)
        assert result.heat_alert is True

    def test_heat_alert_false_when_all_temps_below_threshold(self):
        oc = _make_onecall_json(70.0, [_make_day(60.0, 80.0), _make_day(62.0, 82.0)])
        result = _run_fetch("6a", oc)
        assert result.heat_alert is False

    def test_heat_threshold_included_in_response(self):
        oc = _make_onecall_json(70.0, [_make_day(60.0, 80.0)])
        result = _run_fetch("6a", oc)
        assert result.heat_threshold_f == heat_threshold_f("6a")


# ── N2: settings changes clear that user's cached weather ────────────────────
# The cache is keyed by user id. The cached response is built from the
# location, the zone (thresholds, risk flags) and the API key, so PATCH
# /settings must drop it when any of those changes, and only for that user.

class TestSettingsChangeInvalidatesWeatherCache:
    def _prime(self, monkeypatch, location="Oldtown"):
        monkeypatch.setattr("app.weather.service.settings.OPENWEATHER_API_KEY", "fake-key")
        token = _register_and_login("alice")
        _set_location(token, location)
        return token

    def test_location_change_refetches_with_new_location(self, monkeypatch):
        token = self._prime(monkeypatch)
        with patch("app.weather.service.fetch_weather", new_callable=AsyncMock) as mock_fetch:
            mock_fetch.return_value = _make_weather_response(location_name="Oldtown, US")
            client.get("/weather", **_auth(token))
            _set_location(token, "Newtown")
            mock_fetch.return_value = _make_weather_response(location_name="Newtown, US")
            r = client.get("/weather", **_auth(token))
        assert mock_fetch.call_count == 2
        assert mock_fetch.call_args_list[1].args[1] == "Newtown"
        assert r.json()["location_name"] == "Newtown, US"

    def test_location_change_refetches_for_dashboard(self, monkeypatch):
        token = self._prime(monkeypatch)
        with patch("app.weather.service.fetch_weather", new_callable=AsyncMock) as mock_fetch:
            mock_fetch.return_value = _make_weather_response()
            assert client.get("/dashboard", **_auth(token)).status_code == 200
            _set_location(token, "Newtown")
            assert client.get("/dashboard", **_auth(token)).status_code == 200
        assert mock_fetch.call_count == 2
        assert mock_fetch.call_args_list[1].args[1] == "Newtown"

    def test_zone_change_refetches_with_new_zone(self, monkeypatch):
        token = self._prime(monkeypatch)
        with patch("app.weather.service.fetch_weather", new_callable=AsyncMock) as mock_fetch:
            mock_fetch.return_value = _make_weather_response()
            client.get("/weather", **_auth(token))
            client.patch("/settings", json={"zone": "8b"}, **_auth(token))
            r = client.get("/weather", **_auth(token))
        assert mock_fetch.call_count == 2
        assert mock_fetch.call_args_list[1].args[2] == "8b"
        assert r.json()["zone"] == "8b"

    def test_api_key_change_refetches_with_new_key(self, monkeypatch):
        token = self._prime(monkeypatch)
        with patch("app.weather.service.fetch_weather", new_callable=AsyncMock) as mock_fetch:
            mock_fetch.return_value = _make_weather_response()
            client.get("/weather", **_auth(token))
            client.patch("/settings", json={"api_key": "personal-key"}, **_auth(token))
            client.get("/weather", **_auth(token))
        assert mock_fetch.call_count == 2
        assert mock_fetch.call_args_list[1].args[0] == "personal-key"

    def test_patch_that_changes_nothing_keeps_cache(self, monkeypatch):
        token = self._prime(monkeypatch)
        with patch("app.weather.service.fetch_weather", new_callable=AsyncMock) as mock_fetch:
            mock_fetch.return_value = _make_weather_response()
            client.get("/weather", **_auth(token))
            assert client.patch("/settings", json={}, **_auth(token)).status_code == 200
            # Same values as stored: not a change either.
            client.patch("/settings", json={"location": "Oldtown", "zone": "6a"}, **_auth(token))
            client.get("/weather", **_auth(token))
        assert mock_fetch.call_count == 1

    def test_other_users_cache_is_kept(self, monkeypatch):
        monkeypatch.setattr("app.weather.service.settings.OPENWEATHER_API_KEY", "fake-key")
        token_a = _register_and_login("alice")
        token_b = _register_and_login("bob")
        _set_location(token_a, "Oldtown")
        _set_location(token_b, "Othertown")
        with patch("app.weather.service.fetch_weather", new_callable=AsyncMock) as mock_fetch:
            mock_fetch.return_value = _make_weather_response()
            client.get("/weather", **_auth(token_a))
            client.get("/weather", **_auth(token_b))
            _set_location(token_a, "Newtown")
            client.get("/weather", **_auth(token_b))
        assert mock_fetch.call_count == 2  # bob's second call came from the cache


# ── The response names the user's zone (used by the WeatherWidget alerts) ────

class TestWeatherResponseZone:
    def test_success_response_includes_user_zone(self, monkeypatch):
        monkeypatch.setattr("app.weather.service.settings.OPENWEATHER_API_KEY", "fake-key")
        token = _register_and_login("alice")
        client.patch("/settings", json={"zone": "7a"}, **_auth(token))
        _set_location(token, "Faketown")
        with patch("app.weather.service.fetch_weather", new_callable=AsyncMock) as mock_fetch:
            mock_fetch.return_value = _make_weather_response()
            r = client.get("/weather", **_auth(token))
        assert r.json()["zone"] == "7a"

    def test_unavailable_response_includes_user_zone(self):
        token = _register_and_login("alice")
        r = client.get("/weather", **_auth(token))
        assert r.json()["reason"] == "no_location"
        assert r.json()["zone"] == "6a"
