#!/usr/bin/env bash
# PINOCCHIO v4 - one-time setup on Linux/macOS.   ./scripts/setup_unix.sh [--dev]
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PY="${PYTHON:-python3}"
"$PY" -c 'import sys; assert sys.version_info >= (3, 11), "Python 3.11+ required"'
[ -x "$ROOT/.venv/bin/python" ] || "$PY" -m venv "$ROOT/.venv"
"$ROOT/.venv/bin/python" -m pip install --upgrade pip
if [ "${1:-}" = "--dev" ]; then TARGET="$ROOT[dev,research]"; else TARGET="$ROOT"; fi
"$ROOT/.venv/bin/python" -m pip install -e "$TARGET"
"$ROOT/.venv/bin/python" -c "from pinocchio.core.storage import StorageEngine; s = StorageEngine.get_instance(); s.initialize(); print('Database:', s.db_path)"
echo "Setup complete. Start: .venv/bin/python -m uvicorn pinocchio.web.app:app --port 8000"
