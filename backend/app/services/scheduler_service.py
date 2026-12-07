"""
Background Scheduler Service for SmartAssist.

Handles periodic maintenance tasks:
1. Medication dose generation and missed dose detection (emits MEDICATION_MISSED alerts).
2. Location staleness detection (emits LOCATION_UPDATES_STOPPED / auto-resolves on resume).
3. Battery alert evaluation for stale-but-uncharged devices (via battery_service).

DISCLAIMER: Medication features are REMINDER TOOLS ONLY, never medical advice.
"""

import logging
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import and_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.alert import Alert, AlertSeverity, AlertStatus
from app.models.location import Location
from app.models.medication import DoseStatus, Medication, MedicationDose, MedicationSchedule
from app.models.patient import Patient, PatientStatus
from app.services import alert_service, notification_service, medication_service

logger = logging.getLogger("smartassist.scheduler")

# Alert type constants
ALERT_UPDATES_STOPPED = "LOCATION_UPDATES_STOPPED"
ALERT_UPDATES_RESUMED = "LOCATION_UPDATES_RESUMED"


async def generate_today_doses_for_patient(
    db: AsyncSession, patient_id: uuid.UUID, now: datetime | None = None
) -> int:
    """
    Generates pending doses for today based on active medication schedules.
    Delegates to medication_service.materialize_doses_for_date for timezone and validity handling.
    """
    now = now or datetime.now(timezone.utc)
    return await medication_service.materialize_doses_for_date(
        db, patient_id, now.date(), now_utc=now
    )


async def check_missed_doses(
    db: AsyncSession,
    now: datetime | None = None,
    patient_id: uuid.UUID | None = None,
) -> int:
    """
    Marks pending/snoozed doses as MISSED if past the response window,
    and emits a MEDICATION_MISSED alert.
    """
    now = now or datetime.now(timezone.utc)

    conditions = [MedicationDose.status.in_([DoseStatus.PENDING, DoseStatus.SNOOZED])]
    if patient_id is not None:
        conditions.append(MedicationDose.patient_id == patient_id)

    stmt = (
        select(MedicationDose, Medication)
        .join(MedicationSchedule, MedicationSchedule.id == MedicationDose.schedule_id)
        .join(Medication, Medication.id == MedicationSchedule.medication_id)
        .where(*conditions)
    )
    result = await db.execute(stmt)
    rows = result.all()
    missed_count = 0

    for dose, med in rows:
        window_minutes = med.reminder_window_minutes or settings.medication_response_window_minutes
        effective_deadline = (
            dose.snoozed_until if dose.status == DoseStatus.SNOOZED and dose.snoozed_until
            else dose.due_at
        ) + timedelta(minutes=window_minutes)

        if now > effective_deadline:
            dose.status = DoseStatus.MISSED
            missed_count += 1

            # Check for existing active alert to avoid duplicate flood
            existing_alert = await alert_service.get_active_alert(
                db, dose.patient_id, "MEDICATION_MISSED"
            )
            if existing_alert is None:
                alert = await alert_service.create_alert(
                    db,
                    patient_id=dose.patient_id,
                    alert_type="MEDICATION_MISSED",
                    severity=AlertSeverity.MEDIUM,
                    reason=f"Scheduled dose of {med.name} was missed (past {window_minutes}m window).",
                    latitude=None,
                    longitude=None,
                    occurred_at=now,
                    related_risk_event=f"dose_id={dose.id}",
                )
                await notification_service.notify_caregivers_of_alert(
                    db, alert, message=f"Medication Missed: {med.name}"
                )

    if missed_count > 0:
        await db.commit()
    return missed_count


