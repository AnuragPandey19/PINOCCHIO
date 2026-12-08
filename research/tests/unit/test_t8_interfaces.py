"""Unit tests for PINOCCHIO T8 formal interfaces, immutability, and leakage firewall."""

import pytest
from types import MappingProxyType
from pinocchio_research.legacy.t8_models import (
    BenchmarkInstance,
    CanonicalTestCase,
    CanonicalTestBundle,
    ExecutionOutcome,
    OracleClass,
    OracleStatus,
    PatchVerdict,
    PrePatchBenchmarkView,
    TestExecutionRecord,
    TestIntentType,
    TestStrategy,
    validate_sha256,
)

DUMMY_SHA256 = "a" * 64
INVALID_SHA256 = "a" * 16  # Truncated hash


def test_sha256_validation():
    """Verify that 64-hex SHA-256 strings pass and truncated hashes fail."""
    assert validate_sha256(DUMMY_SHA256, "test_field") == DUMMY_SHA256
    with pytest.raises(ValueError, match="Invalid SHA-256 digest"):
        validate_sha256(INVALID_SHA256, "test_field")
    with pytest.raises(ValueError, match="Invalid SHA-256 digest"):
        validate_sha256("NOT_HEX_" + "0" * 56, "test_field")


def test_pre_patch_benchmark_view_leakage_firewall():
    """Verify PrePatchBenchmarkView completely omits candidate patch diff and enforces immutability."""
    test_case = CanonicalTestCase(
        test_id="test_1",
        test_code="def test_add(): assert add(1, 2) == 3",
        assertion_line=1,
        is_triggering=True,
        test_code_hash=DUMMY_SHA256,
    )
    bundle = CanonicalTestBundle(
        instance_id="inst_1",
        canonical_tests=(test_case,),
        triggering_test_count=1,
        bundle_hash=DUMMY_SHA256,
    )

    full_instance = BenchmarkInstance(
        instance_id="inst_1",
        dataset_group="quixbugs",
        language="python",
        buggy_commit="c0ffee" + "0" * 34,
        patch_diff="--- a/foo.py\n+++ b/foo.py\n@@ -1 +1 @@\n-x = 1\n+x = 2",
        repo_files={"foo.py": "x = 1"},
        issue_description="x should be 2",
        canonical_test_files={"test_foo.py": "assert x == 2"},
    )

    view = full_instance.to_pre_patch_view(bundle)

    # 1. Structural firewall: patch_diff does NOT exist on view
    assert not hasattr(view, "patch_diff")
    assert not hasattr(view, "buggy_commit")
    assert isinstance(view, PrePatchBenchmarkView)
    assert view.instance_id == "inst_1"
    assert view.language == "python"

    # 2. Deep immutability: dictionary cannot be mutated
    assert isinstance(view.pre_patch_files, MappingProxyType)
    with pytest.raises(TypeError):
        view.pre_patch_files["foo.py"] = "tampered"  # type: ignore


def test_oracle_classification_and_execution_semantics():
    """Verify distinct oracle semantics for bug-fix vs regression-preservation vs regression-detection."""
    # Scenario 1: Validated Bug Fix (Baseline FAIL -> Candidate PASS)
    bug_fix_record = TestExecutionRecord(
        test_id="test_fix_1",
        test_code_hash=DUMMY_SHA256,
        intent_type=TestIntentType.BUG_FIX,
        oracle_class=OracleClass.ISSUE_REPRODUCTION_ORACLE,
        oracle_status=OracleStatus.VALIDATED,
        baseline_outcome=ExecutionOutcome.FAIL,
        candidate_outcome=ExecutionOutcome.PASS,
        exit_code=0,
        stdout="OK",
        stderr="",
        cpu_time_seconds=0.15,
        wall_clock_seconds=0.22,
        memory_peak_mb=45.2,
        container_terminated_cleanly=True,
        test_provenance="strategy_boundary_v1",
    )
    assert bug_fix_record.is_validated_bug_fix is True
    assert bug_fix_record.is_validated_regression is False

    # Scenario 2: Validated Regression Detected (Baseline PASS -> Candidate FAIL)
    regression_record = TestExecutionRecord(
        test_id="test_reg_1",
        test_code_hash=DUMMY_SHA256,
        intent_type=TestIntentType.REGRESSION_DETECTION,
        oracle_class=OracleClass.CONTRACT_ORACLE,
        oracle_status=OracleStatus.VALIDATED,
        baseline_outcome=ExecutionOutcome.PASS,
        candidate_outcome=ExecutionOutcome.FAIL,
        exit_code=1,
        stdout="",
        stderr="AssertionError: expected non-null",
        cpu_time_seconds=0.10,
        wall_clock_seconds=0.18,
        memory_peak_mb=38.0,
        container_terminated_cleanly=True,
        test_provenance="strategy_property_v1",
    )
    assert regression_record.is_validated_regression is True
    assert regression_record.is_validated_bug_fix is False

    # Scenario 3: Unresolved Oracle (Cannot trigger decisive regression)
    unresolved_record = TestExecutionRecord(
        test_id="test_unres_1",
        test_code_hash=DUMMY_SHA256,
        intent_type=TestIntentType.UNRESOLVED,
        oracle_class=OracleClass.CONTRACT_ORACLE,
        oracle_status=OracleStatus.ORACLE_UNRESOLVED,
        baseline_outcome=ExecutionOutcome.PASS,
        candidate_outcome=ExecutionOutcome.FAIL,
        exit_code=1,
        stdout="",
        stderr="Failure",
        cpu_time_seconds=0.08,
        wall_clock_seconds=0.12,
        memory_peak_mb=32.0,
        container_terminated_cleanly=True,
        test_provenance="strategy_differential_v1",
    )
    assert unresolved_record.is_validated_regression is False
    assert unresolved_record.is_validated_bug_fix is False
