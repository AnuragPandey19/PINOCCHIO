"""Unit tests for Phase 3: CI Execution Adapter and Failure Attribution.

Verifies:
1. Correct semantic classification:
   PASS -> TEST_FAILURE -> BUILD_FAILURE -> TIMEOUT ->
   INFRA_FAILURE -> DEPENDENCY_FAILURE -> UNKNOWN.
2. Differential failure attribution between candidate patch and baseline runs.
3. Pre-existing baseline failures do NOT falsely penalize candidate patches.
4. Infrastructure, runner crashes, and dependency failures are NEVER blamed on the patch.
5. Invariant: Only confirmed patch-attributable regressions qualify as hard rejection candidates.
"""

from __future__ import annotations

import pytest

from pinocchio_research.execution.models import (
    AttributedExecutionEvidence,
    AttributionCategory,
    CIExecutionOutcome,
    CIRunReport,
    TestResultRecord,
)
from pinocchio_research.execution.adapter import CIExecutionAdapter
from pinocchio_research.execution.attribution import attribute_execution_failure
from pinocchio_research.execution.classifier import classify_execution


def test_classify_pass() -> None:
    """Verify clean exit 0 and test summary classifies as PASS."""
    logs = "=== 42 passed in 1.25s ==="
    report = classify_execution(logs=logs, exit_code=0)
    assert report.outcome == CIExecutionOutcome.PASS
    assert report.exit_code == 0
    assert len(report.failing_tests) == 0


def test_classify_test_failure_pytest() -> None:
    """Verify pytest failure extraction and TEST_FAILURE classification."""
    logs = (
        "tests/unit/test_math.py .F.\n"
        "=================================== FAILURES ===================================\n"
        "FAILED tests/unit/test_math.py::test_divide_by_zero - "
        "AssertionError: Expected ZeroDivisionError\n"
        "=========================== 1 failed, 2 passed in 0.45s ========================"
    )
    report = classify_execution(logs=logs, exit_code=1)
    assert report.outcome == CIExecutionOutcome.TEST_FAILURE
    assert report.exit_code == 1
    assert "tests/unit/test_math.py::test_divide_by_zero" in report.failed_test_ids
    assert len(report.failing_tests) == 1
    assert report.failing_tests[0].source_file == "tests/unit/test_math.py"


def test_classify_build_syntax_failure() -> None:
    """Verify syntax or compilation errors classify as BUILD_FAILURE."""
    logs = (
        "Traceback (most recent call last):\n"
        '  File "pinocchio/utils.py", line 14\n'
        "    def calculate(x, y)\n"
        "                       ^\n"
        "SyntaxError: expected ':'\n"
    )
    report = classify_execution(logs=logs, exit_code=1)
    assert report.outcome == CIExecutionOutcome.BUILD_FAILURE
    assert any("syntax" in msg.lower() for msg in report.diagnostic_messages)


def test_classify_timeout() -> None:
    """Verify timeout flag, exit code 124, and timeout logs classify as TIMEOUT."""
    logs = "Command timed out after 300 seconds\npytest-timeout: aborting"
    report = classify_execution(logs=logs, exit_code=124, timed_out=True)
    assert report.outcome == CIExecutionOutcome.TIMEOUT
    assert report.exit_code == 124


def test_classify_infra_failure_oom_and_sigkill() -> None:
    """Verify OOM and fatal OS signals (137) classify as INFRA_FAILURE."""
    logs = (
        "Killed process 45892 (pytest) total-vm:8388608kB, anon-rss:7892100kB, file-rss:0kB\n"
        "Out of memory: Kill process"
    )
    report = classify_execution(logs=logs, exit_code=137)
    assert report.outcome == CIExecutionOutcome.INFRA_FAILURE
    assert any("infrastructure" in msg.lower() for msg in report.diagnostic_messages)


def test_classify_dependency_failure() -> None:
    """Verify package resolution or network fetch errors classify as DEPENDENCY_FAILURE."""
    logs = (
        "ERROR: Could not find a version that satisfies the requirement requests==99.9.9\n"
        "ERROR: No matching distribution found for requests==99.9.9\n"
    )
    report = classify_execution(logs=logs, exit_code=1)
    assert report.outcome == CIExecutionOutcome.DEPENDENCY_FAILURE
    assert any("dependency" in msg.lower() for msg in report.diagnostic_messages)


def test_classify_unknown() -> None:
    """Verify unclassifiable exit codes yield UNKNOWN."""
    logs = "Random uninformative message\nProcess finished."
    report = classify_execution(logs=logs, exit_code=42)
    assert report.outcome == CIExecutionOutcome.UNKNOWN


