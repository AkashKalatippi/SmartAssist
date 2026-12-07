"""B7 FastAPI Router – Live Share Links, Pings, Check-ins, ID Cards, Appointments,
Emergency Contacts, Timeline, Caregiver Collaboration, Report.
"""
from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db, get_current_user, get_authorized_patient, require_caregiver_owner
from app.models.patient import Patient
from app.models.user import User
from app.schemas.b7_features import (
    AcceptInvitationRequest,
    AppointmentCreate,
    AppointmentResponse,
    AppointmentUpdate,
    CaregiverInvitationResponse,
    CaregiverInviteCreate,
    CaregiverMemberResponse,
    CheckInCreate,
    CheckInResponse,
    EmergencyContactCreate,
    EmergencyContactResponse,
    EmergencyContactUpdate,
    FoundPersonReportCreate,
    IdCardResponse,
    IdCardUpsert,
    LocationPingResponse,
    PublicFoundCardResponse,
    PublicShareViewResponse,
    ShareLinkCreate,
    ShareLinkResponse,
)
from app.services import b7_service
from app.core.config import settings

router = APIRouter(prefix="/api", tags=["b7-features"])

# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------

def _share_url(raw_token: str) -> str:
    base = getattr(settings, "frontend_base_url", "").rstrip("/") or ""
    return f"{base}/share/{raw_token}"


def _card_url(raw_token: str) -> str:
    base = getattr(settings, "frontend_base_url", "").rstrip("/") or ""
    return f"{base}/id-card/{raw_token}"


def _invite_url(raw_token: str) -> str:
    base = getattr(settings, "frontend_base_url", "").rstrip("/") or ""
    return f"{base}/caregiver-invitations/accept?token={raw_token}"


# ---------------------------------------------------------------------------
# 1. Live Share Links
# ---------------------------------------------------------------------------

@router.post("/patients/{patient_id}/share-links", response_model=ShareLinkResponse, status_code=201)
async def create_share_link(
    patient_id: uuid.UUID,
    body: ShareLinkCreate,
    current_user: User = Depends(get_current_user),
    patient: Patient = Depends(get_authorized_patient),
    db: AsyncSession = Depends(get_db),
) -> ShareLinkResponse:
    link, raw_token = await b7_service.create_share_link(
        db,
        patient_id=patient.id,
        created_by_user_id=current_user.id,
        label=body.label,
        expires_in_minutes=body.expires_in_minutes,
    )
    now_utc = link.expires_at.__class__.now if hasattr(link.expires_at, "__class__") else None
    return ShareLinkResponse(
        id=link.id,
        patient_id=link.patient_id,
        label=link.label,
        expires_at=link.expires_at,
        revoked_at=link.revoked_at,
        created_at=link.created_at,
        is_active=link.revoked_at is None,
        share_url=_share_url(raw_token),
        raw_token=raw_token,
    )


@router.get("/patients/{patient_id}/share-links", response_model=list[ShareLinkResponse])
async def list_share_links(
    patient_id: uuid.UUID,
    patient: Patient = Depends(get_authorized_patient),
    db: AsyncSession = Depends(get_db),
) -> list[ShareLinkResponse]:
    from datetime import datetime, timezone
    links = await b7_service.list_share_links(db, patient.id)
    now = datetime.now(timezone.utc)
    return [
        ShareLinkResponse(
            id=lk.id,
            patient_id=lk.patient_id,
            label=lk.label,
            expires_at=lk.expires_at,
            revoked_at=lk.revoked_at,
            created_at=lk.created_at,
            is_active=lk.revoked_at is None and lk.expires_at > now,
        )
        for lk in links
    ]


@router.delete("/patients/{patient_id}/share-links/{link_id}", response_model=ShareLinkResponse)
async def revoke_share_link(
    patient_id: uuid.UUID,
    link_id: uuid.UUID,
    _: Patient = Depends(require_caregiver_owner),
    db: AsyncSession = Depends(get_db),
) -> ShareLinkResponse:
    link = await b7_service.revoke_share_link(db, patient_id, link_id)
    return ShareLinkResponse(
        id=link.id,
        patient_id=link.patient_id,
        label=link.label,
        expires_at=link.expires_at,
        revoked_at=link.revoked_at,
        created_at=link.created_at,
        is_active=False,
    )


@router.get("/share/{token}", response_model=PublicShareViewResponse)
async def public_share_view(token: str, db: AsyncSession = Depends(get_db)) -> PublicShareViewResponse:
    data = await b7_service.resolve_public_share_token(db, token)
    return PublicShareViewResponse(**data)


# ---------------------------------------------------------------------------
# 2. Location Ping
# ---------------------------------------------------------------------------

