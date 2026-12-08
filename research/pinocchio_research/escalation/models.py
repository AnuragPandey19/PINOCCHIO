"""Data models for Phase 7: Cost-Aware Escalation Policies.

Defines:
1. VerificationTier: TIER_1 (fast/static), TIER_2 (targeted dynamic), TIER_3 (deep semantic).
2. EscalationStopReason: DECISIVE_CLASSIFICATION, BUDGET_EXHAUSTED, MAX_TIER_REACHED,
   DIMINISHING_RETURNS, INFRASTRUCTURE_UNRESOLVED.
3. EscalationBudget: Per-patch and per-run financial and latency constraints.
4. EscalationStepRecord: Auditable record of an individual tier transition.
5. EscalationResult: Final outcome of an escalation workflow.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import IntEnum, StrEnum

from pinocchio.core.decision.models import AbstentionReason, SelectiveDecision


class VerificationTier(IntEnum):
    """Hierarchical verification tiers with increasing evidence depth."""

    TIER_1 = 1  # Fast economical baseline (static widening, AST heuristics, lightweight LLM)
    TIER_2 = 2  # Targeted dynamic verification (CI execution adapter, cross-encoder rerank)
    TIER_3 = 3  # Deep semantic verification (frontier LLM audit, additional semantic evidence)


class EscalationStopReason(StrEnum):
    """Reason why the escalation process terminated."""

    DECISIVE_CLASSIFICATION = "DECISIVE_CLASSIFICATION"  # Phase 6 yielded ACCEPT or REJECT
    BUDGET_EXHAUSTED = "BUDGET_EXHAUSTED"  # Cost or latency budget reached
    MAX_TIER_REACHED = "MAX_TIER_REACHED"  # Configured maximum tier reached
    DIMINISHING_RETURNS = "DIMINISHING_RETURNS"  # Insufficient probability change |dP| < eps
    INFRASTRUCTURE_UNRESOLVED = "INFRASTRUCTURE_UNRESOLVED"  # Execution failed with no recovery


@dataclass(frozen=True)
class EscalationBudget:
    """Enforced resource constraints per patch and per run."""

    max_usd_per_patch: float = 0.25
    max_latency_ms_per_patch: float = 120_000.0  # 120 seconds
    max_tier: VerificationTier = VerificationTier.TIER_3
    diminishing_returns_epsilon: float = 0.03


@dataclass(frozen=True)
class EscalationStepRecord:
    """Immutable audit trail of an escalation transition for Run Ledger V2."""

    step_index: int
    from_tier: VerificationTier
    to_tier: VerificationTier
    trigger_reason: AbstentionReason
    estimated_cost_before: float | None
    actual_cost_after: float | None
    tokens_spent: int
    latency_ms: float
    pre_decision: SelectiveDecision
    post_decision: SelectiveDecision
    stop_reason: EscalationStopReason | None = None


@dataclass(frozen=True)
class EscalationResult:
    """Final output of the cost-aware escalation process."""

    initial_decision: SelectiveDecision
    final_decision: SelectiveDecision
    final_tier: VerificationTier
    steps_taken: list[EscalationStepRecord] = field(default_factory=list)
    total_tokens_spent: int = 0
    total_usd_spent: float = 0.0
    total_latency_ms: float = 0.0
    stop_reason: EscalationStopReason = EscalationStopReason.DECISIVE_CLASSIFICATION
    was_resolved: bool = False

    @property
    def escalation_occurred(self) -> bool:
        """Return True if at least one escalation step was performed."""
        return len(self.steps_taken) > 0
