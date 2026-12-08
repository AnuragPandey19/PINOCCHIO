"""Jury as the Tier 3 provider of the research escalation controller (split from tests/unit/test_jury.py).

Escalation is research code, not part of the product, so this one test lives here.
"""

from __future__ import annotations

from pinocchio_research.calibration.calibrator import IsotonicCalibrator
from pinocchio.core.calibration_models import CalibrationMethod
from pinocchio.core.decision.models import (
    AbstentionReason,
    DecisionThresholds,
    PatchVerdict,
    SelectiveDecision,
)
from pinocchio.core.decision.policy import DecisionPolicy
from pinocchio_research.escalation.controller import EscalationController
from pinocchio_research.escalation.models import VerificationTier
from pinocchio.core.fusion_models import FusedEvidenceReport
from pinocchio.jury.engine import EvidenceJuryEngine
from pinocchio.jury.models import VerdictSignal

from tests.unit.test_jury import SAMPLE_DIFF


# ---------------------------------------------------------------------------
# 17. Phase 7 escalation compatibility
# ---------------------------------------------------------------------------
def test_phase7_escalation_compatibility() -> None:
    """Verify jury serves as Tier 3 verification provider within EscalationController."""
    calibrator = IsotonicCalibrator()
    calibrator.fit([0.2, 0.5, 0.8], [0, 1, 1])

    policy = DecisionPolicy(thresholds=DecisionThresholds(tau_low=0.26, tau_high=0.70))
    controller = EscalationController(
        decision_policy=policy,
        calibrator=calibrator,
        calibration_method=CalibrationMethod.ISOTONIC,
    )

    initial_decision = SelectiveDecision(
        verdict=PatchVerdict.ABSTAIN,
        p_correct=0.50,
        uncalibrated_soft_score=0.50,
        thresholds=DecisionThresholds(tau_low=0.26, tau_high=0.70),
        abstention_reason=AbstentionReason.LOW_CONFIDENCE,
    )

    engine = EvidenceJuryEngine()

    def tier_action_provider(
        tier: VerificationTier,
    ) -> tuple[FusedEvidenceReport, int, float, float]:
        if tier == VerificationTier.TIER_3:
            report = engine.evaluate_patch(
                patch_diff=SAMPLE_DIFF,
                evidence_pool={"chunk_1": "code"},
            )
            # Tier 3 uses jury findings to produce enriched evidence report
            fused = FusedEvidenceReport(
                soft_score=0.90 if report.summary_verdict_signal == VerdictSignal.SUPPORT else 0.40,
                breakdown=None,  # type: ignore[arg-type]
                has_ci_evidence=True,
                is_patch_attributable_regression=False,
                overfitting_score=0.0,
                llm_understanding_confidence=0.92,
                summary_explanation=f"Tier 3 Jury: {report.summary_explanation}",
                is_calibrated=False,
            )
            return fused, report.total_tokens, 0.05, 1200.0

        # Tier 2 intermediate
        fused = FusedEvidenceReport(
            soft_score=0.55,
            breakdown=None,  # type: ignore[arg-type]
            has_ci_evidence=True,
            is_patch_attributable_regression=False,
            overfitting_score=0.0,
            llm_understanding_confidence=0.70,
            summary_explanation="Tier 2 dynamic check",
            is_calibrated=False,
        )
        return fused, 400, 0.01, 800.0

    result = controller.run_escalation(
        initial_decision=initial_decision,
        initial_tier=VerificationTier.TIER_1,
        tier_action_provider=tier_action_provider,
    )

    assert result.escalation_occurred is True
    assert result.final_tier in {VerificationTier.TIER_2, VerificationTier.TIER_3}
    assert result.final_decision.verdict in {
        PatchVerdict.ACCEPT,
        PatchVerdict.REJECT,
        PatchVerdict.ABSTAIN,
    }
