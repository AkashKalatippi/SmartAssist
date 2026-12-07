import enum
import math
import uuid
from datetime import datetime, timedelta, timezone

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.core.config import settings


def _reject_non_finite(value: float, field_name: str) -> None:
    if math.isnan(value) or math.isinf(value):
        raise ValueError(f"{field_name} must be a finite number")


class LocationSubmission(BaseModel):
    """
    Submitted by the patient's tracking page. Deliberately has no
    patient_id field: the patient is always derived from
    tracking_token alone, so there is nothing for a malicious client
    to spoof by supplying someone else's identifier (see
    docs/patient-tracking.md, "Authorization" section).
    """

    model_config = ConfigDict(extra="forbid")

    tracking_token: str = Field(min_length=1, max_length=200)
    latitude: float
    longitude: float
    accuracy: float | None = None
    altitude: float | None = None
    speed: float | None = None
    heading: float | None = None
    timestamp: datetime

    # Battery / device status — all optional.
    # battery_level: fraction 0.0–1.0 from the Battery Status API.
    # None means "Battery API unavailable on this device" — never guessed.
    battery_level: float | None = None
    is_charging: bool | None = None
    # is_heartbeat: True when sent by the 60-second keepalive timer (no GPS movement).
    is_heartbeat: bool = False

    @field_validator("latitude")
    @classmethod
    def _validate_latitude(cls, value: float) -> float:
        _reject_non_finite(value, "latitude")
        if not (-90 <= value <= 90):
            raise ValueError("latitude must be between -90 and 90")
        return value

    @field_validator("longitude")
    @classmethod
    def _validate_longitude(cls, value: float) -> float:
        _reject_non_finite(value, "longitude")
        if not (-180 <= value <= 180):
            raise ValueError("longitude must be between -180 and 180")
        return value

    @field_validator("accuracy", "speed")
    @classmethod
    def _validate_non_negative(cls, value: float | None) -> float | None:
        if value is None:
            return None
        _reject_non_finite(value, "value")
        if value < 0:
            raise ValueError("value must not be negative")
        return value

    @field_validator("altitude")
    @classmethod
    def _validate_altitude(cls, value: float | None) -> float | None:
        if value is None:
            return None
        _reject_non_finite(value, "altitude")
        return value

    @field_validator("heading")
    @classmethod
    def _validate_heading(cls, value: float | None) -> float | None:
        if value is None:
            return None
        _reject_non_finite(value, "heading")
        if not (0 <= value < 360):
            raise ValueError("heading must be between 0 and 360")
        return value

    @field_validator("battery_level")
    @classmethod
    def _validate_battery_level(cls, value: float | None) -> float | None:
        if value is None:
            return None
        _reject_non_finite(value, "battery_level")
        if not (0.0 <= value <= 1.0):
            raise ValueError("battery_level must be between 0.0 and 1.0")
        return value

    @field_validator("timestamp")
    @classmethod
    def _validate_and_normalize_timestamp(cls, value: datetime) -> datetime:
        if value.tzinfo is None:
            raise ValueError("timestamp must be timezone-aware")
        value_utc = value.astimezone(timezone.utc)
        max_future = datetime.now(timezone.utc) + timedelta(
            seconds=settings.location_max_future_skew_seconds
        )
        if value_utc > max_future:
            raise ValueError(
                "timestamp is too far in the future "
                f"(allowed skew: {settings.location_max_future_skew_seconds}s)"
            )
        return value_utc


class LocationSubmissionResponse(BaseModel):
    """Deliberately minimal — never echoes back patient information."""

    status: str = "recorded"


class TrackingCredentialIssued(BaseModel):
    """
    Returned only once, at creation time — this is the one place the
    raw tracking token is ever exposed. It is never returned again by
    any other endpoint (see app/schemas/patient.py::PatientResponse,
    which has no tracking-related field at all).
    """

    tracking_token: str
    patient_id: uuid.UUID
    created_at: datetime


class TrackingCredentialRevoked(BaseModel):
    status: str = "revoked"


class TrackingStatus(str, enum.Enum):
    """
    Technical tracking-freshness states only — never a medical
    condition or risk level (see docs/real-time-tracking.md). Kept to
    three states deliberately: a fourth "OFFLINE" state would need a
    distinct, real signal beyond "how old is the last location," which
    doesn't exist yet (no heartbeat mechanism), so adding one now
    would just be a second arbitrary time threshold with no real
    semantic difference from STALE.
    """

    ACTIVE = "ACTIVE"
    STALE = "STALE"
    NEVER_REPORTED = "NEVER_REPORTED"


class LatestLocationInfo(BaseModel):
    """
    Safe, explicit representation of one location row. Deliberately
    excludes anything related to the tracking credential that
    produced it — the caregiver viewing this never needs, and never
    receives, the patient's tracking token or its hash.
    """

    model_config = ConfigDict(from_attributes=True)

    location_id: uuid.UUID = Field(validation_alias="id")
    patient_id: uuid.UUID
    latitude: float
    longitude: float
    accuracy: float | None
    altitude: float | None
    speed: float | None
    heading: float | None
    timestamp: datetime
    battery_level: float | None = None
    is_charging: bool | None = None
    is_heartbeat: bool = False
    transport_mode: str | None = None


class PatientTrackingStatusResponse(BaseModel):
    """
    Combines "latest location" and "tracking status" into one
    response (rather than two separate endpoints) — this is the one
    query this phase needs, and splitting it in two would only add a
    second round trip and a second, redundant database read for no
    benefit. See docs/real-time-tracking.md for the full rationale,
    including why this returns 200 (not 404) when the patient has
    never reported a location: NEVER_REPORTED is a normal, expected
    tracking state for this combined response shape, not an error.
    """

    patient_id: uuid.UUID
    status: TrackingStatus
    latest_location: LatestLocationInfo | None
    last_seen_at: datetime | None
    location_age_seconds: float | None
