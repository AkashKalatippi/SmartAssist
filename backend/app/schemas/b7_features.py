"""Pydantic schemas for B7 product features (with strict validation)."""

from __future__ import annotations

import re
import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

_HHMM_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


def validate_hhmm(val: str | None) -> str | None:
    if val is None:
        return None
    v = val.strip()
    if not _HHMM_RE.match(v):
        raise ValueError("Time must be HH:MM (24-hour)")
    return v


# --- Live Share Links ---


class ShareLinkCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    label: str | None = Field(default=None, max_length=120)
    expires_in_minutes: int = Field(default=60, ge=5, le=10080)  # up to 7 days


class ShareLinkResponse(BaseModel):
    id: uuid.UUID
    patient_id: uuid.UUID
    label: str | None
    expires_at: datetime
    revoked_at: datetime | None
    created_at: datetime
    is_active: bool
    share_url: str | None = None
    raw_token: str | None = None


class PublicShareViewResponse(BaseModel):
    patient_first_name: str
    geofence_status: str
    primary_zone_name: str | None = None
    primary_zone_latitude: float | None = None
    primary_zone_longitude: float | None = None
    primary_zone_radius_meters: float | None = None
    latitude: float | None = None
    longitude: float | None = None
    accuracy: float | None = None
    last_seen_at: datetime | None = None
    expires_at: datetime


# --- Location Ping ---


class LocationPingResponse(BaseModel):
    id: uuid.UUID
    patient_id: uuid.UUID
    status: str
    created_at: datetime
    fulfilled_at: datetime | None = None


# --- Are You OK Check-Ins ---


class CheckInCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    prompt_message: str = Field(default="Are you OK? Please tap below to let your caretaker know.", min_length=2, max_length=255)
    expires_in_minutes: int = Field(default=30, ge=5, le=240)


class CheckInRespond(BaseModel):
    model_config = ConfigDict(extra="forbid")
    status: Literal["CONFIRMED", "NEED_HELP"]
    note: str | None = Field(default=None, max_length=500)


class CheckInResponse(BaseModel):
    id: uuid.UUID
    patient_id: uuid.UUID
    prompt_message: str
    status: str
    response_note: str | None = None
    expires_at: datetime
    created_at: datetime
    responded_at: datetime | None = None


# --- Lost ID QR Card & Public Found Page ---


class IdCardUpsert(BaseModel):
    model_config = ConfigDict(extra="forbid")
    public_display_name: str = Field(min_length=1, max_length=120)
    ice_contact_name: str | None = Field(default=None, max_length=150)
    ice_contact_phone: str | None = Field(default=None, max_length=30)
    helpful_notes: str | None = Field(default=None, max_length=600)


class IdCardResponse(BaseModel):
    id: uuid.UUID
    patient_id: uuid.UUID
    public_display_name: str
    ice_contact_name: str | None = None
    ice_contact_phone: str | None = None
    helpful_notes: str | None = None
    is_active: bool
    created_at: datetime
    card_url: str | None = None
    raw_token: str | None = None


class PublicFoundCardResponse(BaseModel):
    public_display_name: str
    ice_contact_name: str | None = None
    ice_contact_phone: str | None = None
    helpful_notes: str | None = None
    notice: str = "Supportive assistance card only. Please contact the listed emergency family contact or local emergency services if the person needs urgent medical help."


class FoundPersonReportCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    finder_name: str | None = Field(default=None, max_length=120)
    finder_phone: str | None = Field(default=None, max_length=30)
    message: str = Field(min_length=3, max_length=500)
    latitude: float | None = Field(default=None, ge=-90.0, le=90.0)
    longitude: float | None = Field(default=None, ge=-180.0, le=180.0)


# --- Appointments ---


class AppointmentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(min_length=1, max_length=200)
    location_name: str | None = Field(default=None, max_length=255)
    scheduled_at: datetime
    remind_minutes_before: int = Field(default=60, ge=5, le=1440)
    notes: str | None = Field(default=None, max_length=1000)


class AppointmentUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str | None = Field(default=None, min_length=1, max_length=200)
    location_name: str | None = Field(default=None, max_length=255)
    scheduled_at: datetime | None = None
    remind_minutes_before: int | None = Field(default=None, ge=5, le=1440)
    notes: str | None = Field(default=None, max_length=1000)
    status: Literal["SCHEDULED", "COMPLETED", "CANCELLED"] | None = None


class AppointmentResponse(BaseModel):
    id: uuid.UUID
    patient_id: uuid.UUID
    title: str
    location_name: str | None = None
    scheduled_at: datetime
    remind_minutes_before: int
    notes: str | None = None
    status: str
    reminder_sent_at: datetime | None = None
    created_at: datetime


# --- Emergency Contacts CRUD ---


class EmergencyContactCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    contact_name: str = Field(min_length=1, max_length=150)
    relationship_to_patient: str | None = Field(default=None, max_length=50)
    phone: str = Field(min_length=3, max_length=30)
    email: str | None = Field(default=None, max_length=255)
    priority: int | None = Field(default=1, ge=1, le=20)


class EmergencyContactUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    contact_name: str | None = Field(default=None, min_length=1, max_length=150)
    relationship_to_patient: str | None = Field(default=None, max_length=50)
    phone: str | None = Field(default=None, min_length=3, max_length=30)
    email: str | None = Field(default=None, max_length=255)
    priority: int | None = Field(default=None, ge=1, le=20)


class EmergencyContactResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    patient_id: uuid.UUID
    contact_name: str
    relationship_to_patient: str | None = None
    phone: str
    email: str | None = None
    priority: int | None = None
    is_active: bool


# --- Caregiver Collaboration / Invites ---


class CaregiverInviteCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    invitee_email: str = Field(min_length=3, max_length=255)
    role: Literal["OWNER", "VIEWER"] = "VIEWER"


class CaregiverMemberResponse(BaseModel):
    user_id: uuid.UUID
    name: str
    email: str
    role: str
    assigned_at: datetime


class CaregiverInvitationResponse(BaseModel):
    id: uuid.UUID
    patient_id: uuid.UUID
    invitee_email: str
    role: str
    status: str
    expires_at: datetime
    created_at: datetime
    invite_token: str | None = None
    invite_url: str | None = None


class AcceptInvitationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    token: str = Field(min_length=10, max_length=256)
