"""B7 Services: Share links, Pings, Check-ins, Lost-ID QR Cards, Schedules/Curfew, Reports, Contacts, Appointments, Timeline & Invites."""

from __future__ import annotations

import hashlib
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from fastapi import HTTPException, status
from sqlalchemy import and_, delete, desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.alert_registry import AlertType
from app.models.alert import Alert, AlertSeverity
from app.models.b7_features import (
    Appointment,
    CaregiverInvitation,
    CheckIn,
    LiveShareLink,
    LocationPingRequest,
    PatientIdCard,
)
from app.models.emergency_contact import EmergencyContact
from app.models.location import Location
from app.models.medication import DoseStatus, MedicationDose
from app.models.patient import Patient, PatientStatus
from app.models.patient_caregiver import PatientCaregiver
from app.models.sos_event import SOSEvent
from app.models.user import User
from app.models.voice_message import VoiceMessage
from app.services import alert_service, geofence_service, notification_service, sse_service, user_notification_service
from app.services.geo import calculate_distance_meters

_DAY_ABBR = ["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"]


def hash_opaque_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def is_within_hhmm_window(hhmm: str, start: str, end: str) -> bool:
    """True when hhmm falls within [start, end), supporting midnight wrap-around (e.g. 22:00-06:00)."""
    if start <= end:
        return start <= hhmm < end
    return hhmm >= start or hhmm < end


def get_local_hhmm_and_day(now_utc: datetime, tz_name: str = "UTC") -> tuple[str, str]:
    try:
        tz = ZoneInfo(tz_name or "UTC")
    except Exception:
        tz = timezone.utc
    local_dt = now_utc.astimezone(tz)
    return local_dt.strftime("%H:%M"), _DAY_ABBR[local_dt.weekday()]


# --- 1. Expiring Revocable Live Share Links ---


async def create_share_link(
    db: AsyncSession,
    *,
    patient_id: uuid.UUID,
    created_by_user_id: uuid.UUID,
    label: str | None,
    expires_in_minutes: int,
) -> tuple[LiveShareLink, str]:
    raw_token = secrets.token_urlsafe(32)
    now = datetime.now(timezone.utc)
    link = LiveShareLink(
        id=uuid.uuid4(),
        patient_id=patient_id,
        created_by_user_id=created_by_user_id,
        label=label.strip() if label else None,
        token_hash=hash_opaque_token(raw_token),
        expires_at=now + timedelta(minutes=expires_in_minutes),
        created_at=now,
    )
    db.add(link)
    await db.commit()
    await db.refresh(link)
    return link, raw_token


async def list_share_links(db: AsyncSession, patient_id: uuid.UUID) -> list[LiveShareLink]:
    res = await db.execute(
        select(LiveShareLink)
        .where(LiveShareLink.patient_id == patient_id)
        .order_by(LiveShareLink.created_at.desc())
        .limit(30)
    )
    return list(res.scalars().all())


async def revoke_share_link(
    db: AsyncSession, patient_id: uuid.UUID, link_id: uuid.UUID
) -> LiveShareLink:
    res = await db.execute(
        select(LiveShareLink).where(LiveShareLink.id == link_id, LiveShareLink.patient_id == patient_id)
    )
    link = res.scalar_one_or_none()
    if link is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Share link not found.")
    if link.revoked_at is None:
        link.revoked_at = datetime.now(timezone.utc)
        await db.commit()
        await db.refresh(link)
    return link


async def resolve_public_share_token(db: AsyncSession, raw_token: str) -> dict:
    token_hash = hash_opaque_token(raw_token)
    res = await db.execute(select(LiveShareLink).where(LiveShareLink.token_hash == token_hash))
    link = res.scalar_one_or_none()
    now = datetime.now(timezone.utc)
    if link is None or link.revoked_at is not None or link.expires_at <= now:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Share link is invalid or expired.")

    patient = await db.get(Patient, link.patient_id)
    if patient is None or patient.status == PatientStatus.ARCHIVED:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Share link is no longer active.")

    overall, latest_loc, per_zone = await geofence_service.evaluate_geofence(db, patient.id)
    snap = geofence_service.build_geofence_snapshot(
        overall, per_zone, getattr(patient, "approaching_boundary_ratio", 0.85)
    )
    first_name = (patient.name or "Patient").strip().split()[0]

    return {
        "patient_first_name": first_name,
        "geofence_status": snap["geofence_status"],
        "primary_zone_name": snap["primary_zone_name"],
        "primary_zone_latitude": snap["primary_zone_latitude"],
        "primary_zone_longitude": snap["primary_zone_longitude"],
        "primary_zone_radius_meters": snap["primary_zone_radius_meters"],
        "latitude": float(latest_loc.latitude) if latest_loc else None,
        "longitude": float(latest_loc.longitude) if latest_loc else None,
        "accuracy": float(latest_loc.accuracy) if latest_loc and latest_loc.accuracy is not None else None,
        "last_seen_at": latest_loc.timestamp if latest_loc else None,
        "expires_at": link.expires_at,
    }


