#!/usr/bin/env bash
# Start the API (port 8000) and the web app (port 5173). Ctrl+C stops both.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"

if [ ! -x "$ROOT/backend/.venv/bin/uvicorn" ]; then
  echo "Backend not installed. See README: create backend/.venv and install requirements." >&2
  exit 1
fi
if [ ! -d "$ROOT/frontend/node_modules" ]; then
  echo "Frontend not installed. Run: (cd frontend && npm install)" >&2
  exit 1
fi
if ! grep -q '^OPENAI_API_KEY=.\+' "$ROOT/backend/.env" 2>/dev/null; then
  echo "Missing OPENAI_API_KEY in backend/.env (copy backend/.env.example)." >&2
  exit 1
fi

cleanup() { kill 0 2>/dev/null || true; }
trap cleanup EXIT INT TERM

# --reload restarts the API when a backend .py file is saved (the web app reloads on its own).
(cd "$ROOT/backend" && .venv/bin/uvicorn app:app --port 8000 --log-level warning \
  --reload --reload-dir . --reload-exclude '.venv/*') &
(cd "$ROOT/frontend" && npm run dev -- --host) &

echo
echo "  Blinky is starting:  http://localhost:5173"
echo "  Developer mode:      http://localhost:5173/?dev=1"
echo
wait
