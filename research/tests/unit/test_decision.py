"""Unit tests for Phase 6: Selective Classification and Abstention.

Verifies:
1. Three-way decision space: ACCEPT, REJECT, ABSTAIN.
2. Structural triggers override probability (e.g. CI PASS + heavy overfitting -> ABSTAIN).
3. Abstention reasons: LOW_CONFIDENCE, EVIDENCE_CONFLICT, MODALITY_GAP, AMBIGUOUS_EXECUTION.
4. Threshold optimization strictly on calibration data.
5. Selective evaluation metrics: Coverage, Selective Risk, Selective Accuracy, AURC.
6. Bounds and post-init invariants on thresholds and decisions.
"""

from __future__ import annotations

import pytest

from pinocchio.core.calibration_models import CalibratedPrediction, CalibrationMethod
from pinocchio.core.decision.models import (
    AbstentionReason,
    DecisionThresholds,
    PatchVerdict,
    SelectiveDecision,
)
from pinocchio.core.decision.policy import DecisionPolicy
from pinocchio_research.decision.evaluation import SelectiveClassificationEvaluator
from pinocchio_research.decision.optimizer import ThresholdOptimizer
from pinocchio.core.fusion_models import EvidenceBreakdown, FusedEvidenceReport, LayerContribution


def test_decision_thresholds_invariants() -> None:
    """Verify DecisionThresholds enforces tau_low < tau_high in [0, 1]."""
    valid = DecisionThresholds(tau_low=0.25, tau_high=0.80)
    assert valid.tau_low == 0.25
    assert valid.tau_high == 0.80

    with pytest.raises(ValueError, match="Thresholds must satisfy"):
        DecisionThresholds(tau_low=0.85, tau_high=0.30)

    with pytest.raises(ValueError, match="Thresholds must satisfy"):
        DecisionThresholds(tau_low=-0.1, tau_high=0.8)


def test_selective_decision_invariants() -> None:
    """Verify SelectiveDecision requires abstention_reason iff verdict == ABSTAIN."""
    thresh = DecisionThresholds(tau_low=0.30, tau_high=0.85)

    # ABSTAIN without reason must fail
    with pytest.raises(ValueError, match="An ABSTAIN verdict must have an explicit"):
        SelectiveDecision(
            verdict=PatchVerdict.ABSTAIN,
            p_correct=0.55,
            uncalibrated_soft_score=0.50,
            thresholds=thresh,
            abstention_reason=None,
        )

    # ACCEPT with reason must fail
    with pytest.raises(ValueError, match="A non-ABSTAIN verdict cannot carry"):
        SelectiveDecision(
            verdict=PatchVerdict.ACCEPT,
            p_correct=0.92,
            uncalibrated_soft_score=0.90,
            thresholds=thresh,
            abstention_reason=AbstentionReason.LOW_CONFIDENCE,
        )


def test_policy_standard_probability_decisions() -> None:
    """Verify standard probability threshold decisions without structural triggers."""
    policy = DecisionPolicy(DecisionThresholds(tau_low=0.30, tau_high=0.85))

    # Case 1: High probability -> ACCEPT
    pred_high = CalibratedPrediction(
        uncalibrated_soft_score=0.88,
        p_correct=0.92,
        calibration_method=CalibrationMethod.PLATT_SIGMOID,
    )
    dec_accept = policy.decide(pred_high)
    assert dec_accept.verdict == PatchVerdict.ACCEPT
    assert not dec_accept.structural_trigger_fired
    assert dec_accept.abstention_reason is None

    # Case 2: Low probability -> REJECT
    pred_low = CalibratedPrediction(
        uncalibrated_soft_score=0.20,
        p_correct=0.18,
        calibration_method=CalibrationMethod.PLATT_SIGMOID,
    )
    dec_reject = policy.decide(pred_low)
    assert dec_reject.verdict == PatchVerdict.REJECT
    assert not dec_reject.structural_trigger_fired

    # Case 3: Middle band -> ABSTAIN (LOW_CONFIDENCE)
    pred_mid = CalibratedPrediction(
        uncalibrated_soft_score=0.55,
        p_correct=0.58,
        calibration_method=CalibrationMethod.PLATT_SIGMOID,
    )
    dec_abstain = policy.decide(pred_mid)
    assert dec_abstain.verdict == PatchVerdict.ABSTAIN
    assert dec_abstain.abstention_reason == AbstentionReason.LOW_CONFIDENCE


def test_structural_trigger_evidence_conflict_overrides_high_probability() -> None:
    """CRITICAL: CI PASS + heavy overfitting MUST override high probability and force ABSTAIN."""
    policy = DecisionPolicy(DecisionThresholds(tau_low=0.30, tau_high=0.85))

    # High calibrated probability (e.g. 0.94)
    pred = CalibratedPrediction(
        uncalibrated_soft_score=0.85,
        p_correct=0.94,
        calibration_method=CalibrationMethod.ISOTONIC,
    )

    # Fused report has CI PASS, but heavy overfitting heuristic score = 0.85
    ci_layer = LayerContribution(
        layer_name="ci",
        raw_value=1.0,
        normalized_signal=1.0,
        weight=0.45,
        weighted_contribution=0.45,
        rationale="CI passed cleanly",
    )
    fused_report = FusedEvidenceReport(
        soft_score=0.85,
        breakdown=EvidenceBreakdown(
            ci_layer=ci_layer,
            overfitting_layer=None,
            llm_rag_layer=None,
            active_layers_count=1,
            available_layers={"ci": True, "overfitting": True, "llm_rag": False},
        ),
        has_ci_evidence=True,
        is_patch_attributable_regression=False,
        overfitting_score=0.85,  # Heavy overfitting! >= 0.70
        llm_understanding_confidence=0.80,
        summary_explanation="Test",
        available_layers={"ci": True, "overfitting": True, "llm_rag": False},
        is_calibrated=False,
    )

    decision = policy.decide(pred, fused_report=fused_report)

    # Overridden to ABSTAIN despite P=0.94
    assert decision.verdict == PatchVerdict.ABSTAIN
    assert decision.structural_trigger_fired
    assert decision.abstention_reason == AbstentionReason.EVIDENCE_CONFLICT
    assert "heavy overfitting detected" in decision.explanation


