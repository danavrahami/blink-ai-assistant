#!/usr/bin/env bash
# Start the API (port 8000) and the web app (port 5173). Ctrl+C stops both.
# The web app listens on this machine only; BLINKY_LAN=1 ./start.sh opens it to the local network (e.g. a real phone).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
HEALTH=http://127.0.0.1:8000/api/health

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
if curl -sf "$HEALTH" >/dev/null 2>&1; then
  echo "An API is already running on port 8000 (another ./start.sh?). Stop it first." >&2
  exit 1
fi

# Stop only what this script started, with their child processes; never the caller's process group.
api_pid=""
web_pid=""
kill_tree() {
  local child
  for child in $(pgrep -P "$1" 2>/dev/null); do kill_tree "$child"; done
  kill "$1" 2>/dev/null || true
}
cleanup() {
  trap - EXIT INT TERM
  for pid in $api_pid $web_pid; do kill_tree "$pid"; done
}
trap cleanup EXIT INT TERM

# --reload restarts the API when a backend .py file is saved (the web app reloads on its own).
(cd "$ROOT/backend" && exec .venv/bin/uvicorn app:app --port 8000 --log-level warning \
  --reload --reload-dir . --reload-exclude '.venv/*') &
api_pid=$!
(cd "$ROOT/frontend" && exec npm run dev -- ${BLINKY_LAN:+--host}) &
web_pid=$!

# Fail loudly if the API doesn't come up (port taken, import error), instead of a chat that can't connect.
for _ in $(seq 1 60); do
  curl -sf "$HEALTH" >/dev/null 2>&1 && break
  kill -0 "$api_pid" 2>/dev/null || break  # the API process already exited
  sleep 0.5
done
if ! curl -sf "$HEALTH" >/dev/null 2>&1; then
  echo "The API did not start on port 8000; see the error above." >&2
  exit 1
fi

echo
echo "  Blinky is running:   http://localhost:5173"
echo "  Developer mode:      http://localhost:5173/?dev=1"
echo
wait
