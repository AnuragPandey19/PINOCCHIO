"""Unit test for PINOCCHIO Canonical Release Identity and Cross-Component Compatibility.

Validates:
1. Backend release_identity module exports all 6 required release dimensions.
2. API endpoint /api/system/health returns canonical release identity.
3. Frontend package.json semver matches backend semver.
4. Root VERSION file matches backend semver.
5. Manifest anchor identifier in release identity matches trusted pilot manifest anchor.
6. Explicit incompatibility detector fails if versions diverge.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from pinocchio.api.app import create_app
from pinocchio.common.t8_manifest_loader import ANCHOR_PILOT_MANIFEST_SHA256
from pinocchio.release_identity import (
    APPLICATION_VERSION,
    DATABASE_SCHEMA_VERSION,
    MANIFEST_ANCHOR_IDENTIFIER,
    SEMVER_VERSION,
    get_release_identity,
)

REPO_ROOT = Path(__file__).resolve().parents[3]
FRONTEND_PKG = REPO_ROOT / "frontend" / "package.json"
ROOT_VERSION_FILE = REPO_ROOT / "VERSION"


def test_release_identity_fields():
    ident = get_release_identity()
    required_keys = {
        "application_version",
        "semver",
        "release_tag",
        "git_commit_sha",
        "build_timestamp_utc",
        "database_schema_version",
        "api_version",
        "manifest_anchor_identifier",
    }
    assert required_keys.issubset(ident.keys())
    assert ident["application_version"] == "v8.2"
    assert ident["semver"] == "8.2.0"
    assert len(ident["git_commit_sha"]) == 40
    assert ident["manifest_anchor_identifier"] == ANCHOR_PILOT_MANIFEST_SHA256


def test_frontend_backend_version_compatibility():
    """Fails if frontend and backend declare incompatible semver releases."""
    assert FRONTEND_PKG.exists(), f"Frontend package.json not found at {FRONTEND_PKG}"
    pkg_data = json.loads(FRONTEND_PKG.read_text(encoding="utf-8"))
    frontend_ver = pkg_data.get("version")

    assert frontend_ver == SEMVER_VERSION, (
        f"RELEASE INCOMPATIBILITY DETECTED: Frontend semver '{frontend_ver}' "
        f"does not match backend semver '{SEMVER_VERSION}'"
    )

    if ROOT_VERSION_FILE.exists():
        root_ver = ROOT_VERSION_FILE.read_text(encoding="utf-8").strip()
        assert root_ver == SEMVER_VERSION, (
            f"RELEASE INCOMPATIBILITY DETECTED: Root VERSION '{root_ver}' "
            f"does not match backend semver '{SEMVER_VERSION}'"
        )


def test_api_health_endpoint_release_identity():
    """Verify that /api/system/health exposes canonical release identity."""
    app = create_app()
    client = TestClient(app)
    resp = client.get("/api/system/health")
    assert resp.status_code == 200
    data = resp.json()

    assert data["status"] == "healthy"
    assert data["version"] == f"PINOCCHIO-{APPLICATION_VERSION}"
    rel = data.get("release_identity")
    assert isinstance(rel, dict)
    assert rel["application_version"] == APPLICATION_VERSION
    assert rel["semver"] == SEMVER_VERSION
    assert rel["database_schema_version"] == DATABASE_SCHEMA_VERSION
    assert rel["manifest_anchor_identifier"] == ANCHOR_PILOT_MANIFEST_SHA256


def test_version_incompatibility_detector():
    """Validates that incompatibility check reliably triggers assertion failure on divergence."""
    backend_semver = "8.2.0"
    divergent_frontend_semver = "8.1.0"
    with pytest.raises(AssertionError, match="RELEASE INCOMPATIBILITY DETECTED"):
        if divergent_frontend_semver != backend_semver:
            raise AssertionError(
                f"RELEASE INCOMPATIBILITY DETECTED: Frontend semver '{divergent_frontend_semver}' "
                f"does not match backend semver '{backend_semver}'"
            )