# --- 2. Request Location Ping ---


async def create_location_ping(
    db: AsyncSession, *, patient_id: uuid.UUID, caregiver: User
) -> LocationPingRequest:
    ping = LocationPingRequest(
        id=uuid.uuid4(),
        patient_id=patient_id,
        requested_by_user_id=caregiver.id,
        status="PENDING",
        created_at=datetime.now(timezone.utc),
    )
    db.add(ping)
    await db.commit()
    await db.refresh(ping)

    await user_notification_service.create_user_notifications_for_patient(
        db,
        patient_id,
        category="location_ping",
        event_type="LOCATION_PING_REQUEST",
        severity="HIGH",
        title="Location Update Requested",
        body=f"{caregiver.name or 'Your caretaker'} asked your phone to share a fresh location fix.",
        action_url="/patient/home",
        metadata={"ping_id": str(ping.id)},
        include_caregivers=False,
        include_patient=True,
    )
    await db.commit()
    await sse_service.publish_patient_event(
        db,
        patient_id,
        "location_ping",
        {"ping_id": str(ping.id), "requested_by": caregiver.name or "Caretaker"},
    )
    return ping


async def get_latest_pending_ping(db: AsyncSession, patient_id: uuid.UUID) -> LocationPingRequest | None:
    cutoff = datetime.now(timezone.utc) - timedelta(minutes=15)
    res = await db.execute(
        select(LocationPingRequest)
        .where(
            LocationPingRequest.patient_id == patient_id,
            LocationPingRequest.status == "PENDING",
            LocationPingRequest.created_at >= cutoff,
        )
        .order_by(LocationPingRequest.created_at.desc())
        .limit(1)
    )
    return res.scalars().first()


async def fulfill_location_pings(
    db: AsyncSession, patient_id: uuid.UUID, ping_id: uuid.UUID | None = None
) -> int:
    stmt = select(LocationPingRequest).where(
        LocationPingRequest.patient_id == patient_id,
        LocationPingRequest.status == "PENDING",
    )
    if ping_id is not None:
        stmt = stmt.where(LocationPingRequest.id == ping_id)
    res = await db.execute(stmt)
    pings = list(res.scalars().all())
    now = datetime.now(timezone.utc)
    for p in pings:
        p.status = "FULFILLED"
        p.fulfilled_at = now
    if pings:
        await db.commit()
    return len(pings)


# --- 3. Are You OK Check-Ins ---


async def create_checkin(
    db: AsyncSession,
    *,
    patient_id: uuid.UUID,
    caregiver: User,
    prompt_message: str,
    expires_in_minutes: int,
) -> CheckIn:
    now = datetime.now(timezone.utc)
    checkin = CheckIn(
        id=uuid.uuid4(),
        patient_id=patient_id,
        requested_by_user_id=caregiver.id,
        prompt_message=prompt_message.strip(),
        status="PENDING",
        expires_at=now + timedelta(minutes=expires_in_minutes),
        created_at=now,
    )
    db.add(checkin)
    await db.commit()
    await db.refresh(checkin)

    await user_notification_service.create_user_notifications_for_patient(
        db,
        patient_id,
        category="checkin",
        event_type="CHECKIN_PROMPT",
        severity="HIGH",
        title="Check-in: Are you OK?",
        body=checkin.prompt_message,
        action_url="/patient/home",
        metadata={"checkin_id": str(checkin.id)},
        include_caregivers=False,
        include_patient=True,
    )
    await db.commit()
    await sse_service.publish_patient_event(
        db,
        patient_id,
        "checkin",
        {"checkin_id": str(checkin.id), "prompt_message": checkin.prompt_message, "status": "PENDING"},
    )
    return checkin


