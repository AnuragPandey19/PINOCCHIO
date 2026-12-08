"""Semantic failure attribution engine for Phase 3 CI Execution Adapter.

Determines whether execution failures are attributable to the candidate patch
by analyzing baseline contrast, error traces, and syntactic proximity.
"""

from __future__ import annotations

from pathlib import Path

from pinocchio_research.execution.models import (
    AttributedExecutionEvidence,
    AttributionCategory,
    CIExecutionOutcome,
    CIRunReport,
)


def attribute_execution_failure(
    candidate_report: CIRunReport,
    baseline_report: CIRunReport | None = None,
    changed_files: list[str] | None = None,
    patch_diff: str | None = None,
) -> AttributedExecutionEvidence:
    """Analyze candidate run against baseline run and patch context to attribute failures.

    Strict Invariants:
    1. Infrastructure and dependency failures are NEVER attributable to the patch.
    2. Pre-existing baseline failures are NEVER attributable to the patch.
    3. Hard rejections are reserved strictly for confirmed patch-attributable regressions.
    """
    _ = patch_diff
    candidate_outcome = candidate_report.outcome
    baseline_outcome = baseline_report.outcome if baseline_report else None

    # Case 1: Candidate Passed
    if candidate_outcome == CIExecutionOutcome.PASS:
        return AttributedExecutionEvidence(
            is_patch_attributable=False,
            candidate_outcome=candidate_outcome,
            baseline_outcome=baseline_outcome,
            attribution_category=AttributionCategory.CLEAN_PASS,
            attribution_reason="Candidate patch passed all execution checks.",
            attribution_confidence=1.0,
            is_hard_rejection_candidate=False,
        )

    # Case 2: Infrastructure Failure (OOM, runner crash, disk full)
    if candidate_outcome == CIExecutionOutcome.INFRA_FAILURE:
        return AttributedExecutionEvidence(
            is_patch_attributable=False,
            candidate_outcome=candidate_outcome,
            baseline_outcome=baseline_outcome,
            attribution_category=AttributionCategory.ENVIRONMENTAL_INFRA,
            attribution_reason=(
                "Execution terminated by environmental/infrastructure fault "
                "(e.g., OOM, runner crash, segmentation fault). Non-attributable to patch."
            ),
            attribution_confidence=0.95,
            is_hard_rejection_candidate=False,
        )

    # Case 3: Dependency Failure (pip/npm network, missing package)
    if candidate_outcome == CIExecutionOutcome.DEPENDENCY_FAILURE:
        return AttributedExecutionEvidence(
            is_patch_attributable=False,
            candidate_outcome=candidate_outcome,
            baseline_outcome=baseline_outcome,
            attribution_category=AttributionCategory.ENVIRONMENTAL_DEPENDENCY,
            attribution_reason=(
                "Execution failed due to external package or dependency resolution error. "
                "Non-attributable to patch."
            ),
            attribution_confidence=0.95,
            is_hard_rejection_candidate=False,
        )

    # Case 4: Build / Compilation Failure
    if candidate_outcome == CIExecutionOutcome.BUILD_FAILURE:
        # Check if baseline was already failing to build
        if baseline_outcome == CIExecutionOutcome.BUILD_FAILURE:
            return AttributedExecutionEvidence(
                is_patch_attributable=False,
                candidate_outcome=candidate_outcome,
                baseline_outcome=baseline_outcome,
                attribution_category=AttributionCategory.BASELINE_BUILD_FAILURE,
                attribution_reason="Build failure was pre-existing on repository baseline.",
                attribution_confidence=1.0,
                is_hard_rejection_candidate=False,
            )

        # Baseline was passing or not present, but build failed on patch
        return AttributedExecutionEvidence(
            is_patch_attributable=True,
            candidate_outcome=candidate_outcome,
            baseline_outcome=baseline_outcome,
            attribution_category=AttributionCategory.PATCH_BUILD_SYNTAX_ERROR,
            attribution_reason=(
                "Patch introduced syntax, typing, or compilation errors preventing build."
            ),
            attribution_confidence=0.95 if baseline_report else 0.85,
            is_hard_rejection_candidate=True,
        )

    # Case 5: Test Failure
    if candidate_outcome == CIExecutionOutcome.TEST_FAILURE:
        cand_fails = candidate_report.failed_test_ids

        # Subcase 5A: Differential comparison with baseline run
        if baseline_report is not None:
            base_fails = baseline_report.failed_test_ids

            newly_failing = cand_fails - base_fails
            pre_existing = cand_fails & base_fails

            if newly_failing:
                # Confirmed regression introduced by patch
                return AttributedExecutionEvidence(
                    is_patch_attributable=True,
                    candidate_outcome=candidate_outcome,
                    baseline_outcome=baseline_outcome,
                    attribution_category=AttributionCategory.REGRESSION_INTRODUCED,
                    attribution_reason=(
                        f"Patch introduced {len(newly_failing)} new test failure(s) "
                        f"not present on baseline: {sorted(newly_failing)}."
                    ),
                    newly_failing_tests=sorted(newly_failing),
                    pre_existing_failing_tests=sorted(pre_existing),
                    attribution_confidence=1.0,
                    is_hard_rejection_candidate=True,
                )

            if pre_existing and not newly_failing:
                # All failures were already failing before patch
                return AttributedExecutionEvidence(
                    is_patch_attributable=False,
                    candidate_outcome=candidate_outcome,
                    baseline_outcome=baseline_outcome,
                    attribution_category=AttributionCategory.PRE_EXISTING_BASELINE_FAILURE,
                    attribution_reason=(
                        f"All {len(pre_existing)} failing test(s) were pre-existing failures "
                        "on repository baseline. Patch did not introduce new test failures."
                    ),
                    newly_failing_tests=[],
                    pre_existing_failing_tests=sorted(pre_existing),
                    attribution_confidence=1.0,
                    is_hard_rejection_candidate=False,
                )

            # If individual test IDs were unparseable, compare broad outcomes
            if baseline_outcome == CIExecutionOutcome.PASS:
                return AttributedExecutionEvidence(
                    is_patch_attributable=True,
                    candidate_outcome=candidate_outcome,
                    baseline_outcome=baseline_outcome,
                    attribution_category=AttributionCategory.REGRESSION_INTRODUCED,
                    attribution_reason=(
                        "Baseline tests passed completely, but candidate patch caused test failure."
                    ),
                    attribution_confidence=0.85,
                    is_hard_rejection_candidate=True,
                )

            if baseline_outcome == CIExecutionOutcome.TEST_FAILURE:
                return AttributedExecutionEvidence(
                    is_patch_attributable=False,
                    candidate_outcome=candidate_outcome,
                    baseline_outcome=baseline_outcome,
                    attribution_category=AttributionCategory.AMBIGUOUS_UNVERIFIED,
                    attribution_reason=(
                        "Baseline was already failing tests and specific new failures "
                        "could not be differentiated into distinct test IDs."
                    ),
                    attribution_confidence=0.40,
                    is_hard_rejection_candidate=False,
                )

        # Subcase 5B: Single-run heuristic (No baseline report available)
        normalized_changed_files = [Path(f).as_posix().lower() for f in (changed_files or [])]

        if normalized_changed_files:
            # Check if any failing test's file or stack trace intersects changed files
            touches_patch = False
            for f_rec in candidate_report.failing_tests:
                test_src = Path(f_rec.source_file or "").as_posix().lower()
                stack = (f_rec.stack_trace or "").lower()
                for chg in normalized_changed_files:
                    chg_name = Path(chg).name
                    if chg in test_src or chg_name in test_src or chg in stack or chg_name in stack:
                        touches_patch = True
                        break
                if touches_patch:
                    break

            if touches_patch:
                return AttributedExecutionEvidence(
                    is_patch_attributable=True,
                    candidate_outcome=candidate_outcome,
                    baseline_outcome=None,
                    attribution_category=AttributionCategory.SUSPECTED_PATCH_ATTRIBUTABLE,
                    attribution_reason=(
                        "Failing test execution directly intersects files modified by the patch. "
                        "Suspected patch-attributable regression."
                    ),
                    newly_failing_tests=sorted(cand_fails),
                    attribution_confidence=0.70,
                    is_hard_rejection_candidate=False,  # Single-run is non-hard conservative
                )

            # Failure is in a disjoint subsystem
            return AttributedExecutionEvidence(
                is_patch_attributable=False,
                candidate_outcome=candidate_outcome,
                baseline_outcome=None,
                attribution_category=AttributionCategory.DISJOINT_SUBSYSTEM_FAILURE,
                attribution_reason=(
                    "Failing tests belong to subsystems completely disjoint from modified files. "
                    "Unlikely to be caused by patch."
                ),
                newly_failing_tests=sorted(cand_fails),
                attribution_confidence=0.75,
                is_hard_rejection_candidate=False,
            )

        # No baseline and no changed files
        return AttributedExecutionEvidence(
            is_patch_attributable=False,
            candidate_outcome=candidate_outcome,
            baseline_outcome=None,
            attribution_category=AttributionCategory.AMBIGUOUS_UNVERIFIED,
            attribution_reason=(
                "Test failure observed, but insufficient provenance (no baseline, "
                "no file context) to verify patch attribution."
            ),
            newly_failing_tests=sorted(cand_fails),
            attribution_confidence=0.30,
            is_hard_rejection_candidate=False,
        )

    # Case 6: Timeout
    if candidate_outcome == CIExecutionOutcome.TIMEOUT:
        return AttributedExecutionEvidence(
            is_patch_attributable=False,
            candidate_outcome=candidate_outcome,
            baseline_outcome=baseline_outcome,
            attribution_category=AttributionCategory.AMBIGUOUS_UNVERIFIED,
            attribution_reason=(
                "Execution timed out. Timeouts can stem from runner load, environment stalls, "
                "or slow IO and are not automatically attributed as patch defects."
            ),
            attribution_confidence=0.20,
            is_hard_rejection_candidate=False,
        )

    # Case 7: Unknown / Unclassifiable
    return AttributedExecutionEvidence(
        is_patch_attributable=False,
        candidate_outcome=candidate_outcome,
        baseline_outcome=baseline_outcome,
        attribution_category=AttributionCategory.AMBIGUOUS_UNVERIFIED,
        attribution_reason="Execution outcome is unclassifiable.",
        attribution_confidence=0.0,
        is_hard_rejection_candidate=False,
    )