async def check_location_updates_stopped(
    db: AsyncSession, patient_ids: list[uuid.UUID]
) -> int:
    """
    For each active patient, check if no location has been received for
    LOCATION_UPDATES_STOPPED_AFTER_MINUTES. If so, emit a LOCATION_UPDATES_STOPPED
    alert (once per episode). Auto-resolve the alert when updates resume.

    Honest wording: we report "No location updates since HH:MM (N min ago)",
    never "phone is off" or any invented state.
    """
    now = datetime.now(timezone.utc)
    cutoff_minutes = settings.location_updates_stopped_after_minutes
    cutoff = now - timedelta(minutes=cutoff_minutes)
    flagged_count = 0

    for patient_id in patient_ids:
        try:
            # Get latest location for this patient
            loc_result = await db.execute(
                select(Location)
                .where(Location.patient_id == patient_id)
                .order_by(Location.timestamp.desc())
                .limit(1)
            )
            latest_loc = loc_result.scalar_one_or_none()

            existing_alert = await alert_service.get_active_alert(
                db, patient_id, ALERT_UPDATES_STOPPED
            )

            if latest_loc is None:
                # Never reported — no alert needed (NEVER_REPORTED is a known state)
                continue

            if latest_loc.timestamp < cutoff:
                # Updates have stopped
                if existing_alert is None:
                    since_minutes = int((now - latest_loc.timestamp).total_seconds() / 60)
                    since_time = latest_loc.timestamp.strftime("%H:%M")

                    battery_clause = ""
                    if latest_loc.battery_level is not None:
                        bat_pct = round(float(latest_loc.battery_level) * 100)
                        battery_clause = f" Last battery was {bat_pct}%."
                        notification_msg = f"Location updates stopped, last battery was {bat_pct}%"
                    else:
                        notification_msg = f"No location updates since {since_time} ({since_minutes} min ago)"

                    alert = await alert_service.create_alert(
                        db,
                        patient_id=patient_id,
                        alert_type=ALERT_UPDATES_STOPPED,
                        severity=AlertSeverity.MEDIUM,
                        reason=(
                            f"No location updates since {since_time} UTC "
                            f"({since_minutes} min ago).{battery_clause} "
                            f"The app may be closed or the device out of reach."
                        ),
                        latitude=float(latest_loc.latitude),
                        longitude=float(latest_loc.longitude),
                        occurred_at=now,
                        related_risk_event=None,
                    )
                    await db.commit()
                    await notification_service.notify_caregivers_of_alert(
                        db,
                        alert,
                        message=notification_msg,
                    )
                    flagged_count += 1
            else:
                # Updates resumed — auto-resolve any existing alert
                if existing_alert is not None:
                    existing_alert.status = AlertStatus.RESOLVED
                    existing_alert.resolved_at = now
                    await db.commit()
                    logger.info(
                        "Auto-resolved LOCATION_UPDATES_STOPPED for patient %s (updates resumed)",
                        patient_id,
                    )
        except Exception as exc:
            logger.warning("Error checking updates-stopped for patient %s: %s", patient_id, exc)

    return flagged_count


async def run_scheduler_tick(db: AsyncSession, now: datetime | None = None) -> dict:
    """
    Single tick execution:
    1. Generates today's doses for all active patients.
    2. Identifies and marks missed doses.
    """
    now = now or datetime.now(timezone.utc)
    patients_res = await db.execute(
        select(Patient.id).where(Patient.status == PatientStatus.ACTIVE)
    )
    patient_ids = patients_res.scalars().all()

    doses_created = 0
    for pid in patient_ids:
        try:
            doses_created += await generate_today_doses_for_patient(db, pid, now=now)
        except Exception as e:
            logger.warning("Error generating doses for patient %s: %s", pid, e)
            await db.rollback()

    missed_count = await check_missed_doses(db, now=now)
    updates_stopped_count = await check_location_updates_stopped(db, patient_ids)

    return {
        "status": "ok",
        "active_patients_checked": len(patient_ids),
        "doses_generated": doses_created,
        "doses_marked_missed": missed_count,
        "updates_stopped_flagged": updates_stopped_count,
        "ticked_at": now.isoformat(),
    }


async def create_dev_test_dose_in_one_minute(
    db: AsyncSession, patient_id: uuid.UUID
) -> MedicationDose:
    """
    Dev-only test helper: creates a medication dose due in exactly 1 minute.
    Strictly blocked in non-development environments.
    """
    if settings.environment != "development":
        raise ValueError("Dev test doses are only permitted when ENVIRONMENT=development.")

    now = datetime.now(timezone.utc)
    due_at = now + timedelta(minutes=1)

    # Check for existing or create a dummy test medication
    stmt = select(Medication).where(
        Medication.patient_id == patient_id,
        Medication.name == "[DEV] Test Alarm Dose",
    )
    res = await db.execute(stmt)
    med = res.scalar_one_or_none()
    if med is None:
        med = Medication(
            patient_id=patient_id,
            name="[DEV] Test Alarm Dose",
            form="tablet",
            dosage_notes="1 test pill with water",
            instructions="Testing sound & alarm overlay",
            reminder_window_minutes=5,
            max_snoozes=2,
            snooze_duration_minutes=2,
            status="active",
            is_active=True,
        )
        db.add(med)
        await db.flush()

        sched = MedicationSchedule(
            medication_id=med.id,
            patient_id=patient_id,
            time_of_day=due_at.strftime("%H:%M"),
            days_of_week="ALL",
            start_date=now.date(),
            timezone="UTC",
            status="active",
            is_active=True,
        )
        db.add(sched)
        await db.flush()
    else:
        sched_res = await db.execute(
            select(MedicationSchedule).where(MedicationSchedule.medication_id == med.id)
        )
        sched = sched_res.scalars().first()

    dose = MedicationDose(
        schedule_id=sched.id,
        patient_id=patient_id,
        due_at=due_at,
        status=DoseStatus.PENDING,
    )
    db.add(dose)
    await db.commit()
    await db.refresh(dose)
    return dose