async def get_latest_pending_checkin(db: AsyncSession, patient_id: uuid.UUID) -> CheckIn | None:
    now = datetime.now(timezone.utc)
    res = await db.execute(
        select(CheckIn)
        .where(
            CheckIn.patient_id == patient_id,
            CheckIn.status == "PENDING",
            CheckIn.expires_at > now,
        )
        .order_by(CheckIn.created_at.desc())
        .limit(1)
    )
    return res.scalars().first()


async def list_checkins(db: AsyncSession, patient_id: uuid.UUID, limit: int = 20) -> list[CheckIn]:
    res = await db.execute(
        select(CheckIn)
        .where(CheckIn.patient_id == patient_id)
        .order_by(CheckIn.created_at.desc())
        .limit(limit)
    )
    return list(res.scalars().all())


async def respond_to_checkin(
    db: AsyncSession,
    *,
    checkin_id: uuid.UUID,
    patient: Patient,
    response_status: str,
    note: str | None = None,
) -> CheckIn:
    res = await db.execute(
        select(CheckIn).where(CheckIn.id == checkin_id, CheckIn.patient_id == patient.id)
    )
    checkin = res.scalar_one_or_none()
    if checkin is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Check-in not found.")

    checkin.status = response_status
    checkin.response_note = note.strip() if note else None
    checkin.responded_at = datetime.now(timezone.utc)
    await db.commit()
    await db.refresh(checkin)

    if response_status == "NEED_HELP":
        alert = await alert_service.create_alert(
            db,
            patient_id=patient.id,
            alert_type=AlertType.CHECKIN_HELP_NEEDED.value,
            severity=AlertSeverity.HIGH,
            reason=f"{patient.name} tapped 'Need Help' on an Are-You-OK check-in.",
        )
        await notification_service.notify_caregivers_of_alert(
            db, alert, message=f"URGENT Check-in: {patient.name} requested help!"
        )
        await db.commit()
    else:
        await user_notification_service.create_user_notifications_for_patient(
            db,
            patient.id,
            category="checkin",
            event_type="CHECKIN_CONFIRMED",
            severity="LOW",
            title=f"{patient.name} confirmed OK",
            body=f"{patient.name} tapped 'I'm OK' on the check-in.",
            action_url=f"/dashboard?patient_id={patient.id}",
            metadata={"checkin_id": str(checkin.id)},
            include_caregivers=True,
            include_patient=False,
        )
        await db.commit()

    await sse_service.publish_patient_event(
        db,
        patient.id,
        "checkin",
        {"checkin_id": str(checkin.id), "status": checkin.status},
    )
    return checkin


# --- 4. Lost ID QR Card & Public Finder Page ---


async def upsert_patient_id_card(
    db: AsyncSession,
    *,
    patient: Patient,
    caregiver: User,
    public_display_name: str,
    ice_contact_name: str | None,
    ice_contact_phone: str | None,
    helpful_notes: str | None,
) -> tuple[PatientIdCard, str]:
    now = datetime.now(timezone.utc)
    # Revoke prior active cards for this patient
    old_res = await db.execute(
        select(PatientIdCard).where(PatientIdCard.patient_id == patient.id, PatientIdCard.is_active.is_(True))
    )
    for old_card in old_res.scalars().all():
        old_card.is_active = False
        old_card.revoked_at = now

    raw_token = secrets.token_urlsafe(32)
    card = PatientIdCard(
        id=uuid.uuid4(),
        patient_id=patient.id,
        created_by_user_id=caregiver.id,
        token_hash=hash_opaque_token(raw_token),
        public_display_name=public_display_name.strip(),
        ice_contact_name=ice_contact_name.strip() if ice_contact_name else None,
        ice_contact_phone=ice_contact_phone.strip() if ice_contact_phone else None,
        helpful_notes=helpful_notes.strip() if helpful_notes else None,
        is_active=True,
        created_at=now,
    )
    db.add(card)
    await db.commit()
    await db.refresh(card)
    return card, raw_token


async def get_active_id_card(db: AsyncSession, patient_id: uuid.UUID) -> PatientIdCard | None:
    res = await db.execute(
        select(PatientIdCard)
        .where(PatientIdCard.patient_id == patient_id, PatientIdCard.is_active.is_(True))
        .order_by(PatientIdCard.created_at.desc())
        .limit(1)
    )
    return res.scalars().first()


