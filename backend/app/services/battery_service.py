"""
Battery and device-status alert service.

Evaluates battery level and charging state from ingest and emits
LOW_BATTERY / CRITICAL_BATTERY alerts. Alerts are de-duplicated per episode:
one alert is created when the threshold is first crossed; it auto-resolves when
the battery rises above the clear threshold or the device is charging.

HARD RULE: We only report what the Battery Status API actually sends.
If battery_level is None the API was unavailable on this device; we emit no
alert in that case and never guess.
"""

import logging
import uuid
from datetime import datetime, timezone
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.alert import Alert, AlertSeverity, AlertStatus
from app.models.location import Location
from app.services import alert_service, notification_service

logger = logging.getLogger("smartassist.battery")

# Alert type constants
ALERT_LOW_BATTERY = "LOW_BATTERY"
ALERT_CRITICAL_BATTERY = "CRITICAL_BATTERY"

# Clear threshold: resolve battery alerts when level recovers above this
# (25 % — slightly above the low threshold to implement hysteresis and
# prevent flapping if the battery hovers at exactly the threshold)
_BATTERY_CLEAR_PERCENT = 25.0


def _battery_percent(level: Decimal | float | None) -> float | None:
    """Convert 0-1 fraction to 0-100 percent; return None if unavailable."""
    if level is None:
        return None
    return float(level) * 100.0


async def _resolve_battery_alert(db: AsyncSession, patient_id: uuid.UUID, alert_type: str) -> None:
    """Auto-resolve an active/acknowledged battery alert of the given type."""
    result = await db.execute(
        select(Alert).where(
            Alert.patient_id == patient_id,
            Alert.alert_type == alert_type,
            Alert.status.in_([AlertStatus.ACTIVE, AlertStatus.ACKNOWLEDGED]),
        )
    )
    alert = result.scalars().first()
    if alert:
        alert.status = AlertStatus.RESOLVED
        alert.resolved_at = datetime.now(timezone.utc)
        await db.commit()
        logger.info("Auto-resolved %s alert for patient %s (battery recovered)", alert_type, patient_id)


async def evaluate_battery_alerts(
    db: AsyncSession, patient_id: uuid.UUID, location: Location
) -> None:
    """
    Called on every location ingest. Emits or resolves battery alerts based on
    the battery_level and is_charging fields in the location row.

    Does nothing when battery_level is None (Battery Status API unavailable).
    """
    pct = _battery_percent(location.battery_level)
    if pct is None:
        # Battery Status API unavailable — honest silence
        return

    is_charging = location.is_charging is True
    now = datetime.now(timezone.utc)
    lat = float(location.latitude)
    lon = float(location.longitude)

    if is_charging or pct >= _BATTERY_CLEAR_PERCENT:
        # Recover: resolve any existing battery alerts
        await _resolve_battery_alert(db, patient_id, ALERT_CRITICAL_BATTERY)
        await _resolve_battery_alert(db, patient_id, ALERT_LOW_BATTERY)
        return

    if pct <= settings.battery_critical_percent:
        # Suppress LOW_BATTERY if CRITICAL already exists (escalation)
        existing_critical = await alert_service.get_active_alert(db, patient_id, ALERT_CRITICAL_BATTERY)
        # Resolve any stale LOW_BATTERY first (critical supersedes it)
        await _resolve_battery_alert(db, patient_id, ALERT_LOW_BATTERY)
        if existing_critical is None:
            alert = await alert_service.create_alert(
                db,
                patient_id=patient_id,
                alert_type=ALERT_CRITICAL_BATTERY,
                severity=AlertSeverity.CRITICAL,
                reason=f"Device battery critically low: {pct:.0f}%{' (charging)' if is_charging else ''}.",
                latitude=lat,
                longitude=lon,
                occurred_at=now,
                related_risk_event=None,
            )
            await db.commit()
            await notification_service.notify_caregivers_of_alert(
                db, alert, message=f"⚠️ Critical battery: {pct:.0f}%"
            )

    elif pct <= settings.battery_low_percent:
        existing_low = await alert_service.get_active_alert(db, patient_id, ALERT_LOW_BATTERY)
        existing_critical = await alert_service.get_active_alert(db, patient_id, ALERT_CRITICAL_BATTERY)
        # Only emit LOW if no CRITICAL or LOW alert already active
        if existing_low is None and existing_critical is None:
            alert = await alert_service.create_alert(
                db,
                patient_id=patient_id,
                alert_type=ALERT_LOW_BATTERY,
                severity=AlertSeverity.MEDIUM,
                reason=f"Device battery low: {pct:.0f}%.",
                latitude=lat,
                longitude=lon,
                occurred_at=now,
                related_risk_event=None,
            )
            await db.commit()
            await notification_service.notify_caregivers_of_alert(
                db, alert, message=f"🔋 Low battery: {pct:.0f}%"
            )

