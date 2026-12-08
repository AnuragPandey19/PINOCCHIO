"""Where PINOCCHIO keeps the data it creates on this machine.

One place decides it, so the app, the setup script and the tests can never disagree:

* ``PINOCCHIO_DATA_DIR`` (environment or ``.env``) if it is set. A relative path is taken
  from the project folder, so ``PINOCCHIO_DATA_DIR=data`` means ``<project>/data``.
* otherwise ``<project>/data``.

What lives there: ``pinocchio_app.db`` (accounts, runs, verdicts), ``repos/`` (downloaded
project snapshots), ``repositories/`` (uploaded or reconstructed code), ``gateway/`` (raw
GitHub fetches). The folder is gitignored.

It is read every time it is asked for, not once at import, so a value from ``.env`` (loaded
later) still counts, and the tests can point it at a temporary folder.
"""

from __future__ import annotations

import os
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[3]
DATA_DIR_ENV = "PINOCCHIO_DATA_DIR"


def data_dir() -> Path:
    """The data folder (not created here; callers create the sub-folder they write to)."""
    configured = os.environ.get(DATA_DIR_ENV, "").strip()
    if not configured:
        return PROJECT_ROOT / "data"
    path = Path(configured).expanduser()
    return path if path.is_absolute() else PROJECT_ROOT / path
