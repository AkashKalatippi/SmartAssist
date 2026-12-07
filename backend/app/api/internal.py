"""
Internal endpoints for system maintenance and background scheduler.

Protected by SCHEDULER_SECRET (header X-Scheduler-Secret or query param secret).
"""

from fastapi import APIRouter, Depends, Header, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.db.session import get_db
from app.services import scheduler_service

router = APIRouter(prefix="/internal/scheduler", tags=["internal-scheduler"])


def verify_scheduler_secret(
    x_scheduler_secret: str | None = Header(default=None),
    secret: str | None = Query(default=None),
) -> None:
    provided = x_scheduler_secret or secret
    configured = settings.scheduler_secret

    # If secret is configured in env, require it to match
    if configured:
        if not provided or provided != configured:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid or missing scheduler secret.",
            )


@router.post("/tick")
async def trigger_scheduler_tick(
    _auth: None = Depends(verify_scheduler_secret),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Manually or externally trigger a scheduler tick."""
    return await scheduler_service.run_scheduler_tick(db)

