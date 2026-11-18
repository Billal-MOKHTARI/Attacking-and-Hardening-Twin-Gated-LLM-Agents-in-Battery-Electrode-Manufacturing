#!/usr/bin/env bash
# ELAS Lab installation (idempotent). The only other terminal command is ./start.sh.
set -euo pipefail
cd "$(dirname "$0")"
ROOT="$(pwd)"

# Keep native thread pools small: some machines enforce a low per-user process and thread limit.
export OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 NUMBA_NUM_THREADS=1
export RAYON_NUM_THREADS=2 UV_THREADPOOL_SIZE=2 GOMAXPROCS=2

ok()   { printf '  \033[32m✓\033[0m %s\n' "$*"; }
warn() { printf '  \033[33m▲\033[0m %s\n' "$*"; }
fail() { printf '  \033[31m✕\033[0m %s\n' "$*"; exit 1; }
step() { printf '\n\033[1m%s\033[0m\n' "$*"; }

step "1/7 Prerequisites"
command -v python3 >/dev/null || fail "python3 not found (Python 3.11 or newer is required)"
PYV=$(python3 -c 'import sys; print("%d.%d" % sys.version_info[:2])')
python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)' || fail "Python $PYV found; 3.11 or newer is required"
ok "Python $PYV"
command -v node >/dev/null || fail "node not found (Node.js 20 or newer is required)"
NODEV=$(node -p 'process.versions.node')
node -e 'process.exit(Number(process.versions.node.split(".")[0]) >= 20 ? 0 : 1)' || fail "Node.js $NODEV found; 20 or newer is required"
ok "Node.js $NODEV"
command -v npm >/dev/null || fail "npm not found"
ok "npm $(npm -v)"
if command -v claude >/dev/null; then
  ok "Claude Code CLI found ($(claude --version 2>/dev/null | head -1)); log in with 'claude auth login' if you have not yet"
else
  warn "Claude Code CLI not found. Install it to run experiments with Claude; the GUI explains how (Models)."
fi

step "2/7 Python environment"
if [ ! -x .venv/bin/python ]; then
  python3 -m venv .venv
  ok "created .venv"
else
  ok ".venv exists"
fi
# shellcheck disable=SC1091
source .venv/bin/activate
pip install --disable-pip-version-check -q -r requirements.txt
ok "requirements installed"
pip freeze --disable-pip-version-check > requirements.lock
ok "requirements.lock written ($(wc -l < requirements.lock) packages)"

step "3/7 Frontend"
(cd frontend && npm ci --no-audit --no-fund --loglevel=error && npm run build --silent)
[ -f frontend/dist/index.html ] || fail "frontend build failed"
ok "frontend built (frontend/dist)"

step "4/7 Database"
(cd backend && python -m elas.setup_tasks init) || fail "database initialisation failed"
ok "database initialised"

step "5/7 Public calibration datasets"
if (cd backend && python -m elas.setup_tasks datasets); then
  ok "datasets downloaded, verified and used for the simulator calibration"
else
  warn "a dataset could not be downloaded; retry later from Settings, Calibration (the platform records the gap)"
fi

step "6/7 Prompt-injection detector model (baseline B3)"
if (cd backend && python -m elas.setup_tasks detector); then
  ok "detector model verified"
else
  warn "detector model not available; download it later from Settings, Calibration"
fi

step "7/7 Summary"
(cd backend && python -m elas.setup_tasks summary)
cat <<EOF

ELAS Lab is installed in $ROOT.
Start it with:   ./start.sh
Then, in the GUI: Models (check the Claude CLI, probe models), Settings, Calibration (integrity monitor and
uncertainty set), Configure (experiments). No further terminal commands are needed.
EOF
