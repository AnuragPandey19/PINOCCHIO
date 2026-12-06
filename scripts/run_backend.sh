#!/usr/bin/env bash
set -euo pipefail

RELEASE_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VENV_PYTHON="$RELEASE_ROOT/.venv/bin/python"
BIND_HOST="${HOST:-127.0.0.1}"
PORT="${PORT:-8000}"

if [ ! -x "$VENV_PYTHON" ]; then
  echo "ERROR: Virtual environment not found. Run 'bash scripts/setup_unix.sh' first." >&2
  exit 1
fi

export PYTHONPATH="$RELEASE_ROOT/PINOCCHIO/src:$RELEASE_ROOT/TokenOptimizer_Developer_Edition/src"
echo "Starting PINOCCHIO v2.4 backend + UI at http://${BIND_HOST}:${PORT} ..."
echo "Health check: http://${BIND_HOST}:${PORT}/api/system/health"
echo "Swagger docs: http://${BIND_HOST}:${PORT}/docs"

exec "$VENV_PYTHON" -m uvicorn pinocchio.api.app:app --host "$BIND_HOST" --port "$PORT"