# --- Failure Attribution Tests ---


def test_attribution_pre_existing_baseline_failure_is_not_blamed_on_patch() -> None:
    """CRITICAL: If a test failed on baseline, it MUST NOT be attributed to the patch."""
    base_failing_record = TestResultRecord(
        test_id="tests/test_legacy.py::test_flaky_db",
        outcome="failed",
    )
    cand_failing_record = TestResultRecord(
        test_id="tests/test_legacy.py::test_flaky_db",
        outcome="failed",
    )

    base_report = CIRunReport(
        run_id="base-run",
        outcome=CIExecutionOutcome.TEST_FAILURE,
        exit_code=1,
        failing_tests=[base_failing_record],
    )
    cand_report = CIRunReport(
        run_id="cand-run",
        outcome=CIExecutionOutcome.TEST_FAILURE,
        exit_code=1,
        failing_tests=[cand_failing_record],
    )

    evidence = attribute_execution_failure(
        candidate_report=cand_report,
        baseline_report=base_report,
    )

    # Invariant: Not patch attributable!
    assert not evidence.is_patch_attributable
    assert evidence.attribution_category == AttributionCategory.PRE_EXISTING_BASELINE_FAILURE
    assert "test_flaky_db" in evidence.pre_existing_failing_tests[0]
    assert len(evidence.newly_failing_tests) == 0
    assert not evidence.is_hard_rejection_candidate


def test_attribution_newly_introduced_regression_is_patch_attributable() -> None:
    """Verify a newly introduced failing test on candidate patch is patch-attributable."""
    base_report = CIRunReport(
        run_id="base-run",
        outcome=CIExecutionOutcome.PASS,
        exit_code=0,
    )
    cand_failing_record = TestResultRecord(
        test_id="tests/test_sort.py::test_inverted_comparison",
        outcome="failed",
        failure_message="AssertionError: Expected ascending sort order",
    )
    cand_report = CIRunReport(
        run_id="cand-run",
        outcome=CIExecutionOutcome.TEST_FAILURE,
        exit_code=1,
        failing_tests=[cand_failing_record],
    )

    evidence = attribute_execution_failure(
        candidate_report=cand_report,
        baseline_report=base_report,
    )

    assert evidence.is_patch_attributable
    assert evidence.attribution_category == AttributionCategory.REGRESSION_INTRODUCED
    assert "test_inverted_comparison" in evidence.newly_failing_tests[0]
    assert evidence.attribution_confidence == 1.0
    assert evidence.is_hard_rejection_candidate


def test_attribution_infra_failure_is_never_blamed_on_patch() -> None:
    """Verify infrastructure crashes (OOM, killed runner) are never patch-attributable."""
    cand_report = CIRunReport(
        run_id="cand-run",
        outcome=CIExecutionOutcome.INFRA_FAILURE,
        exit_code=137,
    )
    evidence = attribute_execution_failure(
        candidate_report=cand_report,
        baseline_report=None,
    )

    assert not evidence.is_patch_attributable
    assert evidence.attribution_category == AttributionCategory.ENVIRONMENTAL_INFRA
    assert not evidence.is_hard_rejection_candidate


def test_attribution_dependency_failure_is_never_blamed_on_patch() -> None:
    """Verify pip/npm dependency resolution errors are never patch-attributable."""
    cand_report = CIRunReport(
        run_id="cand-run",
        outcome=CIExecutionOutcome.DEPENDENCY_FAILURE,
        exit_code=1,
    )
    evidence = attribute_execution_failure(
        candidate_report=cand_report,
        baseline_report=None,
    )

    assert not evidence.is_patch_attributable
    assert evidence.attribution_category == AttributionCategory.ENVIRONMENTAL_DEPENDENCY
    assert not evidence.is_hard_rejection_candidate


def test_attribution_single_run_proximity_heuristics() -> None:
    """Verify single-run mode distinguishes intersecting vs disjoint subsystem failures."""
    cand_failing_record = TestResultRecord(
        test_id="tests/unit/test_payment.py::test_checkout",
        outcome="failed",
        source_file="tests/unit/test_payment.py",
        stack_trace='File "src/billing/payment.py", line 45, in checkout',
    )
    cand_report = CIRunReport(
        run_id="cand-run",
        outcome=CIExecutionOutcome.TEST_FAILURE,
        exit_code=1,
        failing_tests=[cand_failing_record],
    )

    # Subcase A: Patch changed billing/payment.py -> Proximity intersects
    evidence_touch = attribute_execution_failure(
        candidate_report=cand_report,
        baseline_report=None,
        changed_files=["src/billing/payment.py"],
    )
    assert evidence_touch.is_patch_attributable
    assert evidence_touch.attribution_category == AttributionCategory.SUSPECTED_PATCH_ATTRIBUTABLE
    # Single-run heuristics are non-hard rejection candidates to remain conservative
    assert not evidence_touch.is_hard_rejection_candidate

    # Subcase B: Patch changed docs/readme.md -> Disjoint subsystem
    evidence_disjoint = attribute_execution_failure(
        candidate_report=cand_report,
        baseline_report=None,
        changed_files=["docs/readme.md"],
    )
    assert not evidence_disjoint.is_patch_attributable
    assert evidence_disjoint.attribution_category == AttributionCategory.DISJOINT_SUBSYSTEM_FAILURE
    assert not evidence_disjoint.is_hard_rejection_candidate


