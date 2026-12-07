import asyncio
from contextlib import asynccontextmanager
import logging
import uuid
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.admin import router as admin_router
from app.api.alerts import router as alerts_router
from app.api.app_config import router as app_config_router
from app.api.auth import router as auth_router
from app.api.demo import router as demo_router
from app.api.devices import router as devices_router
from sqlalchemy import text
from app.api.health import record_scheduler_heartbeat, router as health_router
from app.api.hospitals import router as hospitals_router
from app.api.internal import router as internal_router
from app.api.location_history import router as location_history_router
from app.api.medications import router as medications_router
from app.api.ml import router as ml_router
from app.api.notifications import router as notifications_router
from app.api.patient_portal import router as patient_portal_router
from app.api.patients import router as patients_router
from app.api.push_subscriptions import router as push_subscriptions_router
from app.api.risk import router as risk_router
from app.api.safe_zones import router as safe_zones_router
from app.api.tracking import router as tracking_router
from app.api.user_notifications import router as user_notifications_router
from app.core.config import settings
from app.api.sos import caregiver_router as sos_caregiver_router
from app.api.sos import patient_router as sos_patient_router
from app.api.stream import router as stream_router
from app.api.voice_messages import router as voice_messages_router
from app.api.b7_features import router as b7_features_router
from app.db.session import AsyncSessionLocal
from app.services import scheduler_service
from app.services.b7_service import run_b7_scheduler_tasks

logger = logging.getLogger("smartassist")


SCHEDULER_ADVISORY_LOCK_ID = 88421002


async def _scheduler_loop():
    """
    Background asyncio worker: acquires a Postgres advisory lock so exactly one
    worker/instance runs scheduled ticks across multi-worker deployments.
    """
    while True:
        try:
            async with AsyncSessionLocal() as db:
                acquired = (
                    await db.execute(
                        text("SELECT pg_try_advisory_lock(:lock_id)"),
                        {"lock_id": SCHEDULER_ADVISORY_LOCK_ID},
                    )
                ).scalar()
                if acquired:
                    try:
                        await scheduler_service.run_scheduler_tick(db)
                        await run_b7_scheduler_tasks(db)
                        record_scheduler_heartbeat()
                    finally:
                        await db.execute(
                            text("SELECT pg_advisory_unlock(:lock_id)"),
                            {"lock_id": SCHEDULER_ADVISORY_LOCK_ID},
                        )
        except asyncio.CancelledError:
            break
        except Exception as e:
            logger.warning("Scheduler tick error: %s", e)
        try:
            await asyncio.sleep(15)
        except asyncio.CancelledError:
            break


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Validate required settings fail-fast on startup
    settings.validate_startup()
    logger.info("SmartAssist API startup validation passed.")

    # Start background scheduler loop
    scheduler_task = asyncio.create_task(_scheduler_loop())
    try:
        yield
    finally:
        scheduler_task.cancel()
        try:
            await scheduler_task
        except asyncio.CancelledError:
            pass


app = FastAPI(title=settings.app_name, lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_allowed_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


MAX_REQUEST_BODY_BYTES = 5 * 1024 * 1024  # 5 MB


@app.middleware("http")
async def security_and_request_id_middleware(request: Request, call_next):
    req_id = request.headers.get("X-Request-ID") or str(uuid.uuid4())
    content_length = request.headers.get("content-length")
    if content_length:
        try:
            if int(content_length) > MAX_REQUEST_BODY_BYTES:
                return JSONResponse(status_code=413, content={"detail": "Request payload too large."})
        except ValueError:
            pass

    response = await call_next(request)
    response.headers["X-Request-ID"] = req_id
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    if settings.environment == "production":
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return response


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    req_id = str(uuid.uuid4())
    logger.exception("Unhandled server error [request_id=%s]: %s", req_id, exc)
    response = JSONResponse(
        status_code=500,
        content={"detail": "Internal server error", "request_id": req_id},
    )
    origin = request.headers.get("origin")
    if origin and (origin in settings.cors_allowed_origins or "*" in settings.cors_allowed_origins):
        response.headers["Access-Control-Allow-Origin"] = origin
        response.headers["Access-Control-Allow-Credentials"] = "true"
    return response


app.include_router(health_router)
app.include_router(admin_router)
app.include_router(app_config_router)
app.include_router(devices_router)
app.include_router(auth_router)
app.include_router(patient_portal_router)
app.include_router(patients_router)
app.include_router(medications_router)
app.include_router(tracking_router)
app.include_router(safe_zones_router)
app.include_router(location_history_router)
app.include_router(risk_router)
app.include_router(alerts_router)
app.include_router(notifications_router)
app.include_router(hospitals_router)
app.include_router(ml_router, prefix="/api/patients")
app.include_router(demo_router)
app.include_router(internal_router)
app.include_router(sos_caregiver_router)
app.include_router(sos_patient_router)
app.include_router(push_subscriptions_router)
app.include_router(stream_router)
app.include_router(user_notifications_router)
app.include_router(voice_messages_router)
app.include_router(b7_features_router)
