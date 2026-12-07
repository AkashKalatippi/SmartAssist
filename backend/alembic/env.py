import asyncio
import sys
from pathlib import Path
from logging.config import fileConfig

_BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(_BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(_BACKEND_DIR))

from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import async_engine_from_config

from alembic import context

import os

from app.core.config import _to_async_sqlalchemy_url, settings
from app.db.base import Base

# Importing app.models registers every model class on Base.metadata.
# Required here (not just in app/main.py) because Alembic never
# imports the FastAPI app — without this import, target_metadata
# below would be empty and autogenerate would see no tables at all.
import app.models  # noqa: F401

# this is the Alembic Config object, which provides
# access to the values within the .ini file in use.
config = context.config

# Interpret the config file for Python logging.
# This line sets up loggers basically.
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# Metadata target for 'autogenerate' support — now contains every
# model registered via the app.models import above.
target_metadata = Base.metadata

# Prefer DIRECT_DATABASE_URL for migrations when provided (Neon direct endpoint),
# falling back to settings.database_url.
_raw_direct = os.getenv("DIRECT_DATABASE_URL", "").strip()
_alembic_url = _to_async_sqlalchemy_url(_raw_direct) if _raw_direct else settings.database_url
_alembic_connect_args = settings.database_connect_args
config.set_main_option("sqlalchemy.url", _alembic_url)


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode.

    This configures the context with just a URL
    and not an Engine, though an Engine is acceptable
    here as well.  By skipping the Engine creation
    we don't even need a DBAPI to be available.

    Calls to context.execute() here emit the given string to the
    script output.

    """
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=target_metadata)

    with context.begin_transaction():
        context.run_migrations()


async def run_migrations_online() -> None:
    """Run migrations in 'online' mode using an async engine.

    The application uses an async driver (asyncpg), so migrations
    run through the same async engine machinery via run_sync rather
    than a separate synchronous driver/engine.
    """
    connectable = async_engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
        connect_args=_alembic_connect_args,
    )

    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)

    await connectable.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    asyncio.run(run_migrations_online())
