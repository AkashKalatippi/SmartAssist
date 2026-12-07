"""
Medication reminder service.

This module handles:
1. Caregiver CRUD for medications and multi-time schedules.
2. Dose materialization with timezone and day-of-week awareness.
3. Pause, resume, extend, and delete lifecycle actions.
4. Caregiver timeline (today, upcoming 7 days, history, adherence).
5. Patient dose response actions (take, snooze, skip).

DISCLAIMER: This system is a TECHNICAL REMINDER TOOL ONLY. Nothing here
constitutes medical advice, diagnostic evaluations, or dosing guidance.
Dosage notes and instructions are stored verbatim as entered by the caregiver
and are never interpreted by the system.
"""

from datetime import date, datetime, timedelta, timezone
import uuid
import zoneinfo

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.medication import DoseStatus, Medication, MedicationDose, MedicationSchedule


def utc_today() -> date:
    """Returns today's date in UTC."""
    return datetime.now(timezone.utc).date()


def parse_tz(tz_name: str) -> zoneinfo.ZoneInfo:
    """Safe timezone parser with fallback to UTC."""
    try:
        return zoneinfo.ZoneInfo(tz_name)
    except Exception:
        return zoneinfo.ZoneInfo("UTC")


# ── Caregiver-facing CRUD & Lifecycle ──────────────────────────────────────────

async def create_medication(
    db: AsyncSession,
    patient_id: uuid.UUID,
    name: str,
    form: str = "tablet",
    dosage_notes: str | None = None,
    instructions: str | None = None,
    reminder_times: list[str] | None = None,
    days_of_week: str = "ALL",
    start_date: date | None = None,
    end_date: date | None = None,
    duration_days: int | None = None,
    timezone_str: str = "UTC",
    reminder_window_minutes: int = 30,
    max_snoozes: int = 3,
    snooze_duration_minutes: int = 10,
) -> Medication:
    if start_date is None:
        start_date = utc_today()

    if duration_days is not None and duration_days > 0 and end_date is None:
        end_date = start_date + timedelta(days=duration_days - 1)
    elif end_date is not None and duration_days is None:
        duration_days = max(1, (end_date - start_date).days + 1)

    med = Medication(
        patient_id=patient_id,
        name=name,
        form=form,
        dosage_notes=dosage_notes,
        instructions=instructions,
        reminder_window_minutes=reminder_window_minutes,
        max_snoozes=max_snoozes,
        snooze_duration_minutes=snooze_duration_minutes,
        status="active",
        is_active=True,
    )
    db.add(med)
    await db.flush()

    # Create schedules for each reminder time
    times = reminder_times or ["08:00"]
    for t in times:
        sched = MedicationSchedule(
            medication_id=med.id,
            patient_id=patient_id,
            time_of_day=t,
            days_of_week=days_of_week or "ALL",
            start_date=start_date,
            end_date=end_date,
            duration_days=duration_days,
            timezone=timezone_str or "UTC",
            status="active",
            is_active=True,
        )
        db.add(sched)

    await db.commit()
    return await get_medication(db, med.id, patient_id)


async def get_medication(
    db: AsyncSession,
    medication_id: uuid.UUID,
    patient_id: uuid.UUID,
) -> Medication | None:
    result = await db.execute(
        select(Medication)
        .options(selectinload(Medication.schedules))
        .where(
            Medication.id == medication_id,
            Medication.patient_id == patient_id,
        )
    )
    return result.scalar_one_or_none()


async def list_medications(
    db: AsyncSession,
    patient_id: uuid.UUID,
    active_only: bool = False,
) -> list[Medication]:
    stmt = (
        select(Medication)
        .options(selectinload(Medication.schedules))
        .where(Medication.patient_id == patient_id)
    )
    if active_only:
        stmt = stmt.where(Medication.is_active.is_(True), Medication.status == "active")
    stmt = stmt.order_by(Medication.created_at.desc())
    result = await db.execute(stmt)
    return list(result.scalars().all())