@router.post("/patients/{patient_id}/location-ping", response_model=LocationPingResponse, status_code=201)
async def request_location_ping(
    patient_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    patient: Patient = Depends(get_authorized_patient),
    db: AsyncSession = Depends(get_db),
) -> LocationPingResponse:
    ping = await b7_service.create_location_ping(db, patient_id=patient.id, caregiver=current_user)
    return LocationPingResponse(
        id=ping.id,
        patient_id=ping.patient_id,
        status=ping.status,
        created_at=ping.created_at,
        fulfilled_at=ping.fulfilled_at,
    )


# ---------------------------------------------------------------------------
# 3. Are-You-OK Check-Ins
# ---------------------------------------------------------------------------

@router.post("/patients/{patient_id}/check-ins", response_model=CheckInResponse, status_code=201)
async def create_checkin(
    patient_id: uuid.UUID,
    body: CheckInCreate,
    current_user: User = Depends(get_current_user),
    patient: Patient = Depends(get_authorized_patient),
    db: AsyncSession = Depends(get_db),
) -> CheckInResponse:
    checkin = await b7_service.create_checkin(
        db,
        patient_id=patient.id,
        caregiver=current_user,
        prompt_message=body.prompt_message,
        expires_in_minutes=body.expires_in_minutes,
    )
    return _checkin_resp(checkin)


@router.get("/patients/{patient_id}/check-ins", response_model=list[CheckInResponse])
async def list_checkins(
    patient_id: uuid.UUID,
    limit: int = Query(20, ge=1, le=100),
    patient: Patient = Depends(get_authorized_patient),
    db: AsyncSession = Depends(get_db),
) -> list[CheckInResponse]:
    return [_checkin_resp(c) for c in await b7_service.list_checkins(db, patient.id, limit=limit)]


def _checkin_resp(c: Any) -> CheckInResponse:
    return CheckInResponse(
        id=c.id,
        patient_id=c.patient_id,
        prompt_message=c.prompt_message,
        status=c.status,
        response_note=c.response_note,
        expires_at=c.expires_at,
        created_at=c.created_at,
        responded_at=c.responded_at,
    )


# ---------------------------------------------------------------------------
# 4. Lost-ID QR Card
# ---------------------------------------------------------------------------

@router.put("/patients/{patient_id}/id-card", response_model=IdCardResponse, status_code=200)
async def upsert_id_card(
    patient_id: uuid.UUID,
    body: IdCardUpsert,
    current_user: User = Depends(get_current_user),
    patient: Patient = Depends(require_caregiver_owner),
    db: AsyncSession = Depends(get_db),
) -> IdCardResponse:
    card, raw_token = await b7_service.upsert_patient_id_card(
        db,
        patient=patient,
        caregiver=current_user,
        public_display_name=body.public_display_name,
        ice_contact_name=body.ice_contact_name,
        ice_contact_phone=body.ice_contact_phone,
        helpful_notes=body.helpful_notes,
    )
    return _card_resp(card, raw_token)


@router.get("/patients/{patient_id}/id-card", response_model=IdCardResponse)
async def get_id_card(
    patient_id: uuid.UUID,
    patient: Patient = Depends(get_authorized_patient),
    db: AsyncSession = Depends(get_db),
) -> IdCardResponse:
    card = await b7_service.get_active_id_card(db, patient.id)
    if card is None:
        from fastapi import HTTPException, status as http_status
        raise HTTPException(status_code=http_status.HTTP_404_NOT_FOUND, detail="No active ID card.")
    return _card_resp(card)


@router.delete("/patients/{patient_id}/id-card")
async def revoke_id_card(
    patient_id: uuid.UUID,
    _: Patient = Depends(require_caregiver_owner),
    db: AsyncSession = Depends(get_db),
) -> dict:
    count = await b7_service.revoke_id_card(db, patient_id)
    return {"revoked": count}


def _card_resp(card: Any, raw_token: str | None = None) -> IdCardResponse:
    return IdCardResponse(
        id=card.id,
        patient_id=card.patient_id,
        public_display_name=card.public_display_name,
        ice_contact_name=card.ice_contact_name,
        ice_contact_phone=card.ice_contact_phone,
        helpful_notes=card.helpful_notes,
        is_active=card.is_active,
        created_at=card.created_at,
        card_url=_card_url(raw_token) if raw_token else None,
        raw_token=raw_token,
    )


@router.get("/id-card/{token}", response_model=PublicFoundCardResponse)
async def public_id_card_view(token: str, db: AsyncSession = Depends(get_db)) -> PublicFoundCardResponse:
    card = await b7_service.resolve_public_id_card(db, token)
    return PublicFoundCardResponse(
        public_display_name=card.public_display_name,
        ice_contact_name=card.ice_contact_name,
        ice_contact_phone=card.ice_contact_phone,
        helpful_notes=card.helpful_notes,
    )


