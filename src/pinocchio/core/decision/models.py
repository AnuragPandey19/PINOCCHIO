"""Data models for Phase 6: Selective Classification and Abstention.

Defines:
1. PatchVerdict: ACCEPT, REJECT, ABSTAIN.
   - REJECT: Evidence indicates the patch is incorrect.
   - ACCEPT: Evidence indicates the patch is correct.
   - ABSTAIN: Insufficient or contradictory evidence; defer to human review.
2. AbstentionReason: LOW_CONFIDENCE, EVIDENCE_CONFLICT, MODALITY_GAP, AMBIGUOUS_EXECUTION.
3. DecisionThresholds: (tau_low, tau_high).
4. SelectiveDecision: Structured verdict with explanation and triggers.
5. SelectiveEvaluationReport: Coverage, selective risk, selective accuracy, AURC.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum


class PatchVerdict(StrEnum):
    """Three-way decision outcome under selective classification."""

    ACCEPT = "ACCEPT"  # Evidence indicates the patch is correct (P >= tau_high)
    REJECT = "REJECT"  # Evidence indicates the patch is incorrect (P <= tau_low)
    ABSTAIN = "ABSTAIN"  # Defer to human triage due to uncertainty or conflict


class AbstentionReason(StrEnum):
    """Specific root-cause explaining why the system abstained."""

    LOW_CONFIDENCE = "LOW_CONFIDENCE"  # tau_low < P < tau_high
    STATIC_OVERFIT_SIGNAL = "STATIC_OVERFIT_SIGNAL"  # High static overfitting risk in Tier-1
    DYNAMIC_EVIDENCE_REQUIRED = (
        "DYNAMIC_EVIDENCE_REQUIRED"  # Patch requires dynamic CI confirmation
    )
    EVIDENCE_CONFLICT = "EVIDENCE_CONFLICT"  # CI passed but heavy overfitting detected
    MODALITY_GAP = "MODALITY_GAP"  # Essential evidence modalities unavailable
    AMBIGUOUS_EXECUTION = "AMBIGUOUS_EXECUTION"  # Unverified timeout or infra fault
    INSUFFICIENT_RETRIEVAL_EVIDENCE = (
        "INSUFFICIENT_RETRIEVAL_EVIDENCE"  # Context retrieval was insufficient
    )


@dataclass(frozen=True)
class DecisionThresholds:
    """Frozen decision thresholds learned strictly on calibration data."""

    tau_low: float
    tau_high: float

    def __post_init__(self) -> None:
        if not (0.0 <= self.tau_low < self.tau_high <= 1.0):
            raise ValueError(
                f"Thresholds must satisfy 0.0 <= tau_low < tau_high <= 1.0, "
                f"got tau_low={self.tau_low}, tau_high={self.tau_high}"
            )


@dataclass(frozen=True)
class SelectiveDecision:
    """The final selective decision for a candidate patch."""

    verdict: PatchVerdict
    p_correct: float
    uncalibrated_soft_score: float
    thresholds: DecisionThresholds
    abstention_reason: AbstentionReason | None = None
    structural_trigger_fired: bool = False
    explanation: str = ""

    def __post_init__(self) -> None:
        if self.verdict == PatchVerdict.ABSTAIN and self.abstention_reason is None:
            raise ValueError("An ABSTAIN verdict must have an explicit abstention_reason.")
        if self.verdict != PatchVerdict.ABSTAIN and self.abstention_reason is not None:
            raise ValueError("A non-ABSTAIN verdict cannot carry an abstention_reason.")


@dataclass(frozen=True)
class RiskCoveragePoint:
    """Operating point on the Risk-Coverage (RC) trade-off curve."""

    coverage: float
    selective_risk: float
    selective_accuracy: float
    tau_low: float
    tau_high: float


@dataclass(frozen=True)
class SelectiveEvaluationReport:
    """Empirical evaluation of selective classification on held-out test data."""

    total_samples: int
    accept_count: int
    reject_count: int
    abstain_count: int
    coverage: float
    selective_accuracy: float
    selective_risk: float
    aurc: float  # Area under the risk-coverage curve
    thresholds: DecisionThresholds
    abstention_breakdown: dict[str, int] = field(default_factory=dict)
    rc_curve: list[RiskCoveragePoint] = field(default_factory=list)
    evaluation_notes: list[str] = field(default_factory=list)
