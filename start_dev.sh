#!/usr/bin/env bash
set -e
ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
echo "Starting SmartAssist Development Servers (Backend + Frontend)..."
"$ROOT_DIR/run_backend.sh" &
BACKEND_PID=$!
"$ROOT_DIR/run_frontend.sh" &
FRONTEND_PID=$!

trap "kill $BACKEND_PID $FRONTEND_PID 2>/dev/null" EXIT INT TERM
wait

