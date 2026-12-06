"""PINOCCHIO T8: Production-Grade Pilot Manifest Loader & Allowlist Enforcer (v2.5).

Enforces strict defense-in-depth allowlist policies:
1. Exact canonical manifest path validation (only t8_pilot_execution_manifest.json).
2. Trusted SHA-256 anchor digest verification.
3. Strict schema and version validation.
4. Duplicate opaque ID rejection.
5. Unexpected-field rejection (no extraneous or oracle-leaking fields).
6. Requested-instance membership validation.
7. Read-only manifest file permissions verification.
8. Rejection of modified, tampered, or substituted manifests (even with matching manifest_id).
"""

from __future__ import annotations

import hashlib
import json
import os
import stat
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

# Expected manifest ID and schema version
EXPECTED_MANIFEST_ID = "T8_PILOT_EXECUTION_MANIFEST_v2.5"
EXPECTED_SCHEMA_VERSION = "2.5"
ANCHOR_PILOT_MANIFEST_SHA256 = "814fe35d50d0268c147b05c247495b15540ba8bf91f92abad45028cba13ec263"

# Expected root metadata keys (strict: no extra fields permitted)
PERMITTED_METADATA_KEYS = {
    "manifest_id",
    "generation_timestamp_utc",
    "total_execution_instances",
    "leakage_audit_status",
    "patch_diff_token_limit",
    "tokenizer_standard",
    "pseudonymization_standard",
    "manifest_schema_version",
}

# Expected instance keys (strict: zero oracle fields permitted)
PERMITTED_INSTANCE_KEYS = {
    "instance_id",
    "defect_cluster_id",
    "dataset_source",
    "dataset_version",
    "repository_url",
    "commit_hash",
    "bug_report_ref",
    "candidate_patch_ref",
    "candidate_patch_sha256",
    "candidate_patch_diff",
    "patch_token_count_cl100k",
    "canonical_test_commands",
    "permitted_test_evidence",
    "language",
    "build_environment",
    "verification_status",
}


@dataclass(frozen=True)
class PilotInstance:
    """Immutable representation of an authorized pilot instance."""

    instance_id: str
    defect_cluster_id: str
    dataset_source: str
    dataset_version: str
    repository_url: str
    commit_hash: str
    bug_report_ref: str
    candidate_patch_ref: str
    candidate_patch_sha256: str
    candidate_patch_diff: str
    patch_token_count_cl100k: int
    canonical_test_commands: Tuple[str, ...]
    permitted_test_evidence: Tuple[str, ...]
    language: str
    build_environment: Dict[str, Any]
    verification_status: str


