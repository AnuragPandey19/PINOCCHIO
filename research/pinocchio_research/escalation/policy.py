"""Cost-aware escalation policy determining when additional evidence is worth purchasing.

Evaluates:
1. Decision state (halt on ACCEPT / REJECT).
2. Resource budget constraints (per-patch USD and latency caps).
3. Abstention triggers and expected information gain.
4. Infrastructure recovery constraints (prevent repeating identical failed runs).
"""

from __future__ import annotations

from pinocchio.core.decision.models import AbstentionReason, PatchVerdict, SelectiveDecision
from pinocchio_research.escalation.models import (
    EscalationBudget,
    EscalationStopReason,
    VerificationTier,
)


class EscalationPolicy:
    """Policy rules governing when and how to escalate verification tiers."""

    # Target cost envelopes used for pre-escalation budget feasibility checks
    TIER_TARGET_COST_ESTIMATES: dict[VerificationTier, float] = {
        VerificationTier.TIER_1: 0.002,
        VerificationTier.TIER_2: 0.025,
        VerificationTier.TIER_3: 0.120,
    }

    @classmethod
    def evaluate_escalation(
        cls,
        current_tier: VerificationTier,
        decision: SelectiveDecision,
        current_usd_spent: float,
        current_latency_ms: float,
        budget: EscalationBudget,
        materially_different_infra_available: bool = False,
    ) -> tuple[bool, VerificationTier | None, EscalationStopReason | None]:
        """Determine whether to purchase additional evidence and which tier to target."""
        # 1. Stopping Rule: Decisive classification reached
        if decision.verdict in {PatchVerdict.ACCEPT, PatchVerdict.REJECT}:
            return False, None, EscalationStopReason.DECISIVE_CLASSIFICATION

        # 2. Stopping Rule: Maximum preconfigured tier reached
        if current_tier >= budget.max_tier:
            return False, None, EscalationStopReason.MAX_TIER_REACHED

        # 3. Stopping Rule: Hard budget caps reached
        if (
            current_usd_spent >= budget.max_usd_per_patch
            or current_latency_ms >= budget.max_latency_ms_per_patch
        ):
            return False, None, EscalationStopReason.BUDGET_EXHAUSTED

        # 4. Trigger Analysis & Next Tier Target Selection
        reason = decision.abstention_reason
        next_tier: VerificationTier | None = None

        if reason == AbstentionReason.MODALITY_GAP:
            # Missing dynamic execution in Tier 1 -> escalate to Tier 2
            if current_tier < VerificationTier.TIER_2:
                next_tier = VerificationTier.TIER_2
            else:
                return False, None, EscalationStopReason.MAX_TIER_REACHED

        elif reason == AbstentionReason.LOW_CONFIDENCE:
            # Probability lies in middle band -> escalate one tier up
            if current_tier == VerificationTier.TIER_1:
                next_tier = VerificationTier.TIER_2
            elif current_tier == VerificationTier.TIER_2:
                next_tier = VerificationTier.TIER_3

        elif reason == AbstentionReason.EVIDENCE_CONFLICT:
            # CI passed but heavy overfitting flagged -> escalate directly to Tier 3 semantic audit
            if current_tier < VerificationTier.TIER_3:
                next_tier = VerificationTier.TIER_3

        elif reason == AbstentionReason.AMBIGUOUS_EXECUTION:
            # Rule: Do not repeat an identical failed execution.
            # Escalation allowed ONLY if the action materially changes the mechanism
            if materially_different_infra_available and current_tier < VerificationTier.TIER_3:
                next_tier = VerificationTier(current_tier + 1)
            else:
                return False, None, EscalationStopReason.INFRASTRUCTURE_UNRESOLVED

        if next_tier is None or next_tier > budget.max_tier:
            return False, None, EscalationStopReason.MAX_TIER_REACHED

        # 5. Cost-Aware Budget Feasibility Check
        estimated_next_cost = cls.TIER_TARGET_COST_ESTIMATES.get(next_tier, 0.05)
        if (current_usd_spent + estimated_next_cost) > budget.max_usd_per_patch:
            return False, None, EscalationStopReason.BUDGET_EXHAUSTED

        return True, next_tier, None
