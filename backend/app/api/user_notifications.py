"""
Unified In-App Notifications & Preferences Router (/api/user-notifications).
Scoped strictly to the authenticated caller (both caregivers and patients).
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_any_authenticated_user
from app.db.session import get_db
from app.models.user import User
from app.schemas.user_notification import (
    MarkNotificationsReadRequest,
    MarkNotificationsReadResponse,
    UserNotificationListResponse,
    UserNotificationResponse,
    UserPreferenceResponse,
    UserPreferenceUpdate,
)
from app.services import user_notification_service

router = APIRouter(prefix="/api/user-notifications", tags=["user-notifications"])


@router.get("", response_model=UserNotificationListResponse)
async def get_my_notifications(
    limit: int = Query(default=30, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    unread_only: bool = False,
    category: str | None = None,
    current_user: User = Depends(get_any_authenticated_user),
    db: AsyncSession = Depends(get_db),
) -> UserNotificationListResponse:
    items, unread_count, has_more = await user_notification_service.list_user_notifications(
        db,
        current_user.id,
        limit=limit,
        offset=offset,
        unread_only=unread_only,
        category=category,
    )
    return UserNotificationListResponse(
        items=[UserNotificationResponse.from_orm_item(i) for i in items],
        unread_count=unread_count,
        has_more=has_more,
    )


@router.post("/read", response_model=MarkNotificationsReadResponse)
async def mark_my_notifications_read(
    payload: MarkNotificationsReadRequest,
    current_user: User = Depends(get_any_authenticated_user),
    db: AsyncSession = Depends(get_db),
) -> MarkNotificationsReadResponse:
    updated_count, unread_count = await user_notification_service.mark_notifications_read(
        db,
        current_user.id,
        notification_ids=payload.notification_ids,
        mark_all=payload.mark_all,
    )
    return MarkNotificationsReadResponse(updated_count=updated_count, unread_count=unread_count)


@router.get("/preferences", response_model=UserPreferenceResponse)
async def get_my_notification_preferences(
    current_user: User = Depends(get_any_authenticated_user),
    db: AsyncSession = Depends(get_db),
) -> UserPreferenceResponse:
    pref = await user_notification_service.get_or_create_preferences(db, current_user.id)
    return user_notification_service.preference_to_response(pref)


@router.patch("/preferences", response_model=UserPreferenceResponse)
async def update_my_notification_preferences(
    payload: UserPreferenceUpdate,
    current_user: User = Depends(get_any_authenticated_user),
    db: AsyncSession = Depends(get_db),
) -> UserPreferenceResponse:
    pref = await user_notification_service.update_preferences(db, current_user.id, payload)
    return user_notification_service.preference_to_response(pref)