async def update_medication(
    db: AsyncSession,
    med: Medication,
    name: str | None = None,
    form: str | None = None,
    dosage_notes: str | None = None,
    instructions: str | None = None,
    reminder_times: list[str] | None = None,
    days_of_week: str | None = None,
    start_date: date | None = None,
    end_date: date | None = None,
    duration_days: int | None = None,
    timezone_str: str | None = None,
    reminder_window_minutes: int | None = None,
    max_snoozes: int | None = None,
    snooze_duration_minutes: int | None = None,
    status: str | None = None,
    is_active: bool | None = None,
) -> Medication:
    if name is not None:
        med.name = name
    if form is not None:
        med.form = form
    if dosage_notes is not None:
        med.dosage_notes = dosage_notes
    if instructions is not None:
        med.instructions = instructions
    if reminder_window_minutes is not None:
        med.reminder_window_minutes = reminder_window_minutes
    if max_snoozes is not None:
        med.max_snoozes = max_snoozes
    if snooze_duration_minutes is not None:
        med.snooze_duration_minutes = snooze_duration_minutes
    if status is not None:
        med.status = status
    if is_active is not None:
        med.is_active = is_active

    # If reminder_times or scheduling parameters changed, update schedules
    if reminder_times is not None:
        # Deactivate previous schedules
        for s in med.schedules:
            s.is_active = False
            s.status = "archived"

        # Create new schedules
        effective_start = start_date or utc_today()
        effective_duration = duration_days
        effective_end = end_date
        if effective_duration is not None and effective_duration > 0 and effective_end is None:
            effective_end = effective_start + timedelta(days=effective_duration - 1)

        for t in reminder_times:
            new_sched = MedicationSchedule(
                medication_id=med.id,
                patient_id=med.patient_id,
                time_of_day=t,
                days_of_week=days_of_week or "ALL",
                start_date=effective_start,
                end_date=effective_end,
                duration_days=effective_duration,
                timezone=timezone_str or "UTC",
                status="active",
                is_active=True,
            )
            db.add(new_sched)
    else:
        # Update existing active schedules with common fields if passed
        for s in med.schedules:
            if s.is_active:
                if days_of_week is not None:
                    s.days_of_week = days_of_week
                if start_date is not None:
                    s.start_date = start_date
                if end_date is not None:
                    s.end_date = end_date
                if duration_days is not None:
                    s.duration_days = duration_days
                if timezone_str is not None:
                    s.timezone = timezone_str
                if status is not None:
                    s.status = status

    await db.commit()
    return await get_medication(db, med.id, med.patient_id)


async def pause_medication(db: AsyncSession, med: Medication) -> Medication:
    med.status = "paused"
    for s in med.schedules:
        s.status = "paused"
    await db.commit()
    return await get_medication(db, med.id, med.patient_id)


async def resume_medication(db: AsyncSession, med: Medication) -> Medication:
    med.status = "active"
    med.is_active = True
    today = utc_today()
    for s in med.schedules:
        if s.end_date is None or s.end_date >= today:
            s.status = "active"
            s.is_active = True
    await db.commit()
    return await get_medication(db, med.id, med.patient_id)


async def extend_medication(
    db: AsyncSession, med: Medication, extra_days: int
) -> Medication:
    """Extends end_date and duration_days by extra_days, reopening completed schedules."""
    today = utc_today()
    for s in med.schedules:
        base_date = s.end_date or today
        s.end_date = base_date + timedelta(days=extra_days)
        if s.duration_days is not None:
            s.duration_days += extra_days
        s.status = "active"
        s.is_active = True
    med.status = "active"
    med.is_active = True
    await db.commit()
    return await get_medication(db, med.id, med.patient_id)


async def delete_medication(db: AsyncSession, med: Medication) -> None:
    """Soft delete: deactivates medication, schedules, and cancels future pending doses."""
    med.is_active = False
    med.status = "archived"
    for s in med.schedules:
        s.is_active = False
        s.status = "archived"

    # Remove un-taken pending doses in the future
    now = datetime.now(timezone.utc)
    await db.execute(
        delete(MedicationDose)
        .where(
            MedicationDose.schedule_id.in_([s.id for s in med.schedules]),
            MedicationDose.status == DoseStatus.PENDING,
            MedicationDose.due_at >= now,
        )
    )
    await db.commit()