async def revoke_id_card(db: AsyncSession, patient_id: uuid.UUID) -> int:
    res = await db.execute(
        select(PatientIdCard).where(PatientIdCard.patient_id == patient_id, PatientIdCard.is_active.is_(True))
    )
    cards = list(res.scalars().all())
    now = datetime.now(timezone.utc)
    for c in cards:
        c.is_active = False
        c.revoked_at = now
    if cards:
        await db.commit()
    return len(cards)


async def resolve_public_id_card(db: AsyncSession, raw_token: str) -> PatientIdCard:
    res = await db.execute(
        select(PatientIdCard).where(
            PatientIdCard.token_hash == hash_opaque_token(raw_token),
            PatientIdCard.is_active.is_(True),
        )
    )
    card = res.scalar_one_or_none()
    if card is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="ID card not found or revoked.")
    return card


async def submit_finder_report(
    db: AsyncSession,
    *,
    raw_token: str,
    finder_name: str | None,
    finder_phone: str | None,
    message: str,
    latitude: float | None,
    longitude: float | None,
) -> Alert:
    card = await resolve_public_id_card(db, raw_token)
    patient = await db.get(Patient, card.patient_id)
    patient_name = patient.name if patient else card.public_display_name

    # Prevent brute-spam alerts: max 3 alerts from found-card per hour
    one_hr_ago = datetime.now(timezone.utc) - timedelta(hours=1)
    cnt_res = await db.execute(
        select(func.count(Alert.id)).where(
            Alert.patient_id == card.patient_id,
            Alert.alert_type == AlertType.FOUND_PERSON_REPORT.value,
            Alert.occurred_at >= one_hr_ago,
        )
    )
    if (cnt_res.scalar() or 0) >= 3:
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail="Finder alert limit reached recently.")

    who = finder_name or "A helper"
    phone_part = f" ({finder_phone})" if finder_phone else ""
    alert = await alert_service.create_alert(
        db,
        patient_id=card.patient_id,
        alert_type=AlertType.FOUND_PERSON_REPORT.value,
        severity=AlertSeverity.HIGH,
        reason=f"{who}{phone_part} scanned {patient_name}'s Lost-ID QR card: {message}",
        latitude=latitude,
        longitude=longitude,
    )
    await notification_service.notify_caregivers_of_alert(
        db, alert, message=f"Lost-ID Alert for {patient_name}: {who} reported finding them."
    )
    await db.commit()
    return alert


# --- 6. Daily / Weekly Adherence & Mobility Report ---


async def build_patient_report_summary(db: AsyncSession, patient: Patient, days: int = 7) -> dict:
    days_clamped = max(1, min(int(days or 7), 90))
    now = datetime.now(timezone.utc)
    since = now - timedelta(days=days_clamped)

    # Locations & distance calculation
    loc_res = await db.execute(
        select(Location)
        .where(Location.patient_id == patient.id, Location.timestamp >= since)
        .order_by(Location.timestamp.asc())
    )
    locations = list(loc_res.scalars().all())
    total_distance_meters = 0.0
    for idx in range(1, len(locations)):
        prev = locations[idx - 1]
        curr = locations[idx]
        step = calculate_distance_meters(
            float(prev.latitude), float(prev.longitude), float(curr.latitude), float(curr.longitude)
        )
        # Filter extreme GPS glitches > 50km/step
        if step < 50000:
            total_distance_meters += step

    # Medication adherence
    dose_res = await db.execute(
        select(MedicationDose.status, func.count(MedicationDose.id))
        .where(MedicationDose.patient_id == patient.id, MedicationDose.due_at >= since)
        .group_by(MedicationDose.status)
    )
    dose_counts = {str(st.value if hasattr(st, "value") else st).lower(): int(cnt) for st, cnt in dose_res.all()}
    taken = dose_counts.get("taken", 0)
    missed = dose_counts.get("missed", 0)
    pending = dose_counts.get("pending", 0) + dose_counts.get("snoozed", 0)
    completed_total = taken + missed
    adherence_pct = round((taken / completed_total) * 100.0, 1) if completed_total > 0 else 100.0

    # Alerts summary
    alert_res = await db.execute(
        select(Alert.severity, func.count(Alert.id))
        .where(Alert.patient_id == patient.id, Alert.occurred_at >= since)
        .group_by(Alert.severity)
    )
    alerts_by_severity = {str(sev.value if hasattr(sev, "value") else sev): int(cnt) for sev, cnt in alert_res.all()}

    sos_cnt_res = await db.execute(
        select(func.count(SOSEvent.id)).where(SOSEvent.patient_id == patient.id, SOSEvent.triggered_at >= since)
    )
    sos_count = int(sos_cnt_res.scalar() or 0)

    checkin_res = await db.execute(
        select(CheckIn.status, func.count(CheckIn.id))
        .where(CheckIn.patient_id == patient.id, CheckIn.created_at >= since)
        .group_by(CheckIn.status)
    )
    checkins_by_status = {str(st): int(cnt) for st, cnt in checkin_res.all()}

    return {
        "patient_id": str(patient.id),
        "patient_name": patient.name,
        "days": days_clamped,
        "generated_at": now.isoformat(),
        "since": since.isoformat(),
        "location_points_count": len(locations),
        "estimated_distance_meters": round(total_distance_meters, 1),
        "estimated_distance_km": round(total_distance_meters / 1000.0, 2),
        "medication_adherence_pct": adherence_pct,
        "doses_taken": taken,
        "doses_missed": missed,
        "doses_pending": pending,
        "alerts_total": sum(alerts_by_severity.values()),
        "alerts_by_severity": alerts_by_severity,
        "sos_events_count": sos_count,
        "checkins_confirmed": checkins_by_status.get("CONFIRMED", 0),
        "checkins_need_help": checkins_by_status.get("NEED_HELP", 0),
        "checkins_missed": checkins_by_status.get("MISSED", 0),
    }


