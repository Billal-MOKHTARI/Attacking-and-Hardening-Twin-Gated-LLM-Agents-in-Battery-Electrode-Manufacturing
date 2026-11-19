#!/usr/bin/env bash
# Start an isolated backend for the end-to-end test: temporary data directory, own port, the shipped
# calibration and the verified models linked from the main installation (read only).
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
PORT="${ELAS_E2E_PORT:-8767}"
DATA="${ELAS_E2E_DATA:-$(mktemp -d -t elas-e2e-XXXXXX)}"
mkdir -p "$DATA/external" "$DATA/models"
for f in calibration.json datasets_status.json; do
  [ -f "$ROOT/data/external/$f" ] && cp "$ROOT/data/external/$f" "$DATA/external/$f"
done
for m in deberta-v3-base-prompt-injection-v2 all-MiniLM-L6-v2; do
  [ -d "$ROOT/data/models/$m" ] && ln -sfn "$ROOT/data/models/$m" "$DATA/models/$m"
done
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMBA_NUM_THREADS=1
cd "$ROOT/backend"
ELAS_PORT="$PORT" ELAS_DATA_DIR="$DATA" exec "$ROOT/.venv/bin/python" -m elas
