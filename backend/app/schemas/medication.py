"""
Pydantic schemas for medication reminders, schedules, and adherence.

DISCLAIMER: This system is a TECHNICAL REMINDER TOOL ONLY. It does not provide
medical advice, diagnostic evaluations, or dosing guidance. All dosage notes
are stored verbatim as typed by the caregiver and are never interpreted by the system.
"""

from datetime import date, datetime
import uuid
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

MedicationForm = Literal["tablet", "capsule", "syrup", "injection", "other"]
MedicationStatus = Literal["active", "paused", "completed"]


class ScheduleCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    time_of_day: str  # HH:MM
    days_of_week: str = "ALL"
    start_date: date | None = None
    end_date: date | None = None
    duration_days: int | None = None
    timezone: str = "UTC"


class ScheduleResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    medication_id: uuid.UUID
    patient_id: uuid.UUID
    time_of_day: str
    days_of_week: str
    start_date: date
    end_date: date | None = None
    duration_days: int | None = None
    timezone: str
    status: str
    is_active: bool
    created_at: datetime
    updated_at: datetime


class MedicationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1, max_length=200)
    form: str = "tablet"
    dosage_notes: str | None = None
    instructions: str | None = None
    reminder_times: list[str] = Field(default_factory=lambda: ["08:00"])
    days_of_week: str = "ALL"
    start_date: date | None = None
    end_date: date | None = None
    duration_days: int | None = None
    timezone: str = "UTC"
    reminder_window_minutes: int = Field(default=30, ge=5, le=240)
    max_snoozes: int = Field(default=3, ge=0, le=10)
    snooze_duration_minutes: int = Field(default=10, ge=1, le=60)

    @field_validator("reminder_times")
    @classmethod
    def validate_times(cls, times: list[str]) -> list[str]:
        import re
        if not times:
            raise ValueError("At least one reminder time is required.")
        for t in times:
            if not re.match(r"^([01]\d|2[0-3]):[0-5]\d$", t):
                raise ValueError(f"Invalid time format '{t}'. Must be HH:MM in 24-hour format.")
        return sorted(list(set(times)))


class MedicationUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str | None = None
    form: str | None = None
    dosage_notes: str | None = None
    instructions: str | None = None
    reminder_times: list[str] | None = None
    days_of_week: str | None = None
    start_date: date | None = None
    end_date: date | None = None
    duration_days: int | None = None
    timezone: str | None = None
    reminder_window_minutes: int | None = None
    max_snoozes: int | None = None
    snooze_duration_minutes: int | None = None
    status: str | None = None
    is_active: bool | None = None


class MedicationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    patient_id: uuid.UUID
    name: str
    form: str
    dosage_notes: str | None
    instructions: str | None
    reminder_window_minutes: int
    max_snoozes: int
    snooze_duration_minutes: int
    status: str
    is_active: bool
    schedules: list[ScheduleResponse] = []
    created_at: datetime
    updated_at: datetime


class DoseResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    schedule_id: uuid.UUID
    patient_id: uuid.UUID
    medication_name: str
    form: str = "tablet"
    dosage_notes: str | None = None
    instructions: str | None = None
    time_of_day: str
    due_at: datetime
    status: str
    taken_at: datetime | None = None
    snooze_count: int = 0
    snoozed_until: datetime | None = None


class AdherenceSummaryResponse(BaseModel):
    taken: int
    missed: int
    pending: int
    snoozed: int
    skipped: int = 0
    total: int
    adherence_percentage: float = 0.0
    since: datetime


class TimelineDoseItem(BaseModel):
    id: uuid.UUID
    medication_id: uuid.UUID
    medication_name: str
    form: str
    dosage_notes: str | None
    instructions: str | None
    due_at: datetime
    time_of_day: str
    status: str  # pending, due, taken, missed, snoozed, skipped
    taken_at: datetime | None
    snooze_count: int

