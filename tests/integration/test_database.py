"""
Verifies the FastAPI backend can actually reach the configured Neon
PostgreSQL database. This test requires a real DATABASE_URL in
backend/.env — it does not mock the database or fake success, and
fails clearly if the database is not configured/reachable.
"""

import pytest
from sqlalchemy import text

from app.core.config import settings
from app.db.session import engine


async def test_database_connection_executes_select_1():
    assert settings.is_database_configured, (
        "DATABASE_URL is not set in backend/.env. This test requires a "
        "real Neon connection string; copy backend/.env.example to "
        "backend/.env and configure it before running this test."
    )

    async with engine.connect() as conn:
        result = await conn.execute(text("SELECT 1"))
        assert result.scalar() == 1
