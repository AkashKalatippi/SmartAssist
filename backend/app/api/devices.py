"""
Device registration endpoints for mobile push notifications (FCM / Capacitor).
Permits caregivers and patients to register and unregister device push tokens.
"""

from datetime import datetime, timezone
import re
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_any_authenticated_user
from app.db.session import get_db
from app.models.device_token import DeviceToken
from app.models.user import User

router = APIRouter(prefix="/api/devices", tags=["devices"])


class DeviceRegistrationRequest(BaseModel):
    token: str = Field(..., min_length=10, max_length=4096)
    platform: str = Field(default="android", min_length=2, max_length=32)


class DeviceRegistrationResponse(BaseModel):
    status: str
    token: str
    platform: str


@router.post("/register", response_model=DeviceRegistrationResponse)
async def register_device(
    payload: DeviceRegistrationRequest,
    current_user: User = Depends(get_any_authenticated_user),
    db: AsyncSession = Depends(get_db),
) -> DeviceRegistrationResponse:
    """
    Registers or updates a mobile device push token for the authenticated user.
    """
    token_str = payload.token.strip()
    platform_str = payload.platform.strip().lower()

    # Query if token already exists
    stmt = select(DeviceToken).where(DeviceToken.token == token_str)
    result = await db.execute(stmt)
    existing = result.scalar_one_or_none()

    now = datetime.now(timezone.utc)
    if existing:
        existing.user_id = current_user.id
        existing.platform = platform_str
        existing.is_active = True
        existing.updated_at = now
    else:
        new_token = DeviceToken(
            user_id=current_user.id,
            token=token_str,
            platform=platform_str,
            is_active=True,
            created_at=now,
            updated_at=now,
        )
        db.add(new_token)

    await db.commit()
    return DeviceRegistrationResponse(
        status="registered",
        token=token_str,
        platform=platform_str,
    )


@router.delete("/{token}")
async def unregister_device(
    token: str,
    current_user: User = Depends(get_any_authenticated_user),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    """
    Unregisters a mobile device push token for the authenticated user.
    """
    token_str = token.strip()
    stmt = select(DeviceToken).where(
        DeviceToken.token == token_str,
        DeviceToken.user_id == current_user.id,
    )
    result = await db.execute(stmt)
    existing = result.scalar_one_or_none()

    if existing:
        existing.is_active = False
        await db.commit()

    return {"status": "unregistered"}