class PilotManifestLoader:
    """Production loader enforcing exact canonical path, anchor SHA-256, and strict schema validation."""

    def __init__(
        self,
        canonical_path: Optional[Path] = None,
        trusted_sha256: Optional[str] = ANCHOR_PILOT_MANIFEST_SHA256,
    ) -> None:
        if canonical_path:
            self.canonical_path = canonical_path.resolve()
        else:
            p4 = Path(__file__).resolve().parents[4] / "docs" / "research" / "T8" / "manifests" / "t8_pilot_execution_manifest.json"
            p3 = Path(__file__).resolve().parents[3] / "docs" / "research" / "T8" / "manifests" / "t8_pilot_execution_manifest.json"
            self.canonical_path = p4.resolve() if p4.exists() else p3.resolve()
        self.trusted_sha256 = trusted_sha256
        self._instances: Dict[str, PilotInstance] = {}
        self._loaded_manifest_id: Optional[str] = None

    def load_manifest(self, file_path: Path) -> Dict[str, PilotInstance]:
        """Loads and strictly validates the pilot execution manifest."""
        resolved = file_path.resolve()

        # 1. Canonical path validation
        if resolved != self.canonical_path:
            raise PermissionError(
                f"MANIFEST SECURITY REJECTION: Substituted or non-canonical manifest path.\n"
                f"Attempted: {resolved}\n"
                f"Expected:  {self.canonical_path}"
            )

        if not resolved.exists() or not resolved.is_file():
            raise FileNotFoundError(f"Manifest file not found: {resolved}")

        # 2. Read-only permissions verification
        if not os.access(resolved, os.R_OK):
            raise PermissionError(f"MANIFEST SECURITY REJECTION: Manifest is not readable: {resolved}")
        # On POSIX systems, verify not world-writable
        if os.name != "nt":
            file_stat = os.stat(resolved)
            if file_stat.st_mode & stat.S_IWOTH:
                raise PermissionError(f"MANIFEST SECURITY REJECTION: Manifest is world-writable: {resolved}")

        # Read exact raw bytes
        with open(resolved, "rb") as f:
            raw_bytes = f.read()

        # 3. Trusted SHA-256 verification
        actual_sha256 = hashlib.sha256(raw_bytes).hexdigest()
        if self.trusted_sha256 and actual_sha256 != self.trusted_sha256:
            raise PermissionError(
                f"MANIFEST TAMPERING REJECTION: SHA-256 digest mismatch.\n"
                f"Actual:   {actual_sha256}\n"
                f"Expected: {self.trusted_sha256}"
            )

        # 4. Strict JSON parsing
        try:
            data = json.loads(raw_bytes.decode("utf-8"))
        except Exception as e:
            raise ValueError(f"MANIFEST CORRUPTION: Invalid JSON: {e}") from e

        # 5. Schema and version validation
        if not isinstance(data, dict):
            raise ValueError("MANIFEST SCHEMA ERROR: Root must be a JSON object.")

        meta = data.get("manifest_metadata")
        if not isinstance(meta, dict):
            raise ValueError("MANIFEST SCHEMA ERROR: Missing 'manifest_metadata' object.")

        # Reject unexpected metadata fields
        meta_keys = set(meta.keys())
        extra_meta = meta_keys - PERMITTED_METADATA_KEYS
        if extra_meta:
            raise ValueError(f"MANIFEST SCHEMA ERROR: Unexpected metadata fields: {extra_meta}")

        manifest_id = meta.get("manifest_id")
        if manifest_id != EXPECTED_MANIFEST_ID:
            raise ValueError(
                f"MANIFEST VERSION ERROR: Incompatible manifest ID '{manifest_id}' (expected '{EXPECTED_MANIFEST_ID}')"
            )

        schema_ver = meta.get("manifest_schema_version")
        if schema_ver != EXPECTED_SCHEMA_VERSION:
            raise ValueError(
                f"MANIFEST VERSION ERROR: Incompatible schema version '{schema_ver}' (expected '{EXPECTED_SCHEMA_VERSION}')"
            )

        raw_instances = data.get("instances")
        if not isinstance(raw_instances, list):
            raise ValueError("MANIFEST SCHEMA ERROR: 'instances' must be a list.")

        expected_count = meta.get("total_execution_instances")
        if len(raw_instances) != expected_count:
            raise ValueError(
                f"MANIFEST COUNT ERROR: Manifest contains {len(raw_instances)} instances, but metadata specifies {expected_count}."
            )

        # 6. Duplicate ID & Unexpected-field rejection
        parsed_instances: Dict[str, PilotInstance] = {}
        seen_ids: Set[str] = set()

        for idx, item in enumerate(raw_instances):
            if not isinstance(item, dict):
                raise ValueError(f"MANIFEST SCHEMA ERROR: Instance #{idx} is not an object.")

            inst_keys = set(item.keys())
            extra_keys = inst_keys - PERMITTED_INSTANCE_KEYS
            if extra_keys:
                raise ValueError(
                    f"SECURITY VIOLATION: Unexpected or forbidden fields on instance #{idx}: {extra_keys}"
                )

            missing_keys = PERMITTED_INSTANCE_KEYS - inst_keys
            if missing_keys:
                raise ValueError(f"MANIFEST SCHEMA ERROR: Missing required fields on instance #{idx}: {missing_keys}")

            inst_id = item["instance_id"]
            if inst_id in seen_ids:
                raise ValueError(f"SECURITY VIOLATION: Duplicate instance ID detected: '{inst_id}'")
            seen_ids.add(inst_id)

            parsed = PilotInstance(
                instance_id=inst_id,
                defect_cluster_id=item["defect_cluster_id"],
                dataset_source=item["dataset_source"],
                dataset_version=item["dataset_version"],
                repository_url=item["repository_url"],
                commit_hash=item["commit_hash"],
                bug_report_ref=item["bug_report_ref"],
                candidate_patch_ref=item["candidate_patch_ref"],
                candidate_patch_sha256=item["candidate_patch_sha256"],
                candidate_patch_diff=item["candidate_patch_diff"],
                patch_token_count_cl100k=item["patch_token_count_cl100k"],
                canonical_test_commands=tuple(item["canonical_test_commands"]),
                permitted_test_evidence=tuple(item["permitted_test_evidence"]),
                language=item["language"],
                build_environment=item["build_environment"],
                verification_status=item["verification_status"],
            )
            parsed_instances[inst_id] = parsed

        self._instances = parsed_instances
        self._loaded_manifest_id = manifest_id
        return self._instances

    def get_instance(self, instance_id: str) -> PilotInstance:
        """7. Requested-instance membership validation."""
        if not self._instances:
            self.load_manifest(self.canonical_path)

        if instance_id not in self._instances:
            raise PermissionError(
                f"SECURITY REJECTION: Instance ID '{instance_id}' is not in the authorized pilot allowlist. "
                f"Execution strictly prohibited."
            )
        return self._instances[instance_id]

    @property
    def authorized_instance_ids(self) -> Set[str]:
        if not self._instances:
            self.load_manifest(self.canonical_path)
        return set(self._instances.keys())
