"""Data models for Phase 3: CI Execution Adapter and Failure Attribution.

Provides structured representation of:
1. CI execution outcomes (PASS, TEST_FAILURE, BUILD_FAILURE, TIMEOUT, INFRA_FAILURE,
   DEPENDENCY_FAILURE, UNKNOWN).
2. Attribution categories distinguishing patch-attributable regressions from pre-existing
   baseline failures, flaky tests, and infrastructure faults.
3. Attributed execution evidence for subsequent verification fusion.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum


class CIExecutionOutcome(StrEnum):
    """Semantic outcome of a CI or test suite execution run."""

    PASS = "PASS"
    TEST_FAILURE = "TEST_FAILURE"
    BUILD_FAILURE = "BUILD_FAILURE"
    TIMEOUT = "TIMEOUT"
    INFRA_FAILURE = "INFRA_FAILURE"
    DEPENDENCY_FAILURE = "DEPENDENCY_FAILURE"
    UNKNOWN = "UNKNOWN"


class AttributionCategory(StrEnum):
    """Root-cause attribution category for execution outcomes."""

    # Patch-attributable categories
    REGRESSION_INTRODUCED = "REGRESSION_INTRODUCED"
    PATCH_BUILD_SYNTAX_ERROR = "PATCH_BUILD_SYNTAX_ERROR"
    SUSPECTED_PATCH_ATTRIBUTABLE = "SUSPECTED_PATCH_ATTRIBUTABLE"

    # Non-attributable categories (do NOT penalize the patch)
    PRE_EXISTING_BASELINE_FAILURE = "PRE_EXISTING_BASELINE_FAILURE"
    ENVIRONMENTAL_INFRA = "ENVIRONMENTAL_INFRA"
    ENVIRONMENTAL_DEPENDENCY = "ENVIRONMENTAL_DEPENDENCY"
    BASELINE_BUILD_FAILURE = "BASELINE_BUILD_FAILURE"
    DISJOINT_SUBSYSTEM_FAILURE = "DISJOINT_SUBSYSTEM_FAILURE"
    AMBIGUOUS_UNVERIFIED = "AMBIGUOUS_UNVERIFIED"

    # Benign category
    CLEAN_PASS = "CLEAN_PASS"


@dataclass(frozen=True)
class TestResultRecord:
    """Record of an individual test case execution."""

    __test__ = False

    test_id: str
    outcome: str  # "passed", "failed", "error", "skipped"
    failure_message: str | None = None
    stack_trace: str | None = None
    source_file: str | None = None
    duration_s: float = 0.0


@dataclass(frozen=True)
class CIRunReport:
    """Standardized report summarizing a CI execution run."""

    run_id: str
    outcome: CIExecutionOutcome
    exit_code: int | None = None
    duration_s: float = 0.0
    tests_total: int = 0
    tests_passed: int = 0
    tests_failed: int = 0
    tests_skipped: int = 0
    failing_tests: list[TestResultRecord] = field(default_factory=list)
    raw_logs: str = ""
    diagnostic_messages: list[str] = field(default_factory=list)

    @property
    def failed_test_ids(self) -> set[str]:
        """Return the set of unique test identifiers that failed."""
        return {t.test_id for t in self.failing_tests if t.outcome in {"failed", "error"}}


@dataclass(frozen=True)
class AttributedExecutionEvidence:
    """Evidence indicating whether CI failure is attributable to the candidate patch.

    Invariant:
    - is_patch_attributable is False for infra failures, dependency failures,
      and pre-existing baseline failures.
    - is_hard_rejection_candidate is ONLY True when is_patch_attributable is True
      and the outcome is a confirmed TEST_FAILURE or BUILD_FAILURE.
    """

    is_patch_attributable: bool
    candidate_outcome: CIExecutionOutcome
    baseline_outcome: CIExecutionOutcome | None = None
    attribution_category: AttributionCategory = AttributionCategory.AMBIGUOUS_UNVERIFIED
    attribution_reason: str = ""
    newly_failing_tests: list[str] = field(default_factory=list)
    pre_existing_failing_tests: list[str] = field(default_factory=list)
    attribution_confidence: float = 0.0
    is_hard_rejection_candidate: bool = False

    def __post_init__(self) -> None:
        # Enforce conservative invariant: non-attributable failures can never be hard rejections
        if not self.is_patch_attributable and self.is_hard_rejection_candidate:
            raise ValueError(
                "A non-patch-attributable failure cannot be marked as a hard rejection candidate."
            )
