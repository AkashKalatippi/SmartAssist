"""
Safe migration runner for multi-instance cloud deployments.
Acquires a PostgreSQL advisory lock before executing `alembic upgrade head`
so concurrent container startups do not race on DDL.
"""

from __future__ import annotations

import asyncio
import subprocess
import sys

from sqlalchemy import text
from app.db.session import AsyncSessionLocal

MIGRATION_ADVISORY_LOCK_ID = 88421001


async def run_locked_migrations() -> int:
    async with AsyncSessionLocal() as db:
        await db.execute(text("SELECT pg_advisory_lock(:lock_id)"), {"lock_id": MIGRATION_ADVISORY_LOCK_ID})
        try:
            proc = subprocess.run(
                [sys.executable, "-m", "alembic", "upgrade", "head"],
                check=False,
            )
            return proc.returncode
        finally:
            await db.execute(text("SELECT pg_advisory_unlock(:lock_id)"), {"lock_id": MIGRATION_ADVISORY_LOCK_ID})


if __name__ == "__main__":
    raise SystemExit(asyncio.run(run_locked_migrations()))
