from typing import Optional

from pydantic import BaseModel, field_validator

# All valid USDA Plant Hardiness Zones from 3a to 11b.
VALID_ZONES: list[str] = [
    "3a", "3b",
    "4a", "4b",
    "5a", "5b",
    "6a", "6b",
    "7a", "7b",
    "8a", "8b",
    "9a", "9b",
    "10a", "10b",
    "11a", "11b",
]


class SettingsResponse(BaseModel):
    """Returned by GET /settings and PATCH /settings.
    The API key is never included — only a boolean flag indicating whether
    one is stored."""
    username: str
    zone: str
    has_api_key: bool
    location: Optional[str]


class SettingsPatchRequest(BaseModel):
    """Partial update for user settings.

    zone     — None means leave unchanged; any valid USDA zone string to update.
    api_key  — None means leave unchanged; "" (empty string) to clear the stored
               key; any non-empty string to replace the stored key.
    location — None means leave unchanged; "" (empty string) to clear; any
               non-empty string to set the city/region used for weather lookups.
    """
    zone: Optional[str] = None
    api_key: Optional[str] = None
    location: Optional[str] = None

    @field_validator("zone")
    @classmethod
    def validate_zone(cls, v: Optional[str]) -> Optional[str]:
        if v is not None and v not in VALID_ZONES:
            raise ValueError(f"Zone must be one of: {', '.join(VALID_ZONES)}")
        return v

    @field_validator("api_key")
    @classmethod
    def validate_api_key(cls, v: Optional[str]) -> Optional[str]:
        if v is not None and len(v) > 256:
            raise ValueError("API key must be at most 256 characters.")
        return v

    @field_validator("location")
    @classmethod
    def validate_location(cls, v: Optional[str]) -> Optional[str]:
        if v is not None and len(v) > 200:
            raise ValueError("Location must be at most 200 characters.")
        return v
