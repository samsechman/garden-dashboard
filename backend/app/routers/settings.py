import logging

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from ..config import settings as app_settings
from ..database import get_db
from ..dependencies.auth import get_current_user
from ..models.user import User
from ..schemas.settings import SettingsPatchRequest, SettingsResponse
from ..weather.cache import get_weather_cache

router = APIRouter(prefix="/settings", tags=["settings"])
_log = logging.getLogger("garden.security")


def _encrypt(value: str) -> str:
    return app_settings.fernet.encrypt(value.encode()).decode()


def _to_response(user: User) -> SettingsResponse:
    return SettingsResponse(
        username=user.username,
        zone=user.zone,
        has_api_key=user.encrypted_api_key is not None,
        location=user.location,
    )


@router.get("", response_model=SettingsResponse)
def get_settings(
    current_user: User = Depends(get_current_user),
) -> SettingsResponse:
    return _to_response(current_user)


@router.patch("", response_model=SettingsResponse, status_code=status.HTTP_200_OK)
def patch_settings(
    body: SettingsPatchRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> SettingsResponse:
    # The cached weather (weather/cache.py, keyed by user id) is built from the
    # location, the zone (frost/heat thresholds and per-day risk flags) and the
    # API key, so it must be dropped when any of them changes.
    weather_inputs_changed = False

    if body.zone is not None:
        if body.zone != current_user.zone:
            weather_inputs_changed = True
        current_user.zone = body.zone
        _log.info(
            "Zone updated to '%s' for user '%s'",
            body.zone,
            current_user.username,
            extra={"event_type": "zone_updated"},
        )

    if body.api_key is not None:
        if body.api_key == "":
            if current_user.encrypted_api_key is not None:
                weather_inputs_changed = True
            current_user.encrypted_api_key = None
            _log.info(
                "API key cleared for user '%s'",
                current_user.username,
                extra={"event_type": "api_key_cleared"},
            )
        else:
            # The stored key is encrypted, so a new value is always treated
            # as a change.
            weather_inputs_changed = True
            current_user.encrypted_api_key = _encrypt(body.api_key)
            _log.info(
                "API key updated for user '%s'",
                current_user.username,
                extra={"event_type": "api_key_updated"},
            )

    if body.location is not None:
        new_location = body.location or None  # "" → clear
        if new_location != current_user.location:
            weather_inputs_changed = True
        current_user.location = new_location
        _log.info(
            "Location updated for user '%s'",
            current_user.username,
            extra={"event_type": "location_updated"},
        )

    db.commit()
    if weather_inputs_changed:
        get_weather_cache().invalidate(current_user.id)
    db.refresh(current_user)
    return _to_response(current_user)
