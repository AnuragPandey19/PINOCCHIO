"""PINOCCHIO T8 Formal Module Interfaces, Immutable Contracts, and Domain Models (v2.2).

Guarantees:
1. Deep Immutability: Uses MappingProxyType and tuple for collections.
2. Full SHA-256 Hashing: Enforces 64-character lowercase hex hashes.
3. Zero-Leakage View: PrePatchBenchmarkView contains no candidate patch diff, reference patch, or ground truth.
4. Corrected Oracle Semantics: Distinguishes BUG_FIX, REGRESSION_PRESERVATION, REGRESSION_DETECTION, and UNRESOLVED.
5. Deterministic Policy Contracts & Telemetry.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from enum import Enum
from types import MappingProxyType
from typing import Any, Mapping, Optional, Sequence, Tuple


SHA256_HEX_REGEX = re.compile(r"^[0-9a-f]{64}$")


def validate_sha256(digest: str, field_name: str) -> str:
    """Validate that digest is a full 64-hex lowercase SHA-256 string."""
    if not isinstance(digest, str) or not SHA256_HEX_REGEX.match(digest):
        raise ValueError(
            f"Invalid SHA-256 digest for '{field_name}': expected 64-char lowercase hex string, got {digest!r}"
        )
    return digest


class TestStrategy(str, Enum):
    __test__ = False
    BOUNDARY_TESTING = "boundary_testing"
    PROPERTY_BASED = "property_based"
    METAMORPHIC = "metamorphic"
    REGRESSION = "regression"
    DIFFERENTIAL = "differential"
    STATE_TRANSITION = "state_transition"
    EXCEPTION_TESTING = "exception_testing"


class OracleClass(str, Enum):
    CONTRACT_ORACLE = "contract_oracle"
    METAMORPHIC_ORACLE = "metamorphic_oracle"
    DIFFERENTIAL_BASELINE_ORACLE = "differential_baseline_oracle"
    REGRESSION_ORACLE = "regression_oracle"
    HUMAN_VALIDATED_ORACLE = "human_validated_oracle"
    ISSUE_REPRODUCTION_ORACLE = "issue_reproduction_oracle"


class OracleStatus(str, Enum):
    VALIDATED = "validated"
    ORACLE_UNRESOLVED = "oracle_unresolved"
    REJECTED_TEST_DEFECT = "rejected_test_defect"
    REJECTED_SYNTAX_ERROR = "rejected_syntax_error"
    REJECTED_BASELINE_PASS = "rejected_baseline_pass"


class ExecutionOutcome(str, Enum):
    PASS = "pass"
    FAIL = "fail"
    TIMEOUT_CPU = "timeout_cpu"
    TIMEOUT_WALLCLOCK = "timeout_wallclock"
    MEMORY_EXHAUSTION_OOM = "memory_exhaustion_oom"
    SANDBOX_SECURITY_VIOLATION = "sandbox_security_violation"
    CRASH = "crash"
    FLAKY = "flaky"


class TestIntentType(str, Enum):
    __test__ = False
    BUG_FIX = "bug_fix"                                # Expected: Baseline FAIL, Candidate PASS
    REGRESSION_PRESERVATION = "regression_preservation"# Expected: Baseline PASS, Candidate PASS
    REGRESSION_DETECTION = "regression_detection"      # Expected: Baseline PASS, Candidate FAIL (adversarial probe)
    UNRESOLVED = "unresolved"                          # Epistemically ungrounded


class PatchVerdict(str, Enum):
    ACCEPT = "ACCEPT"
    ABSTAIN = "ABSTAIN"
    REJECT = "REJECT"


# --- Pre-Patch Only View (Zero Candidate-Patch Leakage) ---

@dataclass(frozen=True)
class CanonicalTestCase:
    test_id: str
    test_code: str
    assertion_line: int
    is_triggering: bool
    test_code_hash: str

    def __post_init__(self) -> None:
        validate_sha256(self.test_code_hash, "test_code_hash")


@dataclass(frozen=True)
class CanonicalTestBundle:
    instance_id: str
    canonical_tests: Tuple[CanonicalTestCase, ...]
    triggering_test_count: int
    bundle_hash: str

    def __post_init__(self) -> None:
        validate_sha256(self.bundle_hash, "bundle_hash")


@dataclass(frozen=True)
class PrePatchBenchmarkView:
    """Restricted view of benchmark instance containing ONLY pre-patch artifacts.

    Strictly firewalled: patch_diff, candidate-patch files, reference patches,
    and ground-truth labels are physically omitted from this interface.
    """
    instance_id: str
    language: str
    pre_patch_files: Mapping[str, str]
    issue_description: str
    canonical_test_bundle: CanonicalTestBundle

    def __post_init__(self) -> None:
        # Enforce deep immutability on dictionary
        if not isinstance(self.pre_patch_files, MappingProxyType):
            object.__setattr__(self, "pre_patch_files", MappingProxyType(dict(self.pre_patch_files)))


@dataclass(frozen=True)
class BenchmarkInstance:
    """Full benchmark instance used ONLY by Test Execution Engine after freezing."""
    instance_id: str
    dataset_group: str
    language: str
    buggy_commit: str
    patch_diff: str                   # Candidate patch diff (CONFINED TO EXECUTION ENGINE)
    repo_files: Mapping[str, str]
    issue_description: str
    canonical_test_files: Mapping[str, str]

    def __post_init__(self) -> None:
        if not isinstance(self.repo_files, MappingProxyType):
            object.__setattr__(self, "repo_files", MappingProxyType(dict(self.repo_files)))
        if not isinstance(self.canonical_test_files, MappingProxyType):
            object.__setattr__(self, "canonical_test_files", MappingProxyType(dict(self.canonical_test_files)))

    def to_pre_patch_view(self, canonical_bundle: CanonicalTestBundle) -> PrePatchBenchmarkView:
        """Create restricted pre-patch view stripping candidate patch diff."""
        return PrePatchBenchmarkView(
            instance_id=self.instance_id,
            language=self.language,
            pre_patch_files=self.repo_files,
            issue_description=self.issue_description,
            canonical_test_bundle=canonical_bundle,
        )


# --- Adversarial Test & Oracle Definitions ---

@dataclass(frozen=True)
class CandidateAdversarialTest:
    test_id: str
    strategy: TestStrategy
    target_intent: TestIntentType
    oracle_class: OracleClass
    test_code: str
    test_code_hash: str
    generator_version: str

    def __post_init__(self) -> None:
        validate_sha256(self.test_code_hash, "test_code_hash")


@dataclass(frozen=True)
class FrozenTestSuite:
    instance_id: str
    tests: Tuple[CandidateAdversarialTest, ...]
    manifest_sha256: str

    def __post_init__(self) -> None:
        validate_sha256(self.manifest_sha256, "manifest_sha256")


@dataclass(frozen=True)
class ValidatedAdversarialTest:
    test_id: str
    strategy: TestStrategy
    intent_type: TestIntentType
    oracle_class: OracleClass
    oracle_status: OracleStatus
    baseline_result: ExecutionOutcome
    test_code_hash: str
    grounding_justification: str

    def __post_init__(self) -> None:
        validate_sha256(self.test_code_hash, "test_code_hash")


# --- Test Execution Records ---

@dataclass(frozen=True)
class TestExecutionRecord:
    __test__ = False
    test_id: str
    test_code_hash: str
    intent_type: TestIntentType
    oracle_class: OracleClass
    oracle_status: OracleStatus
    baseline_outcome: ExecutionOutcome
    candidate_outcome: ExecutionOutcome
    exit_code: int
    stdout: str
    stderr: str
    cpu_time_seconds: float
    wall_clock_seconds: float
    memory_peak_mb: float
    container_terminated_cleanly: bool
    test_provenance: str

    def __post_init__(self) -> None:
        validate_sha256(self.test_code_hash, "test_code_hash")

    @property
    def is_validated_regression(self) -> bool:
        """True if test is a VALIDATED regression test passing on baseline and failing on candidate."""
        return (
            self.oracle_status == OracleStatus.VALIDATED
            and self.intent_type in (TestIntentType.REGRESSION_PRESERVATION, TestIntentType.REGRESSION_DETECTION)
            and self.baseline_outcome == ExecutionOutcome.PASS
            and self.candidate_outcome == ExecutionOutcome.FAIL
        )

    @property
    def is_validated_bug_fix(self) -> bool:
        """True if test is a VALIDATED bug fix test failing on baseline and passing on candidate."""
        return (
            self.oracle_status == OracleStatus.VALIDATED
            and self.intent_type == TestIntentType.BUG_FIX
            and self.baseline_outcome == ExecutionOutcome.FAIL
            and self.candidate_outcome == ExecutionOutcome.PASS
        )


# --- Evidence Context & Budget Schemas ---

@dataclass(frozen=True)
class EvidenceTokenBreakdown:
    actual_diff_tokens: int
    actual_canon_tokens: int
    actual_adv_tokens: int
    actual_repo_tokens: int
    actual_retained_tokens: int
    max_budget: int
    budget_utilization_ratio: float
    actual_substitution_tokens: int
    total_protected_tokens: int


@dataclass(frozen=True)
class OptimizedContextBundle:
    instance_id: str
    condition: str
    serialized_markdown: str
    retained_evidence_tokens: int
    max_budget: int
    discarded_tokens: int
    retained_chunks_count: int
    protected_chunks_count: int
    overflow_occurred: bool
    overflow_error: Optional[str]
    context_sha256: str
    token_breakdown: EvidenceTokenBreakdown

    def __post_init__(self) -> None:
        validate_sha256(self.context_sha256, "context_sha256")


# --- Comprehensive Run Record & Telemetry ---

@dataclass(frozen=True)
class T8RunRecord:
    run_id: str
    instance_id: str
    condition: str                    # "A", "B", "C", "D"
    repetition: int                   # 1, 2, 3
    verdict: PatchVerdict
    confidence: float
    max_budget: int
    retained_tokens: int
    discarded_tokens: int
    provider_prompt_tokens: int
    provider_completion_tokens: int
    latency_ms: float
    cost_gen_usd: float               # One-time generation cost allocated
    cost_exec_usd: float              # Sandboxed compute execution cost
    cost_jury_usd: float              # Inference cost for this run
    cost_run_total_usd: float
    request_id: str
    prompt_hash: str
    context_hash: str
    timestamp_utc: str

    def __post_init__(self) -> None:
        validate_sha256(self.prompt_hash, "prompt_hash")
        validate_sha256(self.context_hash, "context_hash")


@dataclass(frozen=True)
class T8EvaluationSummary:
    confusion_matrices: Mapping[str, Mapping[str, Mapping[str, int]]]
    metrics_by_condition: Mapping[str, Mapping[str, float]]
    adr_numerator: int                # Detected eligible overfitting patches
    adr_denominator: int              # Total eligible overfitting patches (|D_ovf_eligible|)
    adversarial_detection_rate: float # adr_numerator / adr_denominator
    adr_wilson_ci_95: Tuple[float, float]
    mcnemar_pairwise_tests: Mapping[str, Mapping[str, Any]]
    gee_model_summary: Mapping[str, Any]
    power_post_hoc_assessment: Mapping[str, Any]
    all_runs_verified: bool
