#!/usr/bin/env bash
set -euo pipefail

# Run Alembic migrations safely under a Postgres advisory lock
python -m app.scripts.run_migrations

PORT="${PORT:-8000}"
WORKERS="${WEB_CONCURRENCY:-2}"

exec uvicorn app.main:app \
  --host 0.0.0.0 \
  --port "${PORT}" \
  --workers "${WORKERS}" \
  --proxy-headers \
  --forwarded-allow-ips="*"
