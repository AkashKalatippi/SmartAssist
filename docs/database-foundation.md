# Database Foundation

## Stack

- **Database hosting:** Neon PostgreSQL (managed, serverless Postgres).
- **ORM / database layer:** SQLAlchemy 2.x, used in async mode.
- **PostgreSQL driver:** asyncpg, via the `postgresql+asyncpg` SQLAlchemy dialect.
- **Migrations:** Alembic, configured for async engines.

## Configuration

- The database connection string is provided entirely through the
  `DATABASE_URL` environment variable — it is never hard-coded in
  source code, `alembic.ini`, or committed configuration files.
- The real value lives only in `backend/.env`, which is git-ignored.
- `backend/.env.example` documents the expected shape of the value
  (a standard Neon `postgresql://` connection string) with a
  placeholder, so a new contributor knows what to fill in without
  ever seeing a real credential.
- `backend/app/core/config.py` is the single place that reads
  `DATABASE_URL` and normalizes it for the async driver:
  - Neon issues connection strings with the plain `postgresql://`
    scheme and libpq-style query parameters (`sslmode`,
    `channel_binding`). These parameters are not understood by
    asyncpg, so `config.py` rewrites the scheme to
    `postgresql+asyncpg://` and strips those two query parameters.
  - SSL is instead enforced via engine `connect_args` (`ssl: True`),
    since asyncpg expects SSL as a connect-time option rather than a
    URL parameter.
  - `connect_args` also sets `statement_cache_size: 0`. Neon's pooled
    connection endpoint (hostname containing `-pooler`) runs
    PgBouncer in transaction-pooling mode, which does not reliably
    support asyncpg's client-side prepared statement cache; disabling
    it avoids intermittent "prepared statement does not exist"
    errors.
- Nothing else in the application should read `DATABASE_URL` or
  construct a connection string directly — always go through
  `app.core.config.settings`.

## Application database access

- `backend/app/db/base.py` defines the shared SQLAlchemy
  `DeclarativeBase` that all ORM models inherit from.
- `backend/app/db/mixins.py` provides two small reusable mixins:
  `UUIDPrimaryKeyMixin` (see "Primary key strategy" in
  `docs/database-schema.md`) and `TimestampMixin` (`created_at`/
  `updated_at` for tables that represent current, editable state).
- `backend/app/db/session.py` creates the async engine and an async
  session factory, and exposes a `get_db()` FastAPI dependency that
  yields a request-scoped `AsyncSession`.
- The engine uses `poolclass=NullPool` (SQLAlchemy performs no
  client-side connection pooling of its own). `DATABASE_URL` points at
  Neon's pooled endpoint (hostname contains `-pooler`), which is
  already PgBouncer pooling connections in front of Postgres; adding
  SQLAlchemy's own pool on top would be a second, redundant pooling
  layer and caused real connection/event-loop lifecycle issues in
  testing. Disabling client-side pooling when using Neon's pooled
  endpoint is Neon's own recommended configuration for this setup.
- Application models live under `backend/app/models/` — see
  `docs/database-schema.md` for the full schema.

## Migrations (Alembic)

- Alembic is initialized under `backend/alembic/`.
- `alembic.ini` intentionally has no `sqlalchemy.url` value —
  `alembic/env.py` sets it at runtime from `settings.database_url`,
  so Alembic always uses the exact same connection configuration as
  the running application (no duplicated/hard-coded connection
  string).
- `alembic/env.py` runs migrations through an async engine
  (`async_engine_from_config` + `connection.run_sync(...)`), matching
  the app's async driver rather than introducing a second,
  synchronous database driver just for migrations.
- `target_metadata` points at `Base.metadata`. `alembic/env.py`
  imports `app.models` (not just `app.db.base`) specifically so every
  model registers on that metadata before Alembic reads it —
  Alembic never imports the FastAPI app, so without this explicit
  import `target_metadata` would be empty regardless of how many
  models exist.
- The first real migration (`3bc0caa42c67_create_initial_application_schema.py`)
  creates all nine application tables — see `docs/database-schema.md`.

## Verifying connectivity

- `tests/integration/test_database.py` runs a real `SELECT 1` against
  the configured Neon database through the async engine. It requires
  `DATABASE_URL` to be genuinely configured and fails clearly
  (with an assertion message) rather than silently skipping or faking
  success if it is missing.
- `tests/integration/test_schema.py` verifies the migrated schema
  itself: all nine tables exist, the `patient_caregivers` unique
  constraint exists, and a duplicate caregiver-patient assignment is
  actually rejected by the database. Any rows it writes are rolled
  back, never committed.

## Architecture rule

React never talks to PostgreSQL directly. All access flows:

```
React → FastAPI → SQLAlchemy → asyncpg → Neon PostgreSQL
```

## Schema

The application schema (`users`, `patients`, `patient_caregivers`,
`emergency_contacts`, `locations`, `safe_zones`, `alerts`,
`ml_results`, `notification_logs`) is documented in
`docs/database-schema.md`, added in Phase 3.
