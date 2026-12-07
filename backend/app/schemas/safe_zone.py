import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.config import settings
from app.services.geo import reject_non_finite, validate_latitude, validate_longitude


def _validate_radius(value: float) -> float:
    reject_non_finite(value, "radius_meters")
    if not (settings.safe_zone_min_radius_meters <= value <= settings.safe_zone_max_radius_meters):
        raise ValueError(
            "radius_meters must be between "
            f"{settings.safe_zone_min_radius_meters} and {settings.safe_zone_max_radius_meters}"
        )
    return value


def _validate_name(value: str) -> str:
    trimmed = value.strip()
    if not trimmed:
        raise ValueError("name must not be empty")
    return trimmed


class SafeZoneCreate(BaseModel):
    """
    Fields a caregiver may set when creating a safe zone. No id,
    patient_id, is_active, or timestamp fields exist here — those are
    controlled by the backend (patient_id comes from the authorized
    URL path, never the request body; see app/api/safe_zones.py).
    """

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=150)
    latitude: float
    longitude: float
    radius_meters: float
    schedule_enabled: bool = False
    active_start_time: str | None = Field(default=None, max_length=5)
    active_end_time: str | None = Field(default=None, max_length=5)
    active_days: str | None = Field(default=None, max_length=50)

    @field_validator("name")
    @classmethod
    def _check_name(cls, value: str) -> str:
        return _validate_name(value)

    @field_validator("latitude")
    @classmethod
    def _check_latitude(cls, value: float) -> float:
        return validate_latitude(value)

    @field_validator("longitude")
    @classmethod
    def _check_longitude(cls, value: float) -> float:
        return validate_longitude(value)

    @field_validator("radius_meters")
    @classmethod
    def _check_radius(cls, value: float) -> float:
        return _validate_radius(value)


class SafeZoneUpdate(BaseModel):
    """
    Partial update (PATCH semantics), matching the pattern established
    for patients in Phase 5: every field optional, only fields present
    in the request are applied. No id, patient_id, created_at, or
    updated_at fields exist here.
    """

    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=150)
    latitude: float | None = None
    longitude: float | None = None
    radius_meters: float | None = None
    is_active: bool | None = None
    schedule_enabled: bool | None = None
    active_start_time: str | None = Field(default=None, max_length=5)
    active_end_time: str | None = Field(default=None, max_length=5)
    active_days: str | None = Field(default=None, max_length=50)

    @field_validator("name")
    @classmethod
    def _check_name(cls, value: str | None) -> str | None:
        return None if value is None else _validate_name(value)

    @field_validator("latitude")
    @classmethod
    def _check_latitude(cls, value: float | None) -> float | None:
        return None if value is None else validate_latitude(value)

    @field_validator("longitude")
    @classmethod
    def _check_longitude(cls, value: float | None) -> float | None:
        return None if value is None else validate_longitude(value)

    @field_validator("radius_meters")
    @classmethod
    def _check_radius(cls, value: float | None) -> float | None:
        return None if value is None else _validate_radius(value)


class SafeZoneResponse(BaseModel):
    """
    Safe, explicit safe-zone representation. Fields are listed by hand
    so the ORM's `patient` relationship never leaks into this
    response.
    """

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    patient_id: uuid.UUID
    name: str
    latitude: float
    longitude: float
    radius_meters: float
    is_active: bool
    created_at: datetime
    updated_at: datetime
    # B7 schedule fields
    schedule_enabled: bool = False
    active_start_time: str | None = None
    active_end_time: str | None = None
    active_days: str | None = None