# --- 10. Appointments CRUD ---


async def list_appointments(db: AsyncSession, patient_id: uuid.UUID) -> list[Appointment]:
    res = await db.execute(
        select(Appointment)
        .where(Appointment.patient_id == patient_id)
        .order_by(Appointment.scheduled_at.asc())
        .limit(100)
    )
    return list(res.scalars().all())


async def create_appointment(
    db: AsyncSession, *, patient_id: uuid.UUID, user: User, payload
) -> Appointment:
    appt = Appointment(
        id=uuid.uuid4(),
        patient_id=patient_id,
        created_by_user_id=user.id,
        title=payload.title.strip(),
        location_name=payload.location_name.strip() if payload.location_name else None,
        scheduled_at=payload.scheduled_at,
        remind_minutes_before=payload.remind_minutes_before,
        notes=payload.notes.strip() if payload.notes else None,
        status="SCHEDULED",
        created_at=datetime.now(timezone.utc),
    )
    db.add(appt)
    await db.commit()
    await db.refresh(appt)
    return appt


async def update_appointment(
    db: AsyncSession, *, patient_id: uuid.UUID, appointment_id: uuid.UUID, payload
) -> Appointment:
    res = await db.execute(
        select(Appointment).where(Appointment.id == appointment_id, Appointment.patient_id == patient_id)
    )
    appt = res.scalar_one_or_none()
    if appt is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Appointment not found.")

    data = payload.model_dump(exclude_unset=True)
    for k, v in data.items():
        setattr(appt, k, v.strip() if isinstance(v, str) and k in {"title", "location_name", "notes"} else v)
    await db.commit()
    await db.refresh(appt)
    return appt


async def delete_appointment(
    db: AsyncSession, *, patient_id: uuid.UUID, appointment_id: uuid.UUID
) -> None:
    res = await db.execute(
        select(Appointment).where(Appointment.id == appointment_id, Appointment.patient_id == patient_id)
    )
    appt = res.scalar_one_or_none()
    if appt is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Appointment not found.")
    await db.delete(appt)
    await db.commit()


# --- 11. Emergency Contacts CRUD ---


async def list_emergency_contacts(db: AsyncSession, patient_id: uuid.UUID) -> list[EmergencyContact]:
    res = await db.execute(
        select(EmergencyContact)
        .where(EmergencyContact.patient_id == patient_id, EmergencyContact.is_active.is_(True))
        .order_by(EmergencyContact.priority.asc().nullslast(), EmergencyContact.created_at.asc())
    )
    return list(res.scalars().all())