def test_attribution_invariant_guard() -> None:
    """Verify invariant: non-attributable failure cannot be marked as hard rejection candidate."""
    with pytest.raises(
        ValueError,
        match="A non-patch-attributable failure cannot be marked as a hard rejection candidate",
    ):
        AttributedExecutionEvidence(
            is_patch_attributable=False,
            candidate_outcome=CIExecutionOutcome.TEST_FAILURE,
            attribution_category=AttributionCategory.PRE_EXISTING_BASELINE_FAILURE,
            is_hard_rejection_candidate=True,  # Violates invariant!
        )


def test_adapter_evaluate_ci_logs_end_to_end() -> None:
    """Verify CIExecutionAdapter end-to-end log parsing and attribution."""
    adapter = CIExecutionAdapter()

    base_logs = "FAILED tests/test_old.py::test_legacy_bug\n1 failed, 10 passed\n"
    cand_logs = (
        "FAILED tests/test_old.py::test_legacy_bug\n"
        "FAILED tests/test_new.py::test_patch_regression\n"
        "2 failed, 9 passed\n"
    )

    evidence = adapter.evaluate_ci_logs(
        candidate_logs=cand_logs,
        candidate_exit_code=1,
        baseline_logs=base_logs,
        baseline_exit_code=1,
    )

    assert evidence.is_patch_attributable
    assert evidence.attribution_category == AttributionCategory.REGRESSION_INTRODUCED
    assert "tests/test_new.py::test_patch_regression" in evidence.newly_failing_tests
    assert "tests/test_old.py::test_legacy_bug" in evidence.pre_existing_failing_tests
    assert evidence.is_hard_rejection_candidate


# --- 7 Targeted Edge Case Verification Suite ---


def test_edge_case_1_baseline_pass_candidate_test_failure() -> None:
    """Edge Case 1: Baseline PASS -> Candidate TEST_FAILURE -> REGRESSION_INTRODUCED."""
    base = CIRunReport(run_id="b1", outcome=CIExecutionOutcome.PASS, exit_code=0)
    cand = CIRunReport(
        run_id="c1",
        outcome=CIExecutionOutcome.TEST_FAILURE,
        exit_code=1,
        failing_tests=[TestResultRecord(test_id="test_foo", outcome="failed")],
    )
    ev = attribute_execution_failure(cand, base)
    assert ev.is_patch_attributable
    assert ev.attribution_category == AttributionCategory.REGRESSION_INTRODUCED
    assert ev.newly_failing_tests == ["test_foo"]
    assert ev.is_hard_rejection_candidate


def test_edge_case_2_baseline_test_failure_candidate_same_failure() -> None:
    """Edge Case 2: Baseline TEST_FAILURE -> Candidate same TEST_FAILURE -> PRE_EXISTING."""
    rec = TestResultRecord(test_id="test_flaky_a", outcome="failed")
    base = CIRunReport(run_id="b2", outcome=CIExecutionOutcome.TEST_FAILURE, failing_tests=[rec])
    cand = CIRunReport(run_id="c2", outcome=CIExecutionOutcome.TEST_FAILURE, failing_tests=[rec])
    ev = attribute_execution_failure(cand, base)
    assert not ev.is_patch_attributable
    assert ev.attribution_category == AttributionCategory.PRE_EXISTING_BASELINE_FAILURE
    assert ev.pre_existing_failing_tests == ["test_flaky_a"]
    assert ev.newly_failing_tests == []
    assert not ev.is_hard_rejection_candidate


