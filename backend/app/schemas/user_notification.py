import json
import re
import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field, field_validator


class UserNotificationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    user_id: uuid.UUID
    patient_id: uuid.UUID | None = None
    category: str
    event_type: str
    severity: str
    title: str
    body: str
    action_url: str | None = None
    metadata: dict | None = None
    read_at: datetime | None = None
    created_at: datetime

    @classmethod
    def from_orm_item(cls, obj) -> "UserNotificationResponse":
        meta = None
        if obj.metadata_json:
            try:
                meta = json.loads(obj.metadata_json)
            except ValueError:
                meta = None
        return cls(
            id=obj.id,
            user_id=obj.user_id,
            patient_id=obj.patient_id,
            category=obj.category,
            event_type=obj.event_type,
            severity=obj.severity,
            title=obj.title,
            body=obj.body,
            action_url=obj.action_url,
            metadata=meta,
            read_at=obj.read_at,
            created_at=obj.created_at,
        )


class UserNotificationListResponse(BaseModel):
    items: list[UserNotificationResponse]
    unread_count: int
    has_more: bool


class MarkNotificationsReadRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    notification_ids: list[uuid.UUID] | None = None
    mark_all: bool = False


class MarkNotificationsReadResponse(BaseModel):
    updated_count: int
    unread_count: int


_HHMM_RE = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")


class UserPreferenceResponse(BaseModel):
    push_enabled: bool = True
    sound_enabled: bool = True
    quiet_hours_enabled: bool = False
    quiet_hours_start: str = "22:00"
    quiet_hours_end: str = "07:00"
    muted_categories: list[str] = []
    locale: str = "en"
    theme: str = "light"


class UserPreferenceUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    push_enabled: bool | None = None
    sound_enabled: bool | None = None
    quiet_hours_enabled: bool | None = None
    quiet_hours_start: str | None = None
    quiet_hours_end: str | None = None
    muted_categories: list[str] | None = None
    locale: str | None = Field(default=None, pattern="^(en|hi|kn)$")
    theme: str | None = Field(default=None, pattern="^(light|dark)$")

    @field_validator("quiet_hours_start", "quiet_hours_end")
    @classmethod
    def _validate_hhmm(cls, val: str | None) -> str | None:
        if val is not None and not _HHMM_RE.match(val):
            raise ValueError("Time must be HH:MM (00:00–23:59).")
        return val
