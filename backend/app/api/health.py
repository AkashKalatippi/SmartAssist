import logging
from datetime import datetime, timezone
from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.db.session import get_db

logger = logging.getLogger("smartassist.health")
router = APIRouter()

_scheduler_last_heartbeat: datetime | None = None


def record_scheduler_heartbeat() -> None:
    global _scheduler_last_heartbeat
    _scheduler_last_heartbeat = datetime.now(timezone.utc)


def get_scheduler_heartbeat() -> str | None:
    return _scheduler_last_heartbeat.isoformat() if _scheduler_last_heartbeat else None


@router.get("/health")
def health_check():
    """Basic liveness check. No auth, no dependencies on DB/services."""
    return {"status": "ok", "version": settings.app_version}


@router.get("/health/ready")
async def readiness_check(db: AsyncSession = Depends(get_db)):
    """Readiness probe. Verifies database connectivity and reports scheduler heartbeat + version."""
    try:
        result = await db.execute(text("SELECT 1"))
        val = result.scalar()
        if val == 1:
            return {
                "status": "ready",
                "database": "connected",
                "scheduler_last_tick": get_scheduler_heartbeat(),
                "version": settings.app_version,
            }
        return JSONResponse(
            status_code=503,
            content={"status": "degraded", "database": "unexpected_result", "detail": "Database check failed"},
        )
    except Exception as exc:
        logger.error("Readiness DB check failed: %s", exc)
        return JSONResponse(
            status_code=503,
            content={"status": "degraded", "database": "unavailable", "detail": "Database check failed"},
        )