@router.post("/id-card/{token}/found-report", status_code=201)
async def submit_found_report(
    token: str,
    body: FoundPersonReportCreate,
    db: AsyncSession = Depends(get_db),
) -> dict:
    alert = await b7_service.submit_finder_report(
        db,
        raw_token=token,
        finder_name=body.finder_name,
        finder_phone=body.finder_phone,
        message=body.message,
        latitude=body.latitude,
        longitude=body.longitude,
    )
    return {"submitted": True, "alert_id": str(alert.id)}


# ---------------------------------------------------------------------------
# 5. Appointments CRUD
# ---------------------------------------------------------------------------

@router.get("/patients/{patient_id}/appointments", response_model=list[AppointmentResponse])
async def list_appointments(
    patient_id: uuid.UUID,
    patient: Patient = Depends(get_authorized_patient),
    db: AsyncSession = Depends(get_db),
) -> list[AppointmentResponse]:
    return [_appt_resp(a) for a in await b7_service.list_appointments(db, patient.id)]


@router.post("/patients/{patient_id}/appointments", response_model=AppointmentResponse, status_code=201)
async def create_appointment(
    patient_id: uuid.UUID,
    body: AppointmentCreate,
    current_user: User = Depends(get_current_user),
    patient: Patient = Depends(get_authorized_patient),
    db: AsyncSession = Depends(get_db),
) -> AppointmentResponse:
    appt = await b7_service.create_appointment(db, patient_id=patient.id, user=current_user, payload=body)
    return _appt_resp(appt)


@router.patch("/patients/{patient_id}/appointments/{appt_id}", response_model=AppointmentResponse)
async def update_appointment(
    patient_id: uuid.UUID,
    appt_id: uuid.UUID,
    body: AppointmentUpdate,
    patient: Patient = Depends(get_authorized_patient),
    db: AsyncSession = Depends(get_db),
) -> AppointmentResponse:
    appt = await b7_service.update_appointment(db, patient_id=patient.id, appointment_id=appt_id, payload=body)
    return _appt_resp(appt)


@router.delete("/patients/{patient_id}/appointments/{appt_id}")
async def delete_appointment(
    patient_id: uuid.UUID,
    appt_id: uuid.UUID,
    patient: Patient = Depends(get_authorized_patient),
    db: AsyncSession = Depends(get_db),
) -> dict:
    await b7_service.delete_appointment(db, patient_id=patient.id, appointment_id=appt_id)
    return {"deleted": True}


def _appt_resp(a: Any) -> AppointmentResponse:
    return AppointmentResponse(
        id=a.id,
        patient_id=a.patient_id,
        title=a.title,
        location_name=a.location_name,
        scheduled_at=a.scheduled_at,
        remind_minutes_before=a.remind_minutes_before,
        notes=a.notes,
        status=a.status,
        reminder_sent_at=a.reminder_sent_at,
        created_at=a.created_at,
    )


# ---------------------------------------------------------------------------
# 6. Emergency Contacts CRUD
# ---------------------------------------------------------------------------

@router.get("/patients/{patient_id}/emergency-contacts", response_model=list[EmergencyContactResponse])
async def list_emergency_contacts(
    patient_id: uuid.UUID,
    patient: Patient = Depends(get_authorized_patient),
    db: AsyncSession = Depends(get_db),
) -> list[EmergencyContactResponse]:
    contacts = await b7_service.list_emergency_contacts(db, patient.id)
    return [EmergencyContactResponse.model_validate(c) for c in contacts]


@router.post("/patients/{patient_id}/emergency-contacts", response_model=EmergencyContactResponse, status_code=201)
async def create_emergency_contact(
    patient_id: uuid.UUID,
    body: EmergencyContactCreate,
    patient: Patient = Depends(get_authorized_patient),
    db: AsyncSession = Depends(get_db),
) -> EmergencyContactResponse:
    contact = await b7_service.create_emergency_contact(db, patient.id, body)
    return EmergencyContactResponse.model_validate(contact)


@router.patch("/patients/{patient_id}/emergency-contacts/{contact_id}", response_model=EmergencyContactResponse)
async def update_emergency_contact(
    patient_id: uuid.UUID,
    contact_id: uuid.UUID,
    body: EmergencyContactUpdate,
    patient: Patient = Depends(get_authorized_patient),
    db: AsyncSession = Depends(get_db),
) -> EmergencyContactResponse:
    contact = await b7_service.update_emergency_contact(db, patient.id, contact_id, body)
    return EmergencyContactResponse.model_validate(contact)


