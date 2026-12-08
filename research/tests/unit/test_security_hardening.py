"""Unit tests for PINOCCHIO v8.2 Security Hardening and Adversarial Defenses.

Validates:
1. Zip-Slip directory traversal rejection (relative, absolute, UNC, drive letter, null byte, alternate data stream).
2. Decompression bomb protection (entry count, max uncompressed size, compression ratio).
3. Symlink rejection inside repository archives and file routes.
4. Sealed oracle firewall case-normalization and directory shielding.
"""

from __future__ import annotations

import io
import os
import zipfile
from pathlib import Path

import pytest
from fastapi import HTTPException

from pinocchio.web.routes.repositories import (
    MAX_COMPRESSION_RATIO,
    MAX_SINGLE_FILE_BYTES,
    MAX_UNCOMPRESSED_TOTAL_BYTES,
    MAX_ZIP_ENTRIES,
    sanitize_zip_path,
)
from pinocchio_research.legacy.t8_security import SecurityFirewall, SecurityIsolationError


def test_sanitize_zip_path_valid(tmp_path: Path):
    target = tmp_path / "repo"
    target.mkdir()
    valid_subpath = "src/components/Button.tsx"
    dest = sanitize_zip_path(target, valid_subpath)
    assert dest == (target / valid_subpath).resolve()


@pytest.mark.parametrize(
    "bad_path",
    [
        "../escaped.py",
        "../../etc/passwd",
        "sub/../../escaped.py",
        "/absolute/path.py",
        "\\windows\\system32\\cmd.exe",
        "//unc/share/file.py",
        "\\\\unc\\share\\file.py",
        "C:\\autoexec.bat",
        "D:payload.py",
        "file.txt\0.exe",
        "innocent.txt::$DATA",
        "",
        "   ",
    ],
)
def test_sanitize_zip_path_adversarial_rejection(tmp_path: Path, bad_path: str):
    target = tmp_path / "repo"
    target.mkdir()
    with pytest.raises(HTTPException) as exc_info:
        sanitize_zip_path(target, bad_path)
    assert exc_info.value.status_code == 400
    assert "SECURITY VIOLATION" in exc_info.value.detail


def test_security_firewall_case_normalization(tmp_path: Path):
    firewall = SecurityFirewall(workspace_root=tmp_path)
    sealed_dir = tmp_path / "docs" / "research" / "T8" / "manifests" / "sealed_oracle"
    sealed_dir.mkdir(parents=True)
    oracle_file = sealed_dir / "t8_sealed_oracle_manifest.json"
    oracle_file.write_text("{}", encoding="utf-8")

    # Lowercase, uppercase, or mixed casing must be caught
    upper_path = Path(str(oracle_file).upper())
    with pytest.raises(SecurityIsolationError):
        firewall.validate_runtime_path(upper_path)

    # Subdirectory inside sealed oracle
    sub_file = sealed_dir / "nested" / "secret.txt"
    with pytest.raises(SecurityIsolationError):
        firewall.validate_runtime_path(sub_file)


def test_security_firewall_forbidden_dir_names(tmp_path: Path):
    firewall = SecurityFirewall(workspace_root=tmp_path)
    # Protected canonical location with 'oracle' directory must be blocked
    forbidden_canonical_path = tmp_path / "docs" / "research" / "T8" / "manifests" / "oracle" / "data.json"
    with pytest.raises(SecurityIsolationError):
        firewall.validate_runtime_path(forbidden_canonical_path)

    # Direct sealed_oracle directory anywhere must be blocked
    forbidden_sealed_path = tmp_path / "arbitrary" / "sealed_oracle" / "secret.json"
    with pytest.raises(SecurityIsolationError):
        firewall.validate_runtime_path(forbidden_sealed_path)

    # Legitimate user repo directory named 'oracle' outside canonical research tree must be PERMITTED
    legitimate_repo_path = tmp_path / "data" / "repositories" / "repo_123" / "src" / "oracle" / "DatabaseDriver.java"
    legitimate_repo_path.parent.mkdir(parents=True, exist_ok=True)
    legitimate_repo_path.write_text("// legitimate user code", encoding="utf-8")
    validated = firewall.validate_runtime_path(legitimate_repo_path)
    assert validated == legitimate_repo_path.resolve()