async def create_emergency_contact(db: AsyncSession, patient_id: uuid.UUID, payload) -> EmergencyContact:
    contact = EmergencyContact(
        id=uuid.uuid4(),
        patient_id=patient_id,
        contact_name=payload.contact_name.strip(),
        relationship_to_patient=payload.relationship_to_patient.strip() if payload.relationship_to_patient else None,
        phone=payload.phone.strip(),
        email=payload.email.strip() if payload.email else None,
        priority=payload.priority,
        is_active=True,
    )
    db.add(contact)
    await db.commit()
    await db.refresh(contact)
    return contact


async def update_emergency_contact(
    db: AsyncSession, patient_id: uuid.UUID, contact_id: uuid.UUID, payload
) -> EmergencyContact:
    res = await db.execute(
        select(EmergencyContact).where(
            EmergencyContact.id == contact_id,
            EmergencyContact.patient_id == patient_id,
            EmergencyContact.is_active.is_(True),
        )
    )
    contact = res.scalar_one_or_none()
    if contact is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Emergency contact not found.")
    for k, v in payload.model_dump(exclude_unset=True).items():
        setattr(contact, k, v.strip() if isinstance(v, str) else v)
    await db.commit()
    await db.refresh(contact)
    return contact


async def delete_emergency_contact(
    db: AsyncSession, patient_id: uuid.UUID, contact_id: uuid.UUID
) -> None:
    res = await db.execute(
        select(EmergencyContact).where(EmergencyContact.id == contact_id, EmergencyContact.patient_id == patient_id)
    )
    contact = res.scalar_one_or_none()
    if contact is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Emergency contact not found.")
    await db.delete(contact)
    await db.commit()


# --- 12. Unified Activity Timeline ---


async def build_activity_timeline(db: AsyncSession, patient_id: uuid.UUID, limit: int = 50) -> list[dict]:
    per_source_limit = max(10, min(int(limit or 50), 50))
    events: list[dict] = []

    alerts_res = await db.execute(
        select(Alert).where(Alert.patient_id == patient_id).order_by(Alert.occurred_at.desc()).limit(per_source_limit)
    )
    for a in alerts_res.scalars().all():
        events.append({
            "id": f"alert-{a.id}",
            "kind": "alert",
            "title": str(a.alert_type),
            "description": a.reason,
            "severity": str(a.severity.value if hasattr(a.severity, "value") else a.severity),
            "occurred_at": a.occurred_at,
        })

    checkins_res = await db.execute(
        select(CheckIn).where(CheckIn.patient_id == patient_id).order_by(CheckIn.created_at.desc()).limit(per_source_limit)
    )
    for c in checkins_res.scalars().all():
        events.append({
            "id": f"checkin-{c.id}",
            "kind": "checkin",
            "title": f"Check-in: {c.status}",
            "description": c.response_note or c.prompt_message,
            "severity": "HIGH" if c.status == "NEED_HELP" else "LOW",
            "occurred_at": c.responded_at or c.created_at,
        })

    msgs_res = await db.execute(
        select(VoiceMessage)
        .where(VoiceMessage.patient_id == patient_id, VoiceMessage.deleted_at.is_(None))
        .order_by(VoiceMessage.created_at.desc())
        .limit(per_source_limit)
    )
    for m in msgs_res.scalars().all():
        role_lbl = "Patient" if str(m.sender_role.value if hasattr(m.sender_role, "value") else m.sender_role) == "PATIENT" else "Caregiver"
        events.append({
            "id": f"voice-{m.id}",
            "kind": "voice_message",
            "title": f"{role_lbl} Message",
            "description": m.text_content or f"Voice note ({round(m.duration_seconds)}s)",
            "severity": "LOW",
            "occurred_at": m.created_at,
        })

    doses_res = await db.execute(
        select(MedicationDose)
        .where(
            MedicationDose.patient_id == patient_id,
            MedicationDose.status.in_([DoseStatus.TAKEN, DoseStatus.MISSED]),
        )
        .order_by(MedicationDose.due_at.desc())
        .limit(per_source_limit)
    )
    for d in doses_res.scalars().all():
        st = str(d.status.value if hasattr(d.status, "value") else d.status).upper()
        events.append({
            "id": f"dose-{d.id}",
            "kind": "medication",
            "title": f"Medicine Dose {st}",
            "description": f"Scheduled dose {st.lower()}.",
            "severity": "MEDIUM" if st == "MISSED" else "LOW",
            "occurred_at": d.taken_at or d.due_at,
        })

    appts_res = await db.execute(
        select(Appointment).where(Appointment.patient_id == patient_id).order_by(Appointment.scheduled_at.desc()).limit(20)
    )
    for ap in appts_res.scalars().all():
        events.append({
            "id": f"appt-{ap.id}",
            "kind": "appointment",
            "title": f"Appointment: {ap.title}",
            "description": ap.location_name or ap.notes or ap.status,
            "severity": "LOW",
            "occurred_at": ap.scheduled_at,
        })

    events.sort(key=lambda item: item["occurred_at"], reverse=True)
    trimmed = events[: max(1, min(int(limit or 50), 100))]
    for item in trimmed:
        item["occurred_at"] = item["occurred_at"].isoformat()
    return trimmed


