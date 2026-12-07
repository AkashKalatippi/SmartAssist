"""
Notification logging: one append-only row per notification attempt
for an alert.

No external email/SMS provider is integrated by this implementation.
Every notification currently uses the DASHBOARD channel: appearing in
a caregiver's own GET /api/patients/{id}/notifications response *is*
the delivery for that channel, so marking it DELIVERED is honest, not
fabricated. EMAIL_PROVIDER_API_KEY/SMS_PROVIDER_API_KEY remain
documented placeholders in backend/.env.example for a future real
provider integration — this system never claims to have sent an email
or SMS it did not actually send (see docs/notifications.md).
"""

import uuid
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.alert import Alert
from app.models.device_token import DeviceToken
from app.models.notification_log import NotificationChannel, NotificationLog, NotificationStatus
from app.models.patient_caregiver import PatientCaregiver
from app.models.user import User
from app.core.alert_registry import get_alert_metadata


def _alert_category(alert_type: str) -> str:
    upper = str(alert_type or "").upper()
    if "SOS" in upper:
        return "sos"
    if "GEOFENCE" in upper or "SAFE_ZONE" in upper:
        return "geofence"
    if "VOICE" in upper:
        return "voice_message"
    if "MEDICATION" in upper:
        return "medication"
    if "BATTERY" in upper:
        return "battery"
    if "SHARING" in upper or "UPDATES" in upper:
        return "location"
    return "alert"


async def _get_assigned_caregiver_info(db: AsyncSession, patient_id: uuid.UUID) -> list[tuple[uuid.UUID, str]]:
    result = await db.execute(
        select(User.id, User.email)
        .join(PatientCaregiver, PatientCaregiver.user_id == User.id)
        .where(PatientCaregiver.patient_id == patient_id, PatientCaregiver.is_active.is_(True))
    )
    return [(row[0], row[1]) for row in result.all()]


async def notify_caregivers_of_alert(
    db: AsyncSession, alert: Alert, message: str
) -> list[NotificationLog]:
    """
    Fan-out: One NotificationLog per caregiver currently assigned to the
    alert's patient for DASHBOARD, plus mobile push (FCM) if configured.
    Adds and flushes (not commits) — the caller commits once, together with the alert itself.
    """
    caregivers = await _get_assigned_caregiver_info(db, alert.patient_id)
    now = datetime.now(timezone.utc)
    logs: list[NotificationLog] = []
    caregiver_ids: list[uuid.UUID] = []

    for user_id, email in caregivers:
        caregiver_ids.append(user_id)
        # DASHBOARD notification: immediately delivered to in-app dashboard
        log = NotificationLog(
            alert_id=alert.id,
            patient_id=alert.patient_id,
            recipient=email,
            channel=NotificationChannel.DASHBOARD,
            message=message,
            status=NotificationStatus.DELIVERED,
            sent_at=now,
            delivered_at=now,
        )
        db.add(log)
        logs.append(log)

    # Fan out to unified user_notifications inbox (for real AsyncSession)
    if isinstance(db, AsyncSession) and caregiver_ids:
        from app.services import user_notification_service
        from app.models.user_notification import UserPreference

        cat = _alert_category(alert.alert_type)
        meta_info = get_alert_metadata(str(alert.alert_type))
        severity_str = str(getattr(alert.severity, "value", alert.severity)).upper()
        tab = "sos" if cat == "sos" else "messages" if cat == "voice_message" else "alerts"
        await user_notification_service.create_user_notifications_for_patient(
            db,
            alert.patient_id,
            category=cat,
            event_type=str(alert.alert_type),
            severity=severity_str,
            title=meta_info.title,
            body=message,
            action_url=f"/dashboard?patient_id={alert.patient_id}&tab={tab}&alert_id={alert.id}",
            metadata={"alert_id": str(alert.id)},
            include_caregivers=True,
            include_patient=False,
        )

        # Filter FCM device tokens by user preferences (push_enabled & quiet hours unless CRITICAL)
        pref_res = await db.execute(
            select(UserPreference).where(UserPreference.user_id.in_(caregiver_ids))
        )
        prefs_by_uid = {p.user_id: p for p in pref_res.scalars().all()}
        allowed_fcm_uids = [
            uid
            for uid in caregiver_ids
            if (prefs_by_uid.get(uid) is None or prefs_by_uid[uid].push_enabled)
            and not user_notification_service.is_in_quiet_hours(prefs_by_uid.get(uid), severity_str)
        ]
    else:
        allowed_fcm_uids = caregiver_ids

    # Fan out to mobile device tokens if registered & allowed
    if allowed_fcm_uids:
        token_rows = await db.execute(
            select(DeviceToken.token).where(
                DeviceToken.user_id.in_(allowed_fcm_uids),
                DeviceToken.is_active.is_(True),
            )
        )
        tokens = [r[0] for r in token_rows.all()]
        if tokens:
            from app.services.fcm_service import send_fcm_notification

            severity_str = str(getattr(alert.severity, "value", alert.severity)).upper()
            fcm_result = await send_fcm_notification(
                db=db,
                tokens=tokens,
                title="SmartAssist Alert",
                body=message,
                data={
                    "alert_id": str(alert.id),
                    "patient_id": str(alert.patient_id),
                    "type": str(getattr(alert.alert_type, "value", alert.alert_type)),
                    "severity": severity_str,
                },
                channel_id="smartassist_critical" if severity_str == "CRITICAL" else "smartassist_alerts",
            )
            if fcm_result.get("sent", 0) > 0:
                for token in tokens[: fcm_result["sent"]]:
                    push_log = NotificationLog(
                        alert_id=alert.id,
                        patient_id=alert.patient_id,
                        recipient=f"device:{token[:12]}...",
                        channel=NotificationChannel.WEB_PUSH,
                        message=message,
                        status=NotificationStatus.DELIVERED,
                        sent_at=now,
                        delivered_at=now,
                    )
                    db.add(push_log)
                    logs.append(push_log)

    await db.flush()
    return logs


async def list_notifications(
    db: AsyncSession, patient_id: uuid.UUID, limit: int, offset: int
) -> tuple[list[NotificationLog], bool]:
    """Newest-first by created_at; same limit+1/has_more pagination
    pattern as location history and alerts."""
    stmt = (
        select(NotificationLog)
        .where(NotificationLog.patient_id == patient_id)
        .order_by(NotificationLog.created_at.desc())
        .limit(limit + 1)
        .offset(offset)
    )
    result = await db.execute(stmt)
    rows = list(result.scalars().all())
    has_more = len(rows) > limit
    return rows[:limit], has_more
