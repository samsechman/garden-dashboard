"""
Weather service: key resolution, cache management, and OWM dispatch.

Key priority:
  1. User's personal OWM key (decrypted from DB)
  2. Server-level OPENWEATHER_API_KEY from .env
  3. None → return unavailable response

The RequestSigner instance is created once at import time using the app's
SECRET_KEY as the signing secret; all outbound OWM calls carry the resulting
HMAC headers.
"""
import logging

import httpx

from ..config import settings
from ..models.user import User
from ..schemas.weather import WeatherResponse
from ..signing import RequestSigner
from .cache import get_weather_cache
from .frost import frost_threshold_f
from .owm import fetch_weather

_log = logging.getLogger("garden")

# One signer shared across all outbound weather calls.
# Initialized at import time — settings.SECRET_KEY is available then because
# conftest.py sets env vars before any app module is imported.
_signer = RequestSigner(key_id="owm", secret=settings.SECRET_KEY)


async def get_weather_for_user(user: User) -> WeatherResponse:
    threshold = frost_threshold_f(user.zone)

    # Check in-process cache first.
    cache = get_weather_cache()
    cached = cache.get(user.id)
    if cached is not None:
        return cached

    if not user.location:
        return WeatherResponse(
            available=False,
            reason="no_location",
            frost_threshold_f=threshold,
            zone=user.zone,
        )

    api_key = _resolve_api_key(user)
    if not api_key:
        return WeatherResponse(
            available=False,
            reason="no_key",
            frost_threshold_f=threshold,
            zone=user.zone,
        )

    try:
        result = await fetch_weather(api_key, user.location, user.zone, _signer)
        result = result.model_copy(update={"zone": user.zone})
        cache.set(user.id, result)
        return result
    except Exception as exc:
        # Never log the exception object, its traceback or the request URL:
        # httpx's messages carry the full OWM URL, whose query string holds the
        # API key (appid) and the user's location (q). Log the HTTP status code
        # and the exception class name only.
        status = exc.response.status_code if isinstance(exc, httpx.HTTPStatusError) else None
        _log.error(
            "OWM fetch failed for user %d: %s (HTTP status %s)",
            user.id,
            type(exc).__name__,
            status if status is not None else "n/a",
            extra={"event_type": "weather_fetch_failed"},
        )
        return WeatherResponse(
            available=False,
            reason="api_error",
            frost_threshold_f=threshold,
            zone=user.zone,
        )


def _resolve_api_key(user: User) -> str | None:
    """Return the OWM API key to use: user's personal key first, server key second."""
    if user.encrypted_api_key:
        try:
            return settings.fernet.decrypt(user.encrypted_api_key.encode()).decode()
        except Exception:
            _log.warning("Failed to decrypt API key for user %d", user.id)

    if settings.OPENWEATHER_API_KEY:
        return settings.OPENWEATHER_API_KEY

    return None
