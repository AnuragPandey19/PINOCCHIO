#!/usr/bin/env bash
set -euo pipefail

RELEASE_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VENV_PYTHON="$RELEASE_ROOT/.venv/bin/python"

if [ ! -x "$VENV_PYTHON" ]; then
  echo "ERROR: Virtual environment not found. Run 'bash scripts/setup_unix.sh' first." >&2
  exit 1
fi

echo "Running offline benchmark and 3 live demos..."
"$VENV_PYTHON" "$RELEASE_ROOT/examples/run_benchmark_and_demos.py"
