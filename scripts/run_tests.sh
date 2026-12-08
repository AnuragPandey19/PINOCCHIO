#!/usr/bin/env bash
# Runs every test: the product (tests/) and research (research/tests/). Needs setup_unix.sh --dev.
set -euo pipefail
cd "$(dirname "$0")/.."
exec .venv/bin/python -m pytest -p no:cacheprovider -q "$@"
