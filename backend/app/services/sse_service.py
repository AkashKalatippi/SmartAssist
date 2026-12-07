"""
Real-time SSE event stream hub and short-lived single-use stream tickets.
Never uses long-lived JWT access tokens in SSE URL query strings.
"""

from __future__ import annotations

import asyncio
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import json
import secrets
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.patient import Patient
from app.models.patient_caregiver import PatientCaregiver

STREAM_TICKET_TTL_SECONDS = 60
MAX_TICKETS = 5000
MAX_QUEUE_SIZE = 100


@dataclass
class _TicketRecord:
    user_id: uuid.UUID
    role: str
    expires_at: datetime


_tickets: dict[str, _TicketRecord] = {}
_subscribers: dict[uuid.UUID, set[asyncio.Queue[dict]]] = defaultdict(set)


def _prune_expired_tickets(now: datetime | None = None) -> None:
    ref = now or datetime.now(timezone.utc)
    expired = [tok for tok, rec in _tickets.items() if rec.expires_at <= ref]
    for tok in expired:
        _tickets.pop(tok, None)


def issue_stream_ticket(user_id: uuid.UUID, role: str) -> tuple[str, int]:
    """Mints a single-use, 60-second opaque stream ticket scoped to the caller."""
    now = datetime.now(timezone.utc)
    _prune_expired_tickets(now)
    if len(_tickets) >= MAX_TICKETS:
        # Evict oldest 10% under extreme bursts
        for k in list(_tickets.keys())[: max(1, MAX_TICKETS // 10)]:
            _tickets.pop(k, None)

    ticket = secrets.token_urlsafe(32)
    _tickets[ticket] = _TicketRecord(
        user_id=user_id,
        role=role,
        expires_at=now + timedelta(seconds=STREAM_TICKET_TTL_SECONDS),
    )
    return ticket, STREAM_TICKET_TTL_SECONDS


def consume_stream_ticket(ticket: str) -> tuple[uuid.UUID, str] | None:
    """Validates and consumes a single-use stream ticket."""
    if not ticket:
        return None
    now = datetime.now(timezone.utc)
    _prune_expired_tickets(now)
    rec = _tickets.pop(ticket, None)
    if rec is None or rec.expires_at <= now:
        return None
    return rec.user_id, rec.role


def subscribe(user_id: uuid.UUID) -> asyncio.Queue[dict]:
    q: asyncio.Queue[dict] = asyncio.Queue(maxsize=MAX_QUEUE_SIZE)
    _subscribers[user_id].add(q)
    return q


def unsubscribe(user_id: uuid.UUID, queue: asyncio.Queue[dict]) -> None:
    qs = _subscribers.get(user_id)
    if not qs:
        return
    qs.discard(queue)
    if not qs:
        _subscribers.pop(user_id, None)


def publish_to_users(
    user_ids: list[uuid.UUID] | set[uuid.UUID],
    event_type: str,
    payload: dict,
) -> None:
    """Pushes an SSE event frame to active queues for all given user IDs."""
    frame = {
        "event": event_type,
        "data": {
            "type": event_type,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            **payload,
        },
    }
    for uid in user_ids:
        for q in list(_subscribers.get(uid, ())):
            try:
                if q.full():
                    q.get_nowait()
                q.put_nowait(frame)
            except (asyncio.QueueFull, asyncio.QueueEmpty):
                continue


async def publish_patient_event(
    db: AsyncSession,
    patient_id: uuid.UUID,
    event_type: str,
    payload: dict,
    *,
    include_patient: bool = True,
) -> None:
    """Resolves active assigned caregivers (+ patient user) and fans out SSE frame."""
    cg_res = await db.execute(
        select(PatientCaregiver.user_id).where(
            PatientCaregiver.patient_id == patient_id,
            PatientCaregiver.is_active.is_(True),
        )
    )
    target_ids = {row[0] for row in cg_res.all() if row[0]}

    if include_patient:
        pt_res = await db.execute(select(Patient.user_id).where(Patient.id == patient_id))
        pt_user_id = pt_res.scalar_one_or_none()
        if pt_user_id:
            target_ids.add(pt_user_id)

    if target_ids:
        publish_to_users(target_ids, event_type, {"patient_id": str(patient_id), **payload})


def format_sse_frame(event_name: str, data: dict) -> str:
    return f"event: {event_name}\ndata: {json.dumps(data, default=str)}\n\n"