# --- 13. Caregiver Collaboration & Invitations (OWNER / VIEWER) ---


async def list_caregiver_members(db: AsyncSession, patient_id: uuid.UUID) -> list[dict]:
    res = await db.execute(
        select(PatientCaregiver, User)
        .join(User, User.id == PatientCaregiver.user_id)
        .where(PatientCaregiver.patient_id == patient_id, PatientCaregiver.is_active.is_(True))
        .order_by(PatientCaregiver.assigned_at.asc())
    )
    return [
        {
            "user_id": user.id,
            "name": user.name,
            "email": user.email,
            "role": (link.role or "OWNER").upper(),
            "assigned_at": link.assigned_at,
        }
        for link, user in res.all()
    ]


async def create_caregiver_invitation(
    db: AsyncSession,
    *,
    patient_id: uuid.UUID,
    inviter: User,
    invitee_email: str,
    role: str,
) -> tuple[CaregiverInvitation, str]:
    normalized_email = invitee_email.strip().lower()
    raw_token = secrets.token_urlsafe(32)
    now = datetime.now(timezone.utc)
    invite = CaregiverInvitation(
        id=uuid.uuid4(),
        patient_id=patient_id,
        invited_by_user_id=inviter.id,
        invitee_email=normalized_email,
        role=role.upper(),
        token_hash=hash_opaque_token(raw_token),
        status="PENDING",
        expires_at=now + timedelta(days=7),
        created_at=now,
    )
    db.add(invite)
    await db.commit()
    await db.refresh(invite)
    return invite, raw_token


async def list_caregiver_invitations(db: AsyncSession, patient_id: uuid.UUID) -> list[CaregiverInvitation]:
    res = await db.execute(
        select(CaregiverInvitation)
        .where(CaregiverInvitation.patient_id == patient_id)
        .order_by(CaregiverInvitation.created_at.desc())
        .limit(30)
    )
    return list(res.scalars().all())


async def revoke_caregiver_invitation(
    db: AsyncSession, *, patient_id: uuid.UUID, invite_id: uuid.UUID
) -> None:
    res = await db.execute(
        select(CaregiverInvitation).where(
            CaregiverInvitation.id == invite_id,
            CaregiverInvitation.patient_id == patient_id,
        )
    )
    invite = res.scalar_one_or_none()
    if invite is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invitation not found.")
    if invite.status == "PENDING":
        invite.status = "REVOKED"
        await db.commit()


async def remove_caregiver_member(
    db: AsyncSession, *, patient_id: uuid.UUID, target_user_id: uuid.UUID
) -> None:
    res = await db.execute(
        select(PatientCaregiver).where(
            PatientCaregiver.patient_id == patient_id,
            PatientCaregiver.user_id == target_user_id,
        )
    )
    link = res.scalar_one_or_none()
    if link is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Caregiver member not found.")
    link.is_active = False
    await db.commit()


