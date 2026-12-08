"""PINOCCHIO Canonical Release Identity.

Provides unified, verifiable release metadata across backend, API, database, and frontend.
"""

from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any, Dict

# v4: the real version. v3 called itself "v8.2", which matched no PINOCCHIO release. Keep
# SEMVER_VERSION equal to the version in pyproject.toml (a test checks it).
APPLICATION_VERSION = "v4.0.0.dev0"
SEMVER_VERSION = "4.0.0.dev0"
API_VERSION = "v1"
DATABASE_SCHEMA_VERSION = "4.0.0"  # v4 added jury_opinions.is_fallback/model_name/fallback_reason, assessments.decision_rule/rule_score
MANIFEST_ANCHOR_IDENTIFIER = "814fe35d50d0268c147b05c247495b15540ba8bf91f92abad45028cba13ec263"
BUILD_TIMESTAMP_UTC = "2026-11-27T21:00:00Z"
FALLBACK_GIT_COMMIT = "9a01e0eac6f829ff126382a58209169552d758c0"


def get_git_commit_sha() -> str:
    """Retrieves full 40-character Git commit hash, or returns fallback if Git CLI unavailable."""
    try:
        res = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            timeout=2,
            check=True,
        )
        sha = res.stdout.strip()
        if sha and len(sha) == 40:
            return sha
    except Exception:
        pass
    return FALLBACK_GIT_COMMIT


def get_release_identity() -> Dict[str, Any]:
    """Returns canonical release identity dictionary."""
    return {
        "application_version": APPLICATION_VERSION,
        "semver": SEMVER_VERSION,
        "release_tag": f"PINOCCHIO-{APPLICATION_VERSION}",
        "git_commit_sha": get_git_commit_sha(),
        "build_timestamp_utc": BUILD_TIMESTAMP_UTC,
        "database_schema_version": DATABASE_SCHEMA_VERSION,
        "api_version": API_VERSION,
        "manifest_anchor_identifier": MANIFEST_ANCHOR_IDENTIFIER,
    }
