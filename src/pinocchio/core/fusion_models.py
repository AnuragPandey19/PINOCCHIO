"""Data models for Phase 4: Grounded Evidence Fusion.

Provides structured representation of:
1. Individual layer contributions (CI, Overfitting, LLM/RAG context).
2. Explicit step-by-step evidence breakdown.
3. Uncalibrated composite soft_score.

CRITICAL INVARIANT:
soft_score in [0.0, 1.0] != P(correct | evidence).
Phase 4 produces interpretable heuristic evidence scores, NOT calibrated probabilities
and NOT final patch verdicts (ACCEPT / REJECT).
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class LayerContribution:
    """Quantitative and qualitative contribution of an evidence layer."""

    layer_name: str
    raw_value: float | None
    normalized_signal: float  # In [0.0, 1.0], where 1.0 is positive, 0.0 is negative
    weight: float  # Effective weight in composite
    weighted_contribution: float
    rationale: str


@dataclass(frozen=True)
class EvidenceBreakdown:
    """Itemized breakdown of all evidence layers in the fusion composite."""

    ci_layer: LayerContribution | None
    overfitting_layer: LayerContribution | None
    llm_rag_layer: LayerContribution | None
    active_layers_count: int
    available_layers: dict[str, bool] = field(default_factory=dict)
    step_by_step_rationale: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class FusedEvidenceReport:
    """Interpretable, uncalibrated composite evidence report from Phase 4 fusion.

    INVARIANTS:
    - soft_score in [0.0, 1.0] is an uncalibrated composite evidence score.
    - is_calibrated is strictly False.
    - Phase 4 never emits patch verdicts (no ACCEPT / REJECT).
    """

    soft_score: float
    breakdown: EvidenceBreakdown
    has_ci_evidence: bool
    is_patch_attributable_regression: bool
    overfitting_score: float | None
    llm_understanding_confidence: float | None
    summary_explanation: str
    available_layers: dict[str, bool] = field(default_factory=dict)
    schema_version: str = "1.0"
    is_calibrated: bool = False

    def __post_init__(self) -> None:
        if not (0.0 <= self.soft_score <= 1.0):
            raise ValueError(f"soft_score must be in [0.0, 1.0], got {self.soft_score}")
        if self.is_calibrated:
            raise ValueError(
                "Phase 4 fused evidence must remain uncalibrated (is_calibrated=False)"
            )
