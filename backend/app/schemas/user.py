import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.models.user import UserRole


class UserResponse(BaseModel):
    """
    Safe, explicit user representation. Fields are listed by hand
    (never `from the ORM object as-is`) so a new column added to the
    User model — password_hash included — never leaks into an API
    response just because it exists on the model.
    """

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    email: str
    phone: str | None
    role: UserRole
    is_active: bool
    created_at: datetime
    updated_at: datetime
