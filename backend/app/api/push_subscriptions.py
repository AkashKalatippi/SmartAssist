"""
Push subscription API.

Allows authenticated caregivers to register and unregister Web Push subscriptions
for their browser / device.
"""

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.core.config import settings
from app.db.session import get_db
from app.models.push_subscription import PushSubscription
from app.models.user import User

router = APIRouter(prefix="/api/push-subscriptions", tags=["push-subscriptions"])


class PushSubscriptionKeys(BaseModel):
    p256dh: str
    auth: str


class PushSubscriptionCreate(BaseModel):
    endpoint: str
    keys: PushSubscriptionKeys


class PushSubscriptionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    endpoint: str


class VapidKeyResponse(BaseModel):
    public_key: str


@router.get("/vapid-public-key", response_model=VapidKeyResponse)
async def get_vapid_public_key():
    """Return the configured VAPID public key, or empty string if not configured."""
    return VapidKeyResponse(public_key=settings.vapid_public_key or "")


@router.post("", response_model=PushSubscriptionResponse, status_code=status.HTTP_201_CREATED)
async def create_push_subscription(
    payload: PushSubscriptionCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Register or refresh a Web Push subscription for the authenticated user."""
    # Check if subscription endpoint already exists
    stmt = select(PushSubscription).where(PushSubscription.endpoint == payload.endpoint)
    res = await db.execute(stmt)
    existing = res.scalar_one_or_none()

    if existing:
        existing.user_id = current_user.id
        existing.p256dh = payload.keys.p256dh
        existing.auth = payload.keys.auth
        await db.commit()
        await db.refresh(existing)
        return existing

    sub = PushSubscription(
        user_id=current_user.id,
        endpoint=payload.endpoint,
        p256dh=payload.keys.p256dh,
        auth=payload.keys.auth,
    )
    db.add(sub)
    await db.commit()
    await db.refresh(sub)
    return sub


class PushUnsubscribeRequest(BaseModel):
    endpoint: str


@router.delete("", status_code=status.HTTP_204_NO_CONTENT)
async def delete_push_subscription(
    payload: PushUnsubscribeRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """Delete a Web Push subscription."""
    await db.execute(
        delete(PushSubscription).where(
            PushSubscription.endpoint == payload.endpoint,
            PushSubscription.user_id == current_user.id,
        )
    )
    await db.commit()

