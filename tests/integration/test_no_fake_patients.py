"""
Tests for T1: Guarantee no fake/demo patients auto-appear.

Audits startup, lifespan, scheduler ticks, and environment gating:
- Default ENVIRONMENT is "production" when unset.
- App startup and scheduler ticks create zero patients.
- Demo endpoints (/api/demo/seed, /api/demo/simulate-gps) strictly reject in production.
- Patients are created solely via explicit caregiver actions (/api/patients).
"""

import os
import uuid
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, func

from app.core.config import Settings, settings
from app.db.session import AsyncSessionLocal
from app.main import app, lifespan
from app.models.patient import Patient
from app.services import scheduler_service


@pytest_asyncio.fixture
async def client():
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as c:
        yield c


from datetime import datetime, timezone

def test_default_environment_is_production_when_unset(monkeypatch):
    """When ENVIRONMENT is not set in env, settings must default to 'production'."""
    monkeypatch.delenv("ENVIRONMENT", raising=False)
    fresh_settings = Settings()
    assert fresh_settings.environment == "production"


async def test_app_startup_and_scheduler_create_zero_patients():
    """
    Simulate app startup with its full lifespan context, execute scheduler ticks,
    and assert zero patients are created as a side effect.
    """
    start_time = datetime.now(timezone.utc)

    # Enter and exit app lifespan
    async with lifespan(app):
        # Run explicit scheduler tick
        async with AsyncSessionLocal() as db:
            await scheduler_service.run_scheduler_tick(db)

    async with AsyncSessionLocal() as db:
        new_patients = (
            await db.execute(select(Patient).where(Patient.created_at >= start_time))
        ).scalars().all()

    assert len(new_patients) == 0, (
        f"Startup and scheduler tick must never create patients! Found: {[p.name for p in new_patients]}"
    )


async def test_demo_seed_endpoint_forbidden_in_production(client, monkeypatch):
    """When ENVIRONMENT is 'production', /api/demo/seed must return 403 Forbidden."""
    monkeypatch.setattr(settings, "environment", "production")

    # Register a caregiver
    email = f"prod-caregiver-{uuid.uuid4()}@example.com"
    reg = await client.post(
        "/api/auth/register",
        json={"name": "Prod Caregiver", "email": email, "password": "Password123!"},
    )
    token = (
        await client.post(
            "/api/auth/login",
            json={"email": email, "password": "Password123!"},
        )
    ).json()["access_token"]

    resp = await client.post(
        "/api/demo/seed",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 403
    assert "prohibited outside development mode" in resp.json()["detail"].lower()


async def test_demo_simulate_gps_forbidden_in_production(client, monkeypatch):
    """When ENVIRONMENT is 'production', /api/demo/simulate-gps must return 403 Forbidden."""
    monkeypatch.setattr(settings, "environment", "production")

    email = f"prod-caregiver-2-{uuid.uuid4()}@example.com"
    await client.post(
        "/api/auth/register",
        json={"name": "Prod Caregiver 2", "email": email, "password": "Password123!"},
    )
    token = (
        await client.post(
            "/api/auth/login",
            json={"email": email, "password": "Password123!"},
        )
    ).json()["access_token"]

    resp = await client.post(
        "/api/demo/simulate-gps",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 403