def test_edge_case_3_baseline_test_failure_candidate_different_failure() -> None:
    """Edge Case 3: Baseline TEST_FAILURE -> Candidate DIFFERENT failure.

    Must be carefully classified as REGRESSION_INTRODUCED, not blindly exempted!
    """
    rec_old = TestResultRecord(test_id="test_old_bug", outcome="failed")
    rec_new = TestResultRecord(test_id="test_new_regression", outcome="failed")

    # Subcase A: Baseline failed test_old_bug, candidate failed test_new_regression
    base = CIRunReport(
        run_id="b3a", outcome=CIExecutionOutcome.TEST_FAILURE, failing_tests=[rec_old]
    )
    cand = CIRunReport(
        run_id="c3a", outcome=CIExecutionOutcome.TEST_FAILURE, failing_tests=[rec_new]
    )
    ev = attribute_execution_failure(cand, base)
    assert ev.is_patch_attributable
    assert ev.attribution_category == AttributionCategory.REGRESSION_INTRODUCED
    assert ev.newly_failing_tests == ["test_new_regression"]
    assert ev.is_hard_rejection_candidate

    # Subcase B: Baseline failed test_old_bug, candidate failed BOTH old and new
    cand_both = CIRunReport(
        run_id="c3b",
        outcome=CIExecutionOutcome.TEST_FAILURE,
        failing_tests=[rec_old, rec_new],
    )
    ev_both = attribute_execution_failure(cand_both, base)
    assert ev_both.is_patch_attributable
    assert ev_both.attribution_category == AttributionCategory.REGRESSION_INTRODUCED
    assert ev_both.newly_failing_tests == ["test_new_regression"]
    assert ev_both.pre_existing_failing_tests == ["test_old_bug"]
    assert ev_both.is_hard_rejection_candidate


def test_edge_case_4_baseline_pass_candidate_infra_crash() -> None:
    """Edge Case 4: Baseline PASS -> Candidate failure + infra crash -> NOT attributable."""
    base = CIRunReport(run_id="b4", outcome=CIExecutionOutcome.PASS, exit_code=0)
    # Log contains a test failure snippet but terminated with OOM killer
    logs = (
        "FAILED tests/test_perf.py::test_large_matrix - MemoryError\n"
        "Killed process 9999 (pytest) total-vm:16GB\n"
        "Out of memory: Kill process"
    )
    cand = classify_execution(logs=logs, exit_code=137, run_id="c4")
    assert cand.outcome == CIExecutionOutcome.INFRA_FAILURE

    ev = attribute_execution_failure(cand, base)
    assert not ev.is_patch_attributable
    assert ev.attribution_category == AttributionCategory.ENVIRONMENTAL_INFRA
    assert not ev.is_hard_rejection_candidate


def test_edge_case_5_candidate_build_failure_patch_syntax() -> None:
    """Edge Case 5: Candidate BUILD_FAILURE from patch syntax -> PATCH_BUILD_SYNTAX_ERROR."""
    base = CIRunReport(run_id="b5", outcome=CIExecutionOutcome.PASS, exit_code=0)
    cand_logs = "SyntaxError: invalid syntax in src/core.py line 4"
    cand = classify_execution(logs=cand_logs, exit_code=1, run_id="c5")
    assert cand.outcome == CIExecutionOutcome.BUILD_FAILURE

    ev = attribute_execution_failure(cand, base)
    assert ev.is_patch_attributable
    assert ev.attribution_category == AttributionCategory.PATCH_BUILD_SYNTAX_ERROR
    assert ev.is_hard_rejection_candidate


def test_edge_case_6_dependency_installation_failure() -> None:
    """Edge Case 6: Dependency failure -> DEPENDENCY_FAILURE -> NOT attributable."""
    logs = "npm ERR! code E404\nnpm ERR! 404 Not Found - GET https://registry.npmjs.org/missing-pkg"
    cand = classify_execution(logs=logs, exit_code=1, run_id="c6")
    assert cand.outcome == CIExecutionOutcome.DEPENDENCY_FAILURE

    ev = attribute_execution_failure(cand, baseline_report=None)
    assert not ev.is_patch_attributable
    assert ev.attribution_category == AttributionCategory.ENVIRONMENTAL_DEPENDENCY
    assert not ev.is_hard_rejection_candidate


def test_edge_case_7_timeout_never_automatically_patch_incorrect() -> None:
    """Edge Case 7: Timeout -> TIMEOUT -> NOT automatically attributable, never hard reject."""
    base = CIRunReport(run_id="b7", outcome=CIExecutionOutcome.PASS, exit_code=0)
    cand = CIRunReport(run_id="c7", outcome=CIExecutionOutcome.TIMEOUT, exit_code=124)

    ev = attribute_execution_failure(cand, base)
    assert not ev.is_patch_attributable
    assert ev.attribution_category == AttributionCategory.AMBIGUOUS_UNVERIFIED
    assert not ev.is_hard_rejection_candidate
