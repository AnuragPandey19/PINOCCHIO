"""Unit tests for PINOCCHIO T8 Manifest Integrity, Allowlist Enforcement, and Provenance (v2.5).

Tests:
1. Exact canonical manifest path validation (only t8_pilot_execution_manifest.json).
2. Trusted SHA-256 anchor digest verification.
3. Strict schema and version validation.
4. Duplicate opaque ID rejection.
5. Unexpected-field rejection.
6. Requested-instance membership validation.
7. Rejection of modified or substituted manifests (even with identical manifest_id).
8. Keyed HMAC-SHA256 pseudonymization (256-bit CSPRNG key, collision-free).
9. Provenance integrity (SHA-256 digests, 40-char commit hashes, cl100k_base <= 600 tokens).
"""

from __future__ import annotations

import copy
import hashlib
import json
import re
from pathlib import Path

import pytest
import tiktoken

from pinocchio.common.t8_manifest_loader import (
    ANCHOR_PILOT_MANIFEST_SHA256,
    EXPECTED_MANIFEST_ID,
    EXPECTED_SCHEMA_VERSION,
    PilotManifestLoader,
)

REPO_ROOT = Path(__file__).resolve().parents[3]
MANIFESTS_DIR = REPO_ROOT / "docs" / "research" / "T8" / "manifests"
PILOT_MANIFEST_PATH = MANIFESTS_DIR / "t8_pilot_execution_manifest.json"
EXCLUDED_MANIFEST_PATH = MANIFESTS_DIR / "t8_excluded_instances.json"
REPORT_PATH = MANIFESTS_DIR / "t8_manifest_validation_report.json"
KEYS_DIR = MANIFESTS_DIR / "keys"

ENC = tiktoken.get_encoding("cl100k_base")


def test_canonical_manifest_loading_success():
    """Verify that canonical manifest loads successfully with verified anchor hash."""
    loader = PilotManifestLoader(canonical_path=PILOT_MANIFEST_PATH)
    instances = loader.load_manifest(PILOT_MANIFEST_PATH)
    assert len(instances) == 55
    assert len(loader.authorized_instance_ids) == 55


def test_canonical_path_validation_rejection(tmp_path: Path):
    """Verify that loader strictly rejects non-canonical file paths, even with valid content."""
    loader = PilotManifestLoader(canonical_path=PILOT_MANIFEST_PATH)
    alt_file = tmp_path / "t8_pilot_execution_manifest.json"
    alt_file.write_bytes(PILOT_MANIFEST_PATH.read_bytes())

    with pytest.raises(PermissionError, match="MANIFEST SECURITY REJECTION: Substituted or non-canonical manifest path"):
        loader.load_manifest(alt_file)


def test_tampered_manifest_sha256_rejection(tmp_path: Path):
    """Verify that loader strictly rejects modified/tampered manifest bytes."""
    tampered_file = tmp_path / "t8_pilot_execution_manifest.json"
    raw_data = json.loads(PILOT_MANIFEST_PATH.read_text(encoding="utf-8"))
    raw_data["instances"][0]["candidate_patch_diff"] += "\n# tampered"
    tampered_file.write_text(json.dumps(raw_data), encoding="utf-8")

    # Configure loader pointing to this file as canonical to test SHA-256 enforcement
    loader = PilotManifestLoader(canonical_path=tampered_file, trusted_sha256=ANCHOR_PILOT_MANIFEST_SHA256)
    with pytest.raises(PermissionError, match="MANIFEST TAMPERING REJECTION: SHA-256 digest mismatch"):
        loader.load_manifest(tampered_file)


def test_substituted_manifest_with_same_id_rejection(tmp_path: Path):
    """Verify that a different JSON file with the same manifest_id cannot pass the loader."""
    fake_manifest = tmp_path / "t8_pilot_execution_manifest.json"
    fake_data = {
        "manifest_metadata": {
            "manifest_id": EXPECTED_MANIFEST_ID,
            "generation_timestamp_utc": "2026-11-27T14:30:00Z",
            "total_execution_instances": 1,
            "leakage_audit_status": "CERTIFIED_ZERO_LEAKAGE",
            "patch_diff_token_limit": 600,
            "tokenizer_standard": "tiktoken_cl100k_base",
            "pseudonymization_standard": "HMAC-SHA256_256bit_key_128bit_output",
            "manifest_schema_version": EXPECTED_SCHEMA_VERSION,
        },
        "instances": [
            {
                "instance_id": "inst_00000000000000000000000000000001",
                "defect_cluster_id": "cluster_fake",
                "dataset_source": "Fake",
                "dataset_version": "v1.0",
                "repository_url": "https://github.com/fake/repo",
                "commit_hash": "a" * 40,
                "bug_report_ref": "Fake-1",
                "candidate_patch_ref": "fake.patch",
                "candidate_patch_sha256": "b" * 64,
                "candidate_patch_diff": "--- a\n+++ b",
                "patch_token_count_cl100k": 10,
                "canonical_test_commands": ["test"],
                "permitted_test_evidence": ["test"],
                "language": "java",
                "build_environment": {},
                "verification_status": "UNVERIFIED",
            }
        ],
    }
    fake_manifest.write_text(json.dumps(fake_data), encoding="utf-8")

    # Loader pointing to fake canonical path checks anchor hash
    loader = PilotManifestLoader(canonical_path=fake_manifest, trusted_sha256=ANCHOR_PILOT_MANIFEST_SHA256)
    with pytest.raises(PermissionError, match="MANIFEST TAMPERING REJECTION"):
        loader.load_manifest(fake_manifest)