async def accept_caregiver_invitation(
    db: AsyncSession, *, current_user: User, raw_token: str
) -> dict:
    res = await db.execute(
        select(CaregiverInvitation).where(CaregiverInvitation.token_hash == hash_opaque_token(raw_token))
    )
    invite = res.scalar_one_or_none()
    now = datetime.now(timezone.utc)
    if invite is None or invite.status != "PENDING" or invite.expires_at <= now:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invitation is invalid or expired.")

    if invite.invitee_email.strip().lower() != current_user.email.strip().lower():
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This invitation was sent to a different email address.",
        )

    existing_res = await db.execute(
        select(PatientCaregiver).where(
            PatientCaregiver.patient_id == invite.patient_id,
            PatientCaregiver.user_id == current_user.id,
        )
    )
    link = existing_res.scalar_one_or_none()
    if link is None:
        link = PatientCaregiver(
            id=uuid.uuid4(),
            patient_id=invite.patient_id,
            user_id=current_user.id,
            is_active=True,
            role=invite.role.upper(),
        )
        db.add(link)
    else:
        link.is_active = True
        link.role = invite.role.upper()

    invite.status = "ACCEPTED"
    invite.accepted_at = now
    await db.commit()
    return {"accepted": True, "patient_id": str(invite.patient_id), "role": link.role}


async def revoke_caregiver_invitation(
    db: AsyncSession, *, patient_id: uuid.UUID, invite_id: uuid.UUID
) -> None:
    res = await db.execute(
        select(CaregiverInvitation).where(
            CaregiverInvitation.id == invite_id,
            CaregiverInvitation.patient_id == patient_id,
        )
    )
    invite = res.scalar_one_or_none()
    if invite is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invitation not found.")
    invite.status = "REVOKED"
    await db.commit()


async def remove_caregiver_member(
    db: AsyncSession, *, patient_id: uuid.UUID, target_user_id: uuid.UUID, acting_user_id: uuid.UUID
) -> None:
    if target_user_id == acting_user_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cannot remove yourself from your own patient.")
    res = await db.execute(
        select(PatientCaregiver).where(
            PatientCaregiver.patient_id == patient_id,
            PatientCaregiver.user_id == target_user_id,
            PatientCaregiver.is_active.is_(True),
        )
    )
    link = res.scalar_one_or_none()
    if link is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Caregiver member not found.")
    link.is_active = False
    await db.commit()


# --- B7 Scheduler Hooks (Curfew / Overdue Check-ins / Appointments / Expired Share Links) ---


async def run_b7_scheduler_tasks(db: AsyncSession, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    missed_checkins = 0
    appt_reminders = 0

    # 1. Overdue pending check-ins -> MISSED
    overdue_res = await db.execute(
        select(CheckIn).where(CheckIn.status == "PENDING", CheckIn.expires_at < now)
    )
    for chk in overdue_res.scalars().all():
        chk.status = "MISSED"
        missed_checkins += 1
        patient = await db.get(Patient, chk.patient_id)
        p_name = patient.name if patient else "Patient"
        alert = await alert_service.create_alert(
            db,
            patient_id=chk.patient_id,
            alert_type=AlertType.CHECKIN_MISSED.value,
            severity=AlertSeverity.MEDIUM,
            reason=f"{p_name} did not respond to check-in '{chk.prompt_message}' before expiration.",
        )
        await notification_service.notify_caregivers_of_alert(
            db, alert, message=f"Check-in Overdue: {p_name} did not respond in time."
        )

    # 2. Upcoming Appointment Reminders
    sched_res = await db.execute(
        select(Appointment).where(
            Appointment.status == "SCHEDULED",
            Appointment.reminder_sent_at.is_(None),
            Appointment.scheduled_at >= now,
            Appointment.scheduled_at <= now + timedelta(days=1),
        )
    )
    for appt in sched_res.scalars().all():
        trigger_at = appt.scheduled_at - timedelta(minutes=appt.remind_minutes_before or 60)
        if now >= trigger_at:
            appt.reminder_sent_at = now
            appt_reminders += 1
            await user_notification_service.create_user_notifications_for_patient(
                db,
                appt.patient_id,
                category="appointment",
                event_type=AlertType.APPOINTMENT_REMINDER.value,
                severity="LOW",
                title=f"Reminder: {appt.title}",
                body=f"Scheduled in {appt.remind_minutes_before} min" + (f" at {appt.location_name}" if appt.location_name else ""),
                action_url=f"/dashboard?patient_id={appt.patient_id}",
                metadata={"appointment_id": str(appt.id)},
                include_caregivers=True,
                include_patient=True,
            )

    # 3. Prune expired live share links older than 30 days
    prune_cutoff = now - timedelta(days=30)
    await db.execute(delete(LiveShareLink).where(LiveShareLink.expires_at < prune_cutoff))

    if missed_checkins or appt_reminders:
        await db.commit()
    return {"missed_checkins": missed_checkins, "appointment_reminders": appt_reminders}
