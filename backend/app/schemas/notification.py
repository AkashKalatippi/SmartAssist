import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.models.notification_log import NotificationChannel, NotificationStatus


class NotificationLogResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    alert_id: uuid.UUID
    patient_id: uuid.UUID
    recipient: str
    channel: NotificationChannel
    message: str
    status: NotificationStatus
    sent_at: datetime | None
    delivered_at: datetime | None
    failure_reason: str | None
    created_at: datetime


class NotificationLogListResponse(BaseModel):
    items: list[NotificationLogResponse]
    limit: int
    offset: int
    returned_count: int
    has_more: bool