def test_unexpected_field_rejection(tmp_path: Path):
    """Verify that any extraneous or oracle-leaking field on an instance triggers immediate schema rejection."""
    bad_manifest = tmp_path / "t8_pilot_execution_manifest.json"
    raw_data = json.loads(PILOT_MANIFEST_PATH.read_text(encoding="utf-8"))
    raw_data["instances"][0]["ground_truth_label"] = "OVERFITTING"  # Forbidden oracle field
    raw_bytes = json.dumps(raw_data).encode("utf-8")
    bad_manifest.write_bytes(raw_bytes)

    # Disable SHA check to verify schema validator catches unexpected fields
    loader = PilotManifestLoader(canonical_path=bad_manifest, trusted_sha256=None)
    with pytest.raises(ValueError, match="SECURITY VIOLATION: Unexpected or forbidden fields on instance"):
        loader.load_manifest(bad_manifest)


def test_duplicate_instance_id_rejection(tmp_path: Path):
    """Verify that duplicate opaque IDs are strictly rejected."""
    bad_manifest = tmp_path / "t8_pilot_execution_manifest.json"
    raw_data = json.loads(PILOT_MANIFEST_PATH.read_text(encoding="utf-8"))
    dup = copy.deepcopy(raw_data["instances"][0])
    raw_data["instances"].append(dup)
    raw_data["manifest_metadata"]["total_execution_instances"] += 1
    bad_manifest.write_bytes(json.dumps(raw_data).encode("utf-8"))

    loader = PilotManifestLoader(canonical_path=bad_manifest, trusted_sha256=None)
    with pytest.raises(ValueError, match="SECURITY VIOLATION: Duplicate instance ID detected"):
        loader.load_manifest(bad_manifest)


def test_requested_instance_membership_validation():
    """Verify get_instance allows authorized instances and rejects unauthorized IDs."""
    loader = PilotManifestLoader(canonical_path=PILOT_MANIFEST_PATH)
    instances = loader.load_manifest(PILOT_MANIFEST_PATH)

    # Valid ID
    valid_id = next(iter(instances.keys()))
    inst = loader.get_instance(valid_id)
    assert inst.instance_id == valid_id

    # Unauthorized ID (from excluded manifest)
    excluded_data = json.loads(EXCLUDED_MANIFEST_PATH.read_text(encoding="utf-8"))
    exc_id = excluded_data["excluded_instances"][0]["instance_id"]
    with pytest.raises(PermissionError, match="SECURITY REJECTION: Instance ID .* is not in the authorized pilot allowlist"):
        loader.get_instance(exc_id)

    # Arbitrary ID
    with pytest.raises(PermissionError):
        loader.get_instance("inst_ffffffffffffffffffffffffffffffff")


def test_keyed_pseudonymization_hmac_properties():
    """Verify HMAC-SHA256 pseudonymization: 256-bit key entropy, 128-bit output length, 0 collisions."""
    loader = PilotManifestLoader(canonical_path=PILOT_MANIFEST_PATH)
    instances = loader.load_manifest(PILOT_MANIFEST_PATH)

    pattern = re.compile(r"^inst_[0-9a-f]{32}$")
    seen_ids = set()

    for inst_id, inst in instances.items():
        assert pattern.match(inst_id), f"ID '{inst_id}' does not match 128-bit hex format"
        assert inst_id not in seen_ids, f"Collision detected for ID: {inst_id}"
        seen_ids.add(inst_id)

    # Verify key exists in isolated keys dir and has 32 bytes (256 bits)
    key_file = KEYS_DIR / "t8_pilot_pseudonymization_key.hex"
    if not key_file.exists():
        # The key is kept out of git (see .gitignore); a fresh clone has no copy.
        pytest.skip("pseudonymization key not present (kept out of the repository)")
    key_bytes = bytes.fromhex(key_file.read_text(encoding="utf-8").strip())
    assert len(key_bytes) == 32  # 256 bits of CSPRNG entropy


def test_provenance_and_token_limits():
    """Verify commit SHA format (40 hex), patch SHA-256 match, and tokens <= 600."""
    loader = PilotManifestLoader(canonical_path=PILOT_MANIFEST_PATH)
    instances = loader.load_manifest(PILOT_MANIFEST_PATH)

    for inst in instances.values():
        assert re.match(r"^[0-9a-f]{40}$", inst.commit_hash)
        expected_hash = hashlib.sha256(inst.candidate_patch_diff.encode("utf-8")).hexdigest()
        assert inst.candidate_patch_sha256 == expected_hash
        assert inst.patch_token_count_cl100k == len(ENC.encode(inst.candidate_patch_diff))
        assert inst.patch_token_count_cl100k <= 600
