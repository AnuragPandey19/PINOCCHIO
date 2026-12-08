"""Controller coordinating cost-aware escalation transitions and re-verification.

Orchestrates:
1. Evaluating EscalationPolicy rules.
2. Acquiring additional evidence for escalated tiers.
3. Re-fusing evidence (Phase 4), re-calibrating (Phase 5), and re-deciding (Phase 6).
4. Monitoring diminishing returns and recording immutable step records.
"""

from __future__ import annotations

from collections.abc import Callable

from pinocchio_research.calibration.calibrator import BaseCalibrator
from pinocchio.core.calibration_models import CalibrationMethod
from pinocchio_research.calibration.pipeline import CalibrationPipeline
from pinocchio.core.decision.models import AbstentionReason, PatchVerdict, SelectiveDecision
from pinocchio.core.decision.policy import DecisionPolicy
from pinocchio_research.escalation.models import (
    EscalationBudget,
    EscalationResult,
    EscalationStepRecord,
    EscalationStopReason,
    VerificationTier,
)
from pinocchio_research.escalation.policy import EscalationPolicy
from pinocchio_research.fusion.engine import GroundedEvidenceFusionEngine
from pinocchio.core.fusion_models import FusedEvidenceReport


class EscalationController:
    """Manages the lifecycle of iterative tier escalation for ambiguous patches."""

    def __init__(
        self,
        decision_policy: DecisionPolicy,
        calibrator: BaseCalibrator,
        calibration_method: CalibrationMethod,
        fusion_engine: GroundedEvidenceFusionEngine | None = None,
        budget: EscalationBudget | None = None,
    ) -> None:
        self.decision_policy = decision_policy
        self.calibrator = calibrator
        self.calibration_method = calibration_method
        self.fusion_engine = fusion_engine or GroundedEvidenceFusionEngine()
        self.budget = budget or EscalationBudget()

    def run_escalation(
        self,
        initial_decision: SelectiveDecision,
        initial_tier: VerificationTier = VerificationTier.TIER_1,
        tier_action_provider: Callable[
            [VerificationTier],
            tuple[FusedEvidenceReport, int, float, float],
        ]
        | None = None,
        materially_different_infra_available: bool = False,
    ) -> EscalationResult:
        """Run cost-aware escalation until a decisive classification or stop condition."""
        current_decision = initial_decision
        current_tier = initial_tier
        steps: list[EscalationStepRecord] = []
        total_tokens = 0
        total_usd = 0.0
        total_latency = 0.0
        stop_reason = EscalationStopReason.DECISIVE_CLASSIFICATION

        step_idx = 0
        while True:
            should_esc, next_tier, reason = EscalationPolicy.evaluate_escalation(
                current_tier=current_tier,
                decision=current_decision,
                current_usd_spent=total_usd,
                current_latency_ms=total_latency,
                budget=self.budget,
                materially_different_infra_available=materially_different_infra_available,
            )

            if not should_esc or next_tier is None:
                stop_reason = reason or EscalationStopReason.DECISIVE_CLASSIFICATION
                break

            step_idx += 1
            est_cost = EscalationPolicy.TIER_TARGET_COST_ESTIMATES.get(next_tier, 0.05)

            # Acquire new evidence for the targeted tier
            if tier_action_provider is not None:
                new_fused_report, tokens, usd, lat = tier_action_provider(next_tier)
            else:
                # Default mock progression for testing
                new_fused_report = FusedEvidenceReport(
                    soft_score=min(1.0, current_decision.uncalibrated_soft_score + 0.15),
                    breakdown=None,  # type: ignore[arg-type]
                    has_ci_evidence=True,
                    is_patch_attributable_regression=False,
                    overfitting_score=0.0,
                    llm_understanding_confidence=0.90,
                    summary_explanation="Escalated evidence",
                    is_calibrated=False,
                )
                tokens = 800
                usd = est_cost
                lat = 2500.0

            # Re-calibrate and re-decide with the new evidence
            calib_pred = CalibrationPipeline.calibrate_prediction(
                fused_report=new_fused_report,
                calibrator=self.calibrator,
                method=self.calibration_method,
            )
            post_decision = self.decision_policy.decide(
                calibrated_prediction=calib_pred,
                fused_report=new_fused_report,
            )

            # Check for Diminishing Returns guard: |dP| < epsilon and still ABSTAIN
            dp = abs(post_decision.p_correct - current_decision.p_correct)
            is_diminishing = (
                post_decision.verdict == PatchVerdict.ABSTAIN
                and dp < self.budget.diminishing_returns_epsilon
            )

            current_step_stop: EscalationStopReason | None = None
            if post_decision.verdict in {PatchVerdict.ACCEPT, PatchVerdict.REJECT}:
                current_step_stop = EscalationStopReason.DECISIVE_CLASSIFICATION
            elif is_diminishing:
                current_step_stop = EscalationStopReason.DIMINISHING_RETURNS

            trig_reason = current_decision.abstention_reason or AbstentionReason.LOW_CONFIDENCE
            step_rec = EscalationStepRecord(
                step_index=step_idx,
                from_tier=current_tier,
                to_tier=next_tier,
                trigger_reason=trig_reason,
                estimated_cost_before=est_cost,
                actual_cost_after=usd,
                tokens_spent=tokens,
                latency_ms=lat,
                pre_decision=current_decision,
                post_decision=post_decision,
                stop_reason=current_step_stop,
            )
            steps.append(step_rec)

            total_tokens += tokens
            total_usd += usd
            total_latency += lat
            current_tier = next_tier
            current_decision = post_decision

            if current_step_stop is not None:
                stop_reason = current_step_stop
                break

        was_resolved = current_decision.verdict in {PatchVerdict.ACCEPT, PatchVerdict.REJECT}
        return EscalationResult(
            initial_decision=initial_decision,
            final_decision=current_decision,
            final_tier=current_tier,
            steps_taken=steps,
            total_tokens_spent=total_tokens,
            total_usd_spent=round(total_usd, 6),
            total_latency_ms=round(total_latency, 2),
            stop_reason=stop_reason,
            was_resolved=was_resolved,
        )
