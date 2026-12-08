"""Decision policy implementing selective classification with structural overrides.

Rules:
1. Structural triggers (evidence conflict, modality gap, ambiguous execution)
   can override high probability and force ABSTAIN.
2. Otherwise:
   - P >= tau_high -> ACCEPT (evidence indicates patch is correct)
   - P <= tau_low  -> REJECT (evidence indicates patch is incorrect)
   - tau_low < P < tau_high -> ABSTAIN (LOW_CONFIDENCE)
"""

from __future__ import annotations

from pinocchio.core.calibration_models import CalibratedPrediction
from pinocchio.core.decision.models import (
    AbstentionReason,
    DecisionThresholds,
    PatchVerdict,
    SelectiveDecision,
)
from pinocchio.core.fusion_models import FusedEvidenceReport


class DecisionPolicy:
    """Evaluates calibrated predictions and structural triggers against frozen thresholds."""

    def __init__(self, thresholds: DecisionThresholds) -> None:
        self.thresholds = thresholds

    def decide(
        self,
        calibrated_prediction: CalibratedPrediction,
        fused_report: FusedEvidenceReport | None = None,
    ) -> SelectiveDecision:
        """Apply selective decision policy with structural abstention checks."""
        p = calibrated_prediction.p_correct
        soft = calibrated_prediction.uncalibrated_soft_score

        # 1. Structural Abstention Trigger Checks
        if fused_report is not None:
            bd = fused_report.breakdown
            # Check A: Evidence Conflict (CI passed, but heavy overfitting signals detected)
            has_ci = fused_report.has_ci_evidence
            ci_passed = (
                has_ci
                and not fused_report.is_patch_attributable_regression
                and bd is not None
                and bd.ci_layer is not None
                and bd.ci_layer.normalized_signal == 1.0
            )
            overfit_score = fused_report.overfitting_score or 0.0

            if ci_passed and overfit_score >= 0.70:
                return SelectiveDecision(
                    verdict=PatchVerdict.ABSTAIN,
                    p_correct=p,
                    uncalibrated_soft_score=soft,
                    thresholds=self.thresholds,
                    abstention_reason=AbstentionReason.EVIDENCE_CONFLICT,
                    structural_trigger_fired=True,
                    explanation=(
                        f"Structural override: CI passed cleanly but heavy overfitting detected "
                        f"(score={overfit_score:.2f} >= 0.70). Abstained due to conflict."
                    ),
                )

            # Check B: Ambiguous Execution (Unverified timeout / non-attributable infra)
            if (
                has_ci
                and bd is not None
                and bd.ci_layer is not None
                and bd.ci_layer.normalized_signal == 0.50
                and "non-attributable" in bd.ci_layer.rationale.lower()
                and (self.thresholds.tau_low <= p <= self.thresholds.tau_high)
            ):
                return SelectiveDecision(
                    verdict=PatchVerdict.ABSTAIN,
                    p_correct=p,
                    uncalibrated_soft_score=soft,
                    thresholds=self.thresholds,
                    abstention_reason=AbstentionReason.AMBIGUOUS_EXECUTION,
                    structural_trigger_fired=True,
                    explanation=(
                        "Structural override: Execution outcome was ambiguous or non-attributable "
                        "(e.g., timeout or infrastructure fault)."
                    ),
                )

            # Check C: Modality Gap (Both CI and Overfitting absent, leaving only ungrounded signal)
            avail = fused_report.available_layers
            if not avail.get("ci", False) and not avail.get("overfitting", False):
                return SelectiveDecision(
                    verdict=PatchVerdict.ABSTAIN,
                    p_correct=p,
                    uncalibrated_soft_score=soft,
                    thresholds=self.thresholds,
                    abstention_reason=AbstentionReason.MODALITY_GAP,
                    structural_trigger_fired=True,
                    explanation=(
                        "Structural override: Neither CI execution nor overfitting analysis was "
                        "available. Abstained due to essential evidence modality gap."
                    ),
                )

        # 2. Probability-based Threshold Decisions
        if p >= self.thresholds.tau_high:
            return SelectiveDecision(
                verdict=PatchVerdict.ACCEPT,
                p_correct=p,
                uncalibrated_soft_score=soft,
                thresholds=self.thresholds,
                abstention_reason=None,
                structural_trigger_fired=False,
                explanation=(
                    f"Calibrated probability P={p:.3f} >= tau_high "
                    f"({self.thresholds.tau_high:.3f}). Evidence indicates patch is correct."
                ),
            )

        if p <= self.thresholds.tau_low:
            return SelectiveDecision(
                verdict=PatchVerdict.REJECT,
                p_correct=p,
                uncalibrated_soft_score=soft,
                thresholds=self.thresholds,
                abstention_reason=None,
                structural_trigger_fired=False,
                explanation=(
                    f"Calibrated probability P={p:.3f} <= tau_low ({self.thresholds.tau_low:.3f}). "
                    "Evidence indicates the patch is incorrect."
                ),
            )

        # 3. Middle-band Aleatoric Uncertainty
        overfit_val = (
            fused_report.overfitting_score
            if fused_report is not None and fused_report.overfitting_score is not None
            else 0.0
        )
        has_heavy_static_overfit = (
            fused_report is not None
            and not fused_report.has_ci_evidence
            and overfit_val >= 0.50
        )
        if has_heavy_static_overfit:
            abs_reason = AbstentionReason.STATIC_OVERFIT_SIGNAL
            abs_expl = (
                f"Calibrated estimate P={p:.3f} lies in uncertainty band "
                f"({self.thresholds.tau_low:.3f}, {self.thresholds.tau_high:.3f}) with "
                f"static overfitting signal (score={overfit_val:.2f} >= 0.50) "
                "and no dynamic CI. Abstained under STATIC_OVERFIT_SIGNAL; recommended "
                "escalation: Tier-2 CI execution or human triage."
            )
        else:
            abs_reason = AbstentionReason.LOW_CONFIDENCE
            abs_expl = (
                f"Calibrated estimate P={p:.3f} lies in uncertainty band "
                f"({self.thresholds.tau_low:.3f}, {self.thresholds.tau_high:.3f}). "
                "Evidence is insufficient to cross decision thresholds; recommended "
                "escalation: Tier-2 CI execution or human triage."
            )

        return SelectiveDecision(
            verdict=PatchVerdict.ABSTAIN,
            p_correct=p,
            uncalibrated_soft_score=soft,
            thresholds=self.thresholds,
            abstention_reason=abs_reason,
            structural_trigger_fired=False,
            explanation=abs_expl,
        )
