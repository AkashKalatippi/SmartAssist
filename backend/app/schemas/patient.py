import uuid
from datetime import date, datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.patient import PatientStatus
from app.schemas.tracking import LatestLocationInfo, TrackingStatus


class PatientCreate(BaseModel):
    """
    Fields a caregiver may set when creating a patient. No id, status,
    or timestamp fields exist here — those are controlled by the
    backend. extra="forbid" so an attempt to slip in e.g. "status" or
    "id" is rejected with a clear validation error rather than
    silently ignored.
    """

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=150)
    date_of_birth: date | None = None
    gender: str | None = Field(default=None, max_length=20)
    phone: str | None = Field(default=None, max_length=30)
    address: str | None = None
    medical_notes: str | None = None
    photo_url: str | None = Field(default=None, max_length=500)
    can_patient_pause_sharing: bool = True
    approaching_boundary_ratio: float = Field(default=0.85, ge=0.5, le=0.99)

    @field_validator("name")
    @classmethod
    def _strip_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("name cannot be empty")
        return cleaned

    @field_validator("date_of_birth")
    @classmethod
    def _dob_not_in_future(cls, value: date | None) -> date | None:
        """Basic sanity check only — not medical validation."""
        if value is not None and value > date.today():
            raise ValueError("date_of_birth cannot be in the future")
        return value


class PatientUpdate(BaseModel):
    """
    Partial update (PATCH semantics): every field is optional, and
    only fields actually present in the request are applied (see
    patient_service.update_patient's use of exclude_unset). No id,
    status, or timestamp fields exist here — status changes go
    through the separate PatientStatusUpdate/status endpoint instead.
    """

    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=150)
    date_of_birth: date | None = None
    gender: str | None = Field(default=None, max_length=20)
    phone: str | None = Field(default=None, max_length=30)
    address: str | None = None
    medical_notes: str | None = None
    photo_url: str | None = Field(default=None, max_length=500)
    can_patient_pause_sharing: bool | None = None
    approaching_boundary_ratio: float | None = Field(default=None, ge=0.5, le=0.99)
    # B7 curfew
    curfew_enabled: bool | None = None
    curfew_start_time: str | None = None
    curfew_end_time: str | None = None
    curfew_timezone: str | None = None

    @field_validator("name")
    @classmethod
    def _strip_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("name cannot be empty")
        return cleaned

    @field_validator("date_of_birth")
    @classmethod
    def _dob_not_in_future(cls, value: date | None) -> date | None:
        """Basic sanity check only — not medical validation."""
        if value is not None and value > date.today():
            raise ValueError("date_of_birth cannot be in the future")
        return value


class PatientStatusUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: PatientStatus


class PatientResponse(BaseModel):
    """
    Safe, explicit patient representation. Fields are listed by hand
    so relationship collections on the ORM model (locations, alerts,
    ml_results, caregiver_links, ...) never leak into this response
    just because they exist on the model — dedicated endpoints for
    those resources come in later phases.
    """

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    date_of_birth: date | None
    gender: str | None
    phone: str | None
    address: str | None
    medical_notes: str | None
    photo_url: str | None
    status: PatientStatus
    is_demo: bool = False
    user_id: uuid.UUID | None = None
    can_patient_pause_sharing: bool = True
    approaching_boundary_ratio: float = 0.85
    created_at: datetime
    updated_at: datetime

    # Live telemetry & geofence (enriched for map & roster)
    latest_location: LatestLocationInfo | None = None
    tracking_status: TrackingStatus | None = None
    geofence_status: str | None = None
    last_seen_at: datetime | None = None
    battery_level: float | None = None
    is_charging: bool | None = None

    # B7 curfew settings
    curfew_enabled: bool = False
    curfew_start_time: str = "22:00"
    curfew_end_time: str = "06:00"
    curfew_timezone: str = "UTC"


class PatientWithAccountCreate(BaseModel):
    """
    Caregiver form fields for creating a patient with account + primary stay area.
    """
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=150)
    date_of_birth: date | None = None
    gender: str | None = Field(default=None, max_length=20)
    phone: str | None = Field(default=None, max_length=30)
    address: str | None = None
    medical_notes: str | None = None

    # Patient account credentials
    patient_email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=8, max_length=128)

    # Primary safe area
    stay_area_name: str = Field(default="Home", min_length=1, max_length=150)
    latitude: float = Field(ge=-90.0, le=90.0)
    longitude: float = Field(ge=-180.0, le=180.0)
    radius_meters: float = Field(ge=10.0, le=50000.0)

    # Optional emergency contact
    emergency_contact_name: str | None = Field(default=None, max_length=150)
    emergency_contact_phone: str | None = Field(default=None, max_length=30)

    @field_validator("name")
    @classmethod
    def _strip_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("name cannot be empty")
        return cleaned

    @field_validator("name", "patient_email", "stay_area_name")
    @classmethod
    def _strip_required_strings(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("field cannot be empty")
        return cleaned

    @field_validator("date_of_birth")
    @classmethod
    def _dob_not_in_future(cls, value: date | None) -> date | None:
        if value is not None and value > date.today():
            raise ValueError("date_of_birth cannot be in the future")
        return value

    @field_validator("password")
    @classmethod
    def _password_policy(cls, value: str, info) -> str:
        if len(value) < 8:
            raise ValueError("Password must be at least 8 characters long")
        email = info.data.get("patient_email")
        if email and value.lower() == email.lower():
            raise ValueError("Password cannot be identical to email")
        return value


class PatientCredentialsResponse(BaseModel):
    """
    One-time credential display response returned to caregiver after creation or password reset.
    Plaintext password is NEVER stored or returned again.
    """
    patient: PatientResponse
    portal_url: str
    email: str
    password: str
    message: str = "This password is shown only once. Please securely provide it to the patient."


class PatientDeleteResponse(BaseModel):
    """
    Response returned when a caregiver removes or deletes a patient.
    action is 'unlinked' if other caregivers remain, or 'deleted' if permanently removed.
    """
    action: str
    message: str
    patient_id: uuid.UUID


class ResetPatientPasswordRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    new_password: str | None = Field(default=None, min_length=8, max_length=128)
