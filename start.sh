#!/usr/bin/env bash
# Start backend and frontend together for local development.
# Usage: ./start.sh            (backend on 8000)
#        BACKEND_PORT=8010 ./start.sh   (if port 8000 is already in use)
#
# The backend runs with --reload, so code changes are picked up without a
# restart. A server left over from an earlier ./start.sh is stopped first;
# any other program on the ports is reported instead of being used by mistake.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
PORT="${BACKEND_PORT:-8000}"
FRONTEND_PORT="${FRONTEND_PORT:-5173}"

if [ ! -x "$ROOT/backend/.venv/bin/python" ]; then
  echo "Backend virtualenv missing. Run the installation steps in README.md first." >&2; exit 1
fi
if [ ! -d "$ROOT/frontend/node_modules" ]; then
  echo "Frontend dependencies missing. Run 'npm install' in frontend/ first." >&2; exit 1
fi

# PIDs listening on a TCP port (empty if none, or if lsof is unavailable).
port_pids() {
  command -v lsof >/dev/null 2>&1 || return 0
  lsof -nP -t -iTCP:"$1" -sTCP:LISTEN 2>/dev/null || true
}

port_in_use() {
  [ -n "$(port_pids "$1")" ] && return 0
  # Fallback without lsof: try to connect.
  (exec 3<>"/dev/tcp/127.0.0.1/$1") 2>/dev/null
}

# Free a port if it is held by this project's own server (pattern), else stop.
free_port() {
  local port="$1" pattern="$2" name="$3" pid cmd
  port_in_use "$port" || return 0
  for pid in $(port_pids "$port"); do
    # Case-insensitive: macOS paths may be spelled Projects or projects.
    cmd="$(ps -o command= -p "$pid" 2>/dev/null | tr '[:upper:]' '[:lower:]' || true)"
    if [[ "$cmd" == *"$(echo "$pattern" | tr '[:upper:]' '[:lower:]')"* ]]; then
      echo "Stopping an earlier $name on port $port (PID $pid)."
      kill "$pid" 2>/dev/null || true
    fi
  done
  for _ in $(seq 1 20); do
    port_in_use "$port" || return 0
    sleep 0.25
  done
  echo "Port $port is already in use by another program:" >&2
  for pid in $(port_pids "$port"); do
    echo "  PID $pid: $(ps -o command= -p "$pid" 2>/dev/null || echo unknown)" >&2
  done
  if [ "$name" = "backend" ]; then
    echo "Stop it, or choose another port: BACKEND_PORT=8010 ./start.sh" >&2
  else
    echo "Stop it, then run ./start.sh again." >&2
  fi
  exit 1
}

free_port "$PORT" "uvicorn app.main:app" "backend"
free_port "$FRONTEND_PORT" "$ROOT/frontend/node_modules" "frontend"

cd "$ROOT/backend"
.venv/bin/python -m uvicorn app.main:app --host 127.0.0.1 --port "$PORT" --reload --reload-dir app &
BACKEND_PID=$!
# Stop the backend (uvicorn's reloader also stops its worker) on exit or Ctrl+C.
cleanup() {
  trap - EXIT INT TERM
  kill "$BACKEND_PID" 2>/dev/null || true
  wait "$BACKEND_PID" 2>/dev/null || true
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

cd "$ROOT/frontend"
echo "Backend:  http://127.0.0.1:$PORT  (API docs: http://127.0.0.1:$PORT/docs)"
echo "Frontend: http://127.0.0.1:$FRONTEND_PORT"
BACKEND_URL="http://127.0.0.1:$PORT" npx vite --host 127.0.0.1 --port "$FRONTEND_PORT" --strictPort
