"""
OpenWeatherMap HTTP client.

All outbound requests are signed with the app's RequestSigner so that
calls to external services follow the same signing discipline established
in step 10, even though OWM itself ignores the extra headers.

Call sequence:
  1. Geocoding API  → lat/lon for the user's location string
  2. One Call 3.0   → current conditions + 8-day daily forecast
"""
import logging
from datetime import datetime, timezone

import httpx

from ..schemas.weather import CurrentConditions, ForecastDay, WeatherResponse
from ..signing import RequestSigner
from .frost import frost_threshold_f
from .heat import heat_threshold_f

_log = logging.getLogger("garden")

_OWM_BASE = "https://api.openweathermap.org"
_GEO_PATH = "/geo/1.0/direct"
_ONECALL_PATH = "/data/3.0/onecall"


async def fetch_weather(
    api_key: str,
    location: str,
    zone: str,
    signer: RequestSigner,
) -> WeatherResponse:
    """
    Fetch current conditions and 7-day forecast from OpenWeatherMap.

    Raises httpx.HTTPStatusError, httpx.RequestError, KeyError, or ValueError
    on any failure — callers should catch Exception and return an unavailable
    WeatherResponse.
    """
    async with httpx.AsyncClient(timeout=10.0) as client:
        # ── Step 1: geocode location string → lat/lon ─────────────────────
        geo_headers = signer.sign("GET", _GEO_PATH)
        geo_resp = await client.get(
            f"{_OWM_BASE}{_GEO_PATH}",
            params={"q": location, "limit": 1, "appid": api_key},
            headers=geo_headers,
        )
        geo_resp.raise_for_status()
        geo_data = geo_resp.json()
        if not geo_data:
            raise ValueError(f"Location not found by OWM geocoding: {location!r}")

        lat: float = geo_data[0]["lat"]
        lon: float = geo_data[0]["lon"]
        display_name: str = geo_data[0].get("name", location)
        country: str = geo_data[0].get("country", "")
        if country:
            display_name = f"{display_name}, {country}"

        # ── Step 2: One Call 3.0 → current + 8-day daily ──────────────────
        onecall_headers = signer.sign("GET", _ONECALL_PATH)
        oc_resp = await client.get(
            f"{_OWM_BASE}{_ONECALL_PATH}",
            params={
                "lat": lat,
                "lon": lon,
                "appid": api_key,
                "units": "imperial",
                "exclude": "minutely,hourly,alerts",
            },
            headers=onecall_headers,
        )
        oc_resp.raise_for_status()
        oc = oc_resp.json()

    threshold = frost_threshold_f(zone)
    heat_threshold = heat_threshold_f(zone)

    # ── Parse current conditions ───────────────────────────────────────────
    curr = oc["current"]
    current = CurrentConditions(
        temp_f=round(curr["temp"], 1),
        feels_like_f=round(curr["feels_like"], 1),
        humidity=int(curr["humidity"]),
        description=curr["weather"][0]["description"].capitalize(),
        icon=curr["weather"][0]["icon"],
    )

    # ── Parse daily forecast: first 7 days (index 0 = today, 1-6 = next 6) ─
    forecast: list[ForecastDay] = []
    for day in oc["daily"][:7]:
        day_date = datetime.fromtimestamp(day["dt"], tz=timezone.utc).date()
        min_f = round(day["temp"]["min"], 1)
        max_f = round(day["temp"]["max"], 1)
        forecast.append(ForecastDay(
            date=day_date.isoformat(),
            min_f=min_f,
            max_f=max_f,
            description=day["weather"][0]["description"].capitalize(),
            icon=day["weather"][0]["icon"],
            frost_risk=min_f < threshold,
            heat_risk=max_f >= heat_threshold,
            # "rain" is in mm and absent on dry days; "pop" is 0.0–1.0.
            precip_mm=day.get("rain", 0.0),
            pop=day.get("pop", 0.0),
        ))

    # Frost alert fires if current temp is at/below threshold or any of the
    # next 3 forecast days have a minimum below the threshold.
    frost_alert = (
        current.temp_f <= threshold
        or any(d.frost_risk for d in forecast[:3])
    )

    # Heat alert fires if current temp is at/above the heat threshold or any of
    # the next 3 forecast days have a maximum at/above the heat threshold.
    heat_alert = (
        current.temp_f >= heat_threshold
        or any(d.heat_risk for d in forecast[:3])
    )

    return WeatherResponse(
        available=True,
        location_name=display_name,
        current=current,
        forecast=forecast,
        frost_alert=frost_alert,
        frost_threshold_f=threshold,
        heat_alert=heat_alert,
        heat_threshold_f=heat_threshold,
        cached_at=datetime.now(timezone.utc),
    )
