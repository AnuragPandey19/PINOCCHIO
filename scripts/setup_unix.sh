#!/usr/bin/env bash
set -euo pipefail

RELEASE_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VENV_DIR="$RELEASE_ROOT/.venv"
VENV_PYTHON="$VENV_DIR/bin/python"

echo "=== PINOCCHIO v2.4 Unix/macOS Setup ==="
echo "Release root: $RELEASE_ROOT"

PYTHON_BIN="${PYTHON_BIN:-python3}"
if ! command -v "$PYTHON_BIN" >/dev/null 2>&1; then
  echo "ERROR: python3 (3.11+) not found in PATH." >&2
  exit 1
fi

PY_OK="$("$PYTHON_BIN" -c 'import sys; print(int(sys.version_info >= (3, 11)))')"
if [ "$PY_OK" != "1" ]; then
  echo "ERROR: Python 3.11+ is required." >&2
  exit 1
fi
echo "Detected Python: $("$PYTHON_BIN" --version)"

if [ ! -x "$VENV_PYTHON" ]; then
  echo "Creating virtual environment at $VENV_DIR ..."
  "$PYTHON_BIN" -m venv "$VENV_DIR"
else
  echo "Using existing virtual environment at $VENV_DIR"
fi

"$VENV_PYTHON" -m pip install --upgrade pip
"$VENV_PYTHON" -m pip install -r "$RELEASE_ROOT/requirements-runtime.txt"
"$VENV_PYTHON" -m pip install --no-deps -e "$RELEASE_ROOT/TokenOptimizer_Developer_Edition"
"$VENV_PYTHON" -m pip install --no-deps -e "$RELEASE_ROOT/PINOCCHIO"

mkdir -p "$RELEASE_ROOT/PINOCCHIO/data"
if [ -f "$RELEASE_ROOT/PINOCCHIO/data/pinocchio_app.db" ]; then
  echo "Existing SQLite database found (preserving existing user data)."
fi
"$VENV_PYTHON" -c "import sys; sys.path.insert(0, '$RELEASE_ROOT/PINOCCHIO/src'); from pinocchio.storage.database import StorageEngine; StorageEngine.get_instance().initialize(); print('SQLite initialized at:', StorageEngine.get_instance().db_path)"

echo ""
echo "Setup complete! Start the server with:"
echo "  bash scripts/run_backend.sh"
