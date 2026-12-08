"""Test fixtures.

Owner: Manasvi (`tests/fixtures/`).

`toy_repo/`, `patches/` and `hidden/` are fixture *data*, deliberately containing
broken and overfitted code. They are excluded from ruff, mypy and pytest collection
in `pyproject.toml` — linting the bug we are building a detector for would be
missing the point.
"""