def test_structural_trigger_modality_gap() -> None:
    """Verify missing essential modalities (both CI and Overfitting absent) triggers ABSTAIN."""
    policy = DecisionPolicy(DecisionThresholds(tau_low=0.30, tau_high=0.85))

    pred = CalibratedPrediction(
        uncalibrated_soft_score=0.88,
        p_correct=0.89,
        calibration_method=CalibrationMethod.PLATT_SIGMOID,
    )
    # Neither CI nor overfitting was available
    fused_report = FusedEvidenceReport(
        soft_score=0.88,
        breakdown=EvidenceBreakdown(
            ci_layer=None,
            overfitting_layer=None,
            llm_rag_layer=None,
            active_layers_count=1,
            available_layers={"ci": False, "overfitting": False, "llm_rag": True},
        ),
        has_ci_evidence=False,
        is_patch_attributable_regression=False,
        overfitting_score=None,
        llm_understanding_confidence=0.88,
        summary_explanation="Test",
        available_layers={"ci": False, "overfitting": False, "llm_rag": True},
        is_calibrated=False,
    )

    decision = policy.decide(pred, fused_report=fused_report)
    assert decision.verdict == PatchVerdict.ABSTAIN
    assert decision.structural_trigger_fired
    assert decision.abstention_reason == AbstentionReason.MODALITY_GAP


def test_threshold_optimizer_on_calibration_data() -> None:
    """Verify ThresholdOptimizer learns valid DecisionThresholds on calibration data."""
    calib_probs = [0.1, 0.15, 0.25, 0.45, 0.55, 0.80, 0.90, 0.95]
    calib_labels = [0, 0, 0, 0, 1, 1, 1, 1]

    thresholds = ThresholdOptimizer.optimize(
        calib_probs=calib_probs,
        calib_labels=calib_labels,
        max_acceptable_risk=0.10,
    )

    assert isinstance(thresholds, DecisionThresholds)
    assert 0.0 <= thresholds.tau_low < thresholds.tau_high <= 1.0


def test_selective_classification_evaluator_metrics() -> None:
    """Verify evaluation of coverage, selective accuracy, risk, and RC curve."""
    thresholds = DecisionThresholds(tau_low=0.30, tau_high=0.80)

    # 4 decisions: 1 correct ACCEPT, 1 correct REJECT, 1 incorrect ACCEPT, 1 ABSTAIN
    decisions = [
        SelectiveDecision(
            verdict=PatchVerdict.ACCEPT,
            p_correct=0.90,
            uncalibrated_soft_score=0.85,
            thresholds=thresholds,
        ),
        SelectiveDecision(
            verdict=PatchVerdict.REJECT,
            p_correct=0.10,
            uncalibrated_soft_score=0.15,
            thresholds=thresholds,
        ),
        SelectiveDecision(
            verdict=PatchVerdict.ACCEPT,
            p_correct=0.85,
            uncalibrated_soft_score=0.80,
            thresholds=thresholds,
        ),
        SelectiveDecision(
            verdict=PatchVerdict.ABSTAIN,
            p_correct=0.55,
            uncalibrated_soft_score=0.50,
            thresholds=thresholds,
            abstention_reason=AbstentionReason.LOW_CONFIDENCE,
        ),
    ]
    ground_truth = [1, 0, 0, 1]  # Sample 3 is incorrect ACCEPT (False Accept)
    calib_probs = [0.90, 0.10, 0.85, 0.55]

    report = SelectiveClassificationEvaluator.evaluate(
        decisions=decisions,
        ground_truth=ground_truth,
        thresholds=thresholds,
        all_calibrated_probs=calib_probs,
    )

    assert report.total_samples == 4
    assert report.accept_count == 2
    assert report.reject_count == 1
    assert report.abstain_count == 1

    # Coverage: 3 decided / 4 = 75.0%
    assert report.coverage == pytest.approx(0.75, abs=1e-4)

    # Decided = [Accept(y=1), Reject(y=0), Accept(y=0)] -> 2 correct out of 3 -> Acc = 2/3 = 66.67%
    assert report.selective_accuracy == pytest.approx(0.6667, abs=0.01)
    assert report.selective_risk == pytest.approx(0.3333, abs=0.01)

    # Abstention breakdown
    assert report.abstention_breakdown[AbstentionReason.LOW_CONFIDENCE.value] == 1
    assert len(report.rc_curve) > 0
    assert 0.0 <= report.aurc <= 1.0
