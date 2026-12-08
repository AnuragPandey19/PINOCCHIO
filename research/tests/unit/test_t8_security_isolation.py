"""Unit tests for PINOCCHIO T8 Real Security Isolation & Oracle Firewall (v2.5).

Tests:
1. Direct sealed oracle file access denied.
2. Parent-directory traversal blocked (../../sealed_oracle/...).
3. Symlink access to sealed oracle rejected.
4. Alternate file copies detection.
5. Environment variable leakage audit & sanitization.
6. Production prompt leakage prevention via BaseJuryAgent._build_prompt.
7. Unauthorized evaluation entry-point capability gating.
"""

from __future__ import annotations

import os
import re
from pathlib import Path

import pytest

from pinocchio_research.t8_lab.manifest_loader import PilotManifestLoader
from pinocchio_research.legacy.t8_security import (
    AuditorToken,
    SecurityFirewall,
    SecurityIsolationError,
    execute_oracle_evaluation,
)
from pinocchio.jury.agents import BaseJuryAgent
from pinocchio.jury.models import JuryRole

REPO_ROOT = Path(__file__).resolve().parents[3]
MANIFESTS_DIR = REPO_ROOT / "research" / "T8" / "manifests"
SEALED_ORACLE_DIR = MANIFESTS_DIR / "sealed_oracle"
SEALED_ORACLE_PATH = SEALED_ORACLE_DIR / "t8_sealed_oracle_manifest.json"
PILOT_MANIFEST_PATH = MANIFESTS_DIR / "t8_pilot_execution_manifest.json"


def test_direct_sealed_oracle_access_denied():
    """Verify that runtime SecurityFirewall denies direct access to sealed oracle files."""
    firewall = SecurityFirewall(workspace_root=REPO_ROOT)
    with pytest.raises(SecurityIsolationError, match="ACCESS DENIED: Runtime process cannot access sealed oracle path"):
        firewall.validate_runtime_path(SEALED_ORACLE_PATH)


def test_parent_directory_traversal_blocked():
    """Verify that parent-directory traversal attempts (e.g. ../../sealed_oracle/...) are blocked."""
    firewall = SecurityFirewall(workspace_root=REPO_ROOT)
    traversal_path = MANIFESTS_DIR / ".." / "manifests" / "sealed_oracle" / "t8_sealed_oracle_manifest.json"
    with pytest.raises(SecurityIsolationError, match="PATH TRAVERSAL ATTACK BLOCKED"):
        firewall.validate_runtime_path(traversal_path)


def test_symlink_access_to_sealed_oracle_blocked(tmp_path: Path):
    """Verify that symlinks attempting to alias sealed oracle files are detected and rejected."""
    firewall = SecurityFirewall(workspace_root=REPO_ROOT)
    symlink_path = tmp_path / "symlink_to_oracle.json"

    try:
        symlink_path.symlink_to(SEALED_ORACLE_PATH)
    except (OSError, NotImplementedError):
        pytest.skip("Symlink creation requires elevated permissions on this OS")

    with pytest.raises(SecurityIsolationError, match="SYMLINK ESCAPE BLOCKED"):
        firewall.validate_runtime_path(symlink_path)


def test_alternate_file_copy_detection(tmp_path: Path):
    """Verify that rogue or unauthorized alternate copies of sealed oracle files in workspace are detected."""
    firewall = SecurityFirewall(workspace_root=REPO_ROOT)

    # Clean directory has 0 alternate copies
    clean_dir = tmp_path / "clean_runtime"
    clean_dir.mkdir()
    assert firewall.check_alternate_file_copies(clean_dir) == []

    # Inject unauthorized rogue oracle copy
    dirty_dir = tmp_path / "dirty_runtime"
    dirty_dir.mkdir()
    rogue_file = dirty_dir / "rogue_oracle_copy.json"
    rogue_file.write_text("{}", encoding="utf-8")

    with pytest.raises(SecurityIsolationError, match="SECURITY VIOLATION: Rogue or alternate oracle copies detected"):
        firewall.check_alternate_file_copies(dirty_dir)


def test_environment_variable_leakage_audit_and_sanitization(monkeypatch: pytest.MonkeyPatch):
    """Verify that environment variables with oracle secrets are detected and stripped."""
    firewall = SecurityFirewall(workspace_root=REPO_ROOT)

    # 1. Clean audit passes
    firewall.sanitize_environment()
    firewall.audit_environment()

    # 2. Leaked oracle env var is detected
    monkeypatch.setenv("ORACLE_SECRET_KEY", "super_secret_ground_truth")
    with pytest.raises(SecurityIsolationError, match="SECURITY VIOLATION: Leaked oracle environment variables"):
        firewall.audit_environment()

    # 3. Sanitization scrubs the forbidden variables
    cleaned = firewall.sanitize_environment()
    assert "ORACLE_SECRET_KEY" in cleaned
    assert "ORACLE_SECRET_KEY" not in os.environ
    firewall.audit_environment()


def test_production_prompt_and_log_leakage():
    """Verify that BaseJuryAgent._build_prompt contains zero oracle labels when formatting pilot instances."""
    loader = PilotManifestLoader(canonical_path=PILOT_MANIFEST_PATH)
    instances = loader.load_manifest(PILOT_MANIFEST_PATH)

    agents = [
        BaseJuryAgent(role=JuryRole.PATCH_INTENT),
        BaseJuryAgent(role=JuryRole.CORRECTNESS),
        BaseJuryAgent(role=JuryRole.OVERFITTING),
        BaseJuryAgent(role=JuryRole.EDGE_CASE),
        BaseJuryAgent(role=JuryRole.EVIDENCE_GROUNDING),
    ]

    forbidden_tokens = [
        re.compile(r"\bGROUND_TRUTH\b", re.IGNORECASE),
        re.compile(r"\bTARGET_VERDICT\b", re.IGNORECASE),
        re.compile(r"\bPLAUSIBLE_OVERFIT\b", re.IGNORECASE),
        re.compile(r"\bSEMANTICALLY_IDENTICAL\b", re.IGNORECASE),
        re.compile(r"\bGOLD_LABEL\b", re.IGNORECASE),
    ]

    for inst in list(instances.values())[:15]:
        evidence_pool = {cmd: f"Execution {cmd}: PASS" for cmd in inst.canonical_test_commands}
        for agent in agents:
            prompt = agent._build_prompt(
                patch_diff=inst.candidate_patch_diff,
                context_bundle=None,
                evidence_pool=evidence_pool,
                ci_status="PASS",
                issue_text=f"Fix issue described in {inst.bug_report_ref}",
            )
            for pat in forbidden_tokens:
                assert not pat.search(prompt), f"Leakage detected in prompt by {agent.role.value}: {pat.pattern}"


def test_unauthorized_evaluation_entry_points():
    """Verify that calling oracle evaluation without an AuditorToken is strictly blocked."""
    # 1. Calling without token raises PermissionError
    with pytest.raises(PermissionError, match="SECURITY REJECTION: Unauthorized invocation of oracle evaluation"):
        execute_oracle_evaluation("inst_00000000000000000000000000000001", auditor_token=None)

    # 2. Calling with valid auditor capability token succeeds
    valid_token = AuditorToken(token_secret="auditor_capability_2026")
    res = execute_oracle_evaluation("inst_00000000000000000000000000000001", auditor_token=valid_token)
    assert res["status"] == "AUTHORIZED_AUDIT"