# ── Dose Materialization ──────────────────────────────────────────────────────

WEEKDAY_MAP = {
    0: "MON",
    1: "TUE",
    2: "WED",
    3: "THU",
    4: "FRI",
    5: "SAT",
    6: "SUN",
}


def is_schedule_active_on_date(sched: MedicationSchedule, check_date: date) -> bool:
    """Checks if the schedule is valid for check_date (start/end validity + day of week)."""
    if check_date < sched.start_date:
        return False
    if sched.end_date is not None and check_date > sched.end_date:
        return False

    days = sched.days_of_week.upper().strip()
    if days == "ALL" or not days:
        return True

    current_day_abbr = WEEKDAY_MAP[check_date.weekday()]
    allowed_days = [d.strip() for d in days.split(",")]
    return current_day_abbr in allowed_days


async def materialize_doses_for_date(
    db: AsyncSession,
    patient_id: uuid.UUID,
    target_date: date,
    now_utc: datetime | None = None,
) -> int:
    """
    Generates doses for target_date across all active schedules for the patient.
    Interprets time_of_day in the schedule's timezone and stores due_at in UTC.
    Idempotent: skips if dose already exists within a 45-minute window of due_at.
    """
    now_utc = now_utc or datetime.now(timezone.utc)

    stmt = (
        select(MedicationSchedule, Medication)
        .join(Medication, Medication.id == MedicationSchedule.medication_id)
        .where(
            MedicationSchedule.patient_id == patient_id,
            MedicationSchedule.is_active.is_(True),
            MedicationSchedule.status == "active",
            Medication.is_active.is_(True),
            Medication.status == "active",
        )
    )
    result = await db.execute(stmt)
    rows = result.all()
    created_count = 0

    for sched, med in rows:
        # 1. Check end_date expiry: if past, mark schedule/med completed
        if sched.end_date is not None and target_date > sched.end_date:
            sched.status = "completed"
            continue

        # 2. Check weekday match
        if not is_schedule_active_on_date(sched, target_date):
            continue

        # 3. Calculate timezone-aware due_at
        try:
            hour, minute = map(int, sched.time_of_day.split(":"))
            tz = parse_tz(sched.timezone)
            local_dt = datetime(
                target_date.year, target_date.month, target_date.day, hour, minute, 0, tzinfo=tz
            )
            due_at_utc = local_dt.astimezone(timezone.utc)
        except Exception:
            continue

        # 4. Check idempotency
        existing = await db.execute(
            select(MedicationDose.id)
            .where(
                MedicationDose.schedule_id == sched.id,
                MedicationDose.due_at >= due_at_utc - timedelta(minutes=45),
                MedicationDose.due_at <= due_at_utc + timedelta(minutes=45),
            )
            .limit(1)
        )
        if existing.scalars().first() is None:
            dose = MedicationDose(
                schedule_id=sched.id,
                patient_id=patient_id,
                due_at=due_at_utc,
                status=DoseStatus.PENDING,
            )
            db.add(dose)
            created_count += 1

    if created_count > 0:
        await db.commit()
    return created_count


# ── Caregiver Timeline & Views ────────────────────────────────────────────────

