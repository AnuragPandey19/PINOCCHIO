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

if command -v node >/dev/null 2>&1; then
  echo "Detected Node.js: $(node --version)"
else
  echo "Node.js not detected. Prebuilt frontend/dist will be used."
fi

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

DIST_INDEX="$RELEASE_ROOT/frontend/dist/index.html"
if [ "${REBUILD_FRONTEND:-0}" = "1" ] || [ ! -f "$DIST_INDEX" ]; then
  if ! command -v npm >/dev/null 2>&1; then
    echo "ERROR: Frontend build required but npm is not installed." >&2
    exit 1
  fi
  (cd "$RELEASE_ROOT/frontend" && npm ci && npm run build)
else
  echo "Using prebuilt frontend bundle at $RELEASE_ROOT/frontend/dist"
fi

mkdir -p "$RELEASE_ROOT/PINOCCHIO/data"
if [ -f "$RELEASE_ROOT/PINOCCHIO/data/pinocchio_app.db" ]; then
  echo "Existing SQLite database found (preserving existing user data)."
fi
"$VENV_PYTHON" -c "import sys; sys.path.insert(0, '$RELEASE_ROOT/PINOCCHIO/src'); from pinocchio.storage.database import StorageEngine; StorageEngine.get_instance().initialize(); print('SQLite initialized at:', StorageEngine.get_instance().db_path)"

echo ""
echo "Setup complete! Start the server with:"
echo "  bash scripts/run_backend.sh"
