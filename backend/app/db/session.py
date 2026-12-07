"""
Async SQLAlchemy engine and session factory.

This module only establishes reusable database plumbing. It defines
no application models and no business logic (that starts in Phase 3).
"""

from collections.abc import AsyncGenerator

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import settings

# NullPool: the configured DATABASE_URL points at Neon's pooled
# endpoint (hostname contains "-pooler"), which is already PgBouncer
# doing connection pooling in front of Postgres. Adding SQLAlchemy's
# own client-side pool on top of that would be a second, redundant
# pooling layer, and Neon's own guidance for asyncpg + the pooled
# endpoint is to disable client-side pooling entirely rather than
# stack the two.
engine = create_async_engine(
    settings.database_url,
    connect_args=settings.database_connect_args,
    poolclass=NullPool,
    echo=False,
)

AsyncSessionLocal = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """FastAPI dependency that yields a request-scoped async session."""
    async with AsyncSessionLocal() as session:
        yield session
