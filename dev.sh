#!/usr/bin/env bash
# Development only: backend with auto-reload plus the Vite dev server (hot module replacement).
set -euo pipefail
cd "$(dirname "$0")"
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMBA_NUM_THREADS=1
# shellcheck disable=SC1091
source .venv/bin/activate
PORT="${ELAS_PORT:-8765}"
(cd backend && ELAS_PORT="$PORT" uvicorn elas.app:create_app --factory --host 127.0.0.1 --port "$PORT" --reload --reload-dir elas) &
BACK=$!
trap 'kill $BACK 2>/dev/null' EXIT INT TERM
cd frontend
echo "Vite dev server: http://127.0.0.1:5173/ (state-changing calls need the session token; use the built app via start.sh for full use)"
ELAS_PORT="$PORT" npx vite --host 127.0.0.1
