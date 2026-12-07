"""
SSE Stream Router: issues short-lived single-use tickets over authenticated POST,
and opens Server-Sent Event streams over GET ?ticket=... without ever exposing JWTs in URLs.
"""

from __future__ import annotations

import asyncio
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel

from app.api.deps import get_current_user
from app.models.user import User
from app.services import sse_service

router = APIRouter(prefix="/api/stream", tags=["stream"])


class StreamTicketResponse(BaseModel):
    ticket: str
    expires_in_seconds: int


@router.post("/ticket", response_model=StreamTicketResponse)
async def create_stream_ticket(
    current_user: User = Depends(get_current_user),
) -> StreamTicketResponse:
    ticket, ttl = sse_service.issue_stream_ticket(current_user.id, current_user.role.value)
    return StreamTicketResponse(ticket=ticket, expires_in_seconds=ttl)


@router.get("/events")
async def stream_events(
    request: Request,
    ticket: str = Query(..., min_length=8),
) -> StreamingResponse:
    resolved = sse_service.consume_stream_ticket(ticket)
    if resolved is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired stream ticket.",
        )

    user_id, role = resolved
    queue = sse_service.subscribe(user_id)

    async def event_generator():
        try:
            yield sse_service.format_sse_frame(
                "connected",
                {
                    "type": "connected",
                    "role": role,
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                },
            )
            last_keepalive = 0.0
            while True:
                if await request.is_disconnected():
                    break
                try:
                    frame = await asyncio.wait_for(queue.get(), timeout=1.0)
                    yield sse_service.format_sse_frame(frame["event"], frame["data"])
                    last_keepalive = 0.0
                except asyncio.TimeoutError:
                    last_keepalive += 1.0
                    if last_keepalive >= 15.0:
                        last_keepalive = 0.0
                        yield ": keepalive\n\n"
        except asyncio.CancelledError:
            pass
        finally:
            sse_service.unsubscribe(user_id, queue)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