@router.delete("/patients/{patient_id}/emergency-contacts/{contact_id}")
async def delete_emergency_contact(
    patient_id: uuid.UUID,
    contact_id: uuid.UUID,
    patient: Patient = Depends(get_authorized_patient),
    db: AsyncSession = Depends(get_db),
) -> dict:
    await b7_service.delete_emergency_contact(db, patient.id, contact_id)
    return {"deleted": True}


# ---------------------------------------------------------------------------
# 7. Activity Timeline
# ---------------------------------------------------------------------------

@router.get("/patients/{patient_id}/timeline")
async def get_timeline(
    patient_id: uuid.UUID,
    limit: int = Query(50, ge=1, le=100),
    patient: Patient = Depends(get_authorized_patient),
    db: AsyncSession = Depends(get_db),
) -> list[dict]:
    return await b7_service.build_activity_timeline(db, patient.id, limit=limit)


# ---------------------------------------------------------------------------
# 8. Caregiver Collaboration / Invitations
# ---------------------------------------------------------------------------

@router.get("/patients/{patient_id}/caregivers", response_model=list[CaregiverMemberResponse])
async def list_caregivers(
    patient_id: uuid.UUID,
    patient: Patient = Depends(get_authorized_patient),
    db: AsyncSession = Depends(get_db),
) -> list[CaregiverMemberResponse]:
    members = await b7_service.list_caregiver_members(db, patient.id)
    return [CaregiverMemberResponse(**m) for m in members]


@router.post("/patients/{patient_id}/caregivers/invite", response_model=CaregiverInvitationResponse, status_code=201)
async def invite_caregiver(
    patient_id: uuid.UUID,
    body: CaregiverInviteCreate,
    current_user: User = Depends(get_current_user),
    patient: Patient = Depends(require_caregiver_owner),
    db: AsyncSession = Depends(get_db),
) -> CaregiverInvitationResponse:
    invite, raw_token = await b7_service.create_caregiver_invitation(
        db,
        patient_id=patient.id,
        inviter=current_user,
        invitee_email=body.invitee_email,
        role=body.role,
    )
    return CaregiverInvitationResponse(
        id=invite.id,
        patient_id=invite.patient_id,
        invitee_email=invite.invitee_email,
        role=invite.role,
        status=invite.status,
        expires_at=invite.expires_at,
        created_at=invite.created_at,
        invite_token=raw_token,
        invite_url=_invite_url(raw_token),
    )


@router.get("/patients/{patient_id}/caregivers/invitations", response_model=list[CaregiverInvitationResponse])
async def list_invitations(
    patient_id: uuid.UUID,
    patient: Patient = Depends(get_authorized_patient),
    db: AsyncSession = Depends(get_db),
) -> list[CaregiverInvitationResponse]:
    invites = await b7_service.list_caregiver_invitations(db, patient.id)
    return [
        CaregiverInvitationResponse(
            id=inv.id,
            patient_id=inv.patient_id,
            invitee_email=inv.invitee_email,
            role=inv.role,
            status=inv.status,
            expires_at=inv.expires_at,
            created_at=inv.created_at,
        )
        for inv in invites
    ]


@router.delete("/patients/{patient_id}/caregivers/invitations/{invite_id}")
async def revoke_invitation(
    patient_id: uuid.UUID,
    invite_id: uuid.UUID,
    _: Patient = Depends(require_caregiver_owner),
    db: AsyncSession = Depends(get_db),
) -> dict:
    await b7_service.revoke_caregiver_invitation(db, patient_id=patient_id, invite_id=invite_id)
    return {"revoked": True}


@router.delete("/patients/{patient_id}/caregivers/{user_id}")
async def remove_caregiver(
    patient_id: uuid.UUID,
    user_id: uuid.UUID,
    _: Patient = Depends(require_caregiver_owner),
    db: AsyncSession = Depends(get_db),
) -> dict:
    await b7_service.remove_caregiver_member(db, patient_id=patient_id, target_user_id=user_id)
    return {"removed": True}


@router.post("/caregiver-invitations/accept")
async def accept_invitation(
    body: AcceptInvitationRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    result = await b7_service.accept_caregiver_invitation(db, current_user=current_user, raw_token=body.token)
    return result


# ---------------------------------------------------------------------------
# 9. Patient Report / Summary
# ---------------------------------------------------------------------------

@router.get("/patients/{patient_id}/report")
async def get_patient_report(
    patient_id: uuid.UUID,
    days: int = Query(7, ge=1, le=90),
    patient: Patient = Depends(get_authorized_patient),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await b7_service.build_patient_report_summary(db, patient, days=days)