async def get_today_timeline(
    db: AsyncSession, patient_id: uuid.UUID, client_date: date | None = None
) -> list[dict]:
    """Returns today's doses with medication details and enriched DUE status."""
    today = client_date or utc_today()
    # Materialize today's doses on demand
    await materialize_doses_for_date(db, patient_id, today)

    now = datetime.now(timezone.utc)
    start_utc = datetime(today.year, today.month, today.day, 0, 0, 0, tzinfo=timezone.utc) - timedelta(hours=14)
    end_utc = datetime(today.year, today.month, today.day, 23, 59, 59, tzinfo=timezone.utc) + timedelta(hours=14)

    stmt = (
        select(MedicationDose, Medication, MedicationSchedule)
        .join(MedicationSchedule, MedicationSchedule.id == MedicationDose.schedule_id)
        .join(Medication, Medication.id == MedicationSchedule.medication_id)
        .where(
            MedicationDose.patient_id == patient_id,
            MedicationDose.due_at >= start_utc,
            MedicationDose.due_at <= end_utc,
        )
        .order_by(MedicationDose.due_at.asc())
    )
    result = await db.execute(stmt)
    items = []
    for dose, med, sched in result.all():
        effective_status = dose.status
        if dose.status == DoseStatus.PENDING and dose.due_at <= now:
            effective_status = DoseStatus.DUE

        items.append({
            "id": dose.id,
            "medication_id": med.id,
            "medication_name": med.name,
            "form": med.form,
            "dosage_notes": med.dosage_notes,
            "instructions": med.instructions,
            "due_at": dose.due_at,
            "time_of_day": sched.time_of_day,
            "status": effective_status,
            "taken_at": dose.taken_at,
            "snooze_count": dose.snooze_count,
        })
    return items


async def get_upcoming_7_days(
    db: AsyncSession, patient_id: uuid.UUID, start_from: date | None = None
) -> list[dict]:
    """Returns scheduled doses across the next 7 days."""
    start = start_from or utc_today()
    for offset in range(7):
        await materialize_doses_for_date(db, patient_id, start + timedelta(days=offset))

    now = datetime.now(timezone.utc)
    end_date = start + timedelta(days=7)
    start_utc = datetime(start.year, start.month, start.day, 0, 0, 0, tzinfo=timezone.utc)
    end_utc = datetime(end_date.year, end_date.month, end_date.day, 23, 59, 59, tzinfo=timezone.utc)

    stmt = (
        select(MedicationDose, Medication, MedicationSchedule)
        .join(MedicationSchedule, MedicationSchedule.id == MedicationDose.schedule_id)
        .join(Medication, Medication.id == MedicationSchedule.medication_id)
        .where(
            MedicationDose.patient_id == patient_id,
            MedicationDose.due_at >= start_utc,
            MedicationDose.due_at <= end_utc,
        )
        .order_by(MedicationDose.due_at.asc())
    )
    result = await db.execute(stmt)
    items = []
    for dose, med, sched in result.all():
        status = dose.status
        if status == DoseStatus.PENDING and dose.due_at <= now:
            status = DoseStatus.DUE
        items.append({
            "id": dose.id,
            "medication_id": med.id,
            "medication_name": med.name,
            "form": med.form,
            "dosage_notes": med.dosage_notes,
            "instructions": med.instructions,
            "due_at": dose.due_at,
            "time_of_day": sched.time_of_day,
            "status": status,
            "taken_at": dose.taken_at,
            "snooze_count": dose.snooze_count,
        })
    return items


async def get_adherence_summary(
    db: AsyncSession,
    patient_id: uuid.UUID,
    since: datetime,
) -> dict:
    """Calculates adherence metrics and breakdown."""
    stmt = (
        select(MedicationDose.status)
        .where(
            MedicationDose.patient_id == patient_id,
            MedicationDose.due_at >= since,
        )
    )
    result = await db.execute(stmt)
    statuses = [row[0] for row in result.all()]
    taken = statuses.count(DoseStatus.TAKEN)
    missed = statuses.count(DoseStatus.MISSED)
    pending = statuses.count(DoseStatus.PENDING)
    snoozed = statuses.count(DoseStatus.SNOOZED)
    skipped = statuses.count(DoseStatus.SKIPPED)
    total = len(statuses)

    answered = taken + missed + skipped
    pct = round((taken / answered) * 100, 1) if answered > 0 else 100.0

    return {
        "taken": taken,
        "missed": missed,
        "pending": pending,
        "snoozed": snoozed,
        "skipped": skipped,
        "total": total,
        "adherence_percentage": pct,
        "since": since,
    }
