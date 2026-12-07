#!/usr/bin/env bash
set -e
ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$ROOT_DIR/backend"
if [ -f "$ROOT_DIR/backend/venv/bin/activate" ]; then
    source "$ROOT_DIR/backend/venv/bin/activate"
elif [ -f "$ROOT_DIR/venv/bin/activate" ]; then
    source "$ROOT_DIR/venv/bin/activate"
fi
echo "========================================================"
echo " SmartAssist Backend API Server"
echo "========================================================"
python -c "import socket; ip = socket.gethostbyname(socket.gethostname()); print('  Localhost: http://127.0.0.1:8000\n  Android Emulator: http://10.0.2.2:8000\n  Physical Phone (Same Wi-Fi): http://' + ip + ':8000')"
echo "========================================================"
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload --env-file .env

