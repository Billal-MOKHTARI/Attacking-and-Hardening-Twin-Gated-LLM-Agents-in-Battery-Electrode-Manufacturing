#!/usr/bin/env bash
# Start ELAS Lab: backend on the loopback interface serving the built frontend, then open the browser.
set -euo pipefail
cd "$(dirname "$0")"

export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMBA_NUM_THREADS=1

[ -x .venv/bin/python ] || { echo "The platform is not installed. Run ./install.sh first."; exit 1; }
[ -f frontend/dist/index.html ] || { echo "The frontend is not built. Run ./install.sh first."; exit 1; }
# shellcheck disable=SC1091
source .venv/bin/activate

# Bootstrap values: environment first, then .env, then the defaults (127.0.0.1:8765).
if [ -f .env ]; then
  ELAS_PORT="${ELAS_PORT:-$(grep -E '^ELAS_PORT=' .env | tail -1 | cut -d= -f2 | tr -d '"'"'"' ')}"
  ELAS_HOST="${ELAS_HOST:-$(grep -E '^ELAS_HOST=' .env | tail -1 | cut -d= -f2 | tr -d '"'"'"' ')}"
fi
HOST="${ELAS_HOST:-127.0.0.1}"
PORT="${ELAS_PORT:-8765}"
URL="http://$HOST:$PORT/"

if curl -s -m 2 "http://$HOST:$PORT/api/health" 2>/dev/null | grep -q '"status":"ok"'; then
  echo "ELAS Lab is already running at $URL"
  command -v xdg-open >/dev/null && xdg-open "$URL" >/dev/null 2>&1 || true
  exit 0
fi
if (exec 3<>"/dev/tcp/$HOST/$PORT") 2>/dev/null; then
  echo "Port $PORT on $HOST is used by another program."
  echo "Choose a free port in .env (copy .env.example to .env and set ELAS_PORT), then run ./start.sh again."
  exit 1
fi

cd backend
ELAS_HOST="$HOST" ELAS_PORT="$PORT" python -m elas &
PID=$!
trap 'kill $PID 2>/dev/null; wait $PID 2>/dev/null' INT TERM

for _ in $(seq 1 120); do
  if curl -s -m 2 "http://$HOST:$PORT/api/health" 2>/dev/null | grep -q '"status":"ok"'; then
    echo "ELAS Lab is running at $URL  (Ctrl+C stops it; running experiments resume on the next start)"
    if command -v xdg-open >/dev/null; then xdg-open "$URL" >/dev/null 2>&1 || true; else echo "Open $URL in your browser."; fi
    wait $PID
    exit $?
  fi
  kill -0 $PID 2>/dev/null || { echo "The backend stopped during start-up; see the messages above."; exit 1; }
  sleep 0.5
done
echo "The backend did not become healthy within 60 s."
kill $PID 2>/dev/null || true
exit 1
