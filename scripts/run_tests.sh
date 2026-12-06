#!/usr/bin/env bash
set -euo pipefail

RELEASE_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VENV_PYTHON="$RELEASE_ROOT/.venv/bin/python"

if [ ! -x "$VENV_PYTHON" ]; then
  echo "ERROR: Virtual environment not found. Run 'bash scripts/setup_unix.sh' first." >&2
  exit 1
fi

echo "=== Running TokenOptimizer_Developer_Edition Suite ==="
"$VENV_PYTHON" -m pytest "$RELEASE_ROOT/TokenOptimizer_Developer_Edition/tests" -q

echo "=== Running PINOCCHIO Suite ==="
"$VENV_PYTHON" -m pytest "$RELEASE_ROOT/PINOCCHIO/tests" -q
