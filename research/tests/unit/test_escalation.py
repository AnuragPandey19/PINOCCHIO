"""Unit tests for Phase 7: Cost-Aware Escalation Policies.

Verifies:
1. EscalationPolicy stopping rules (decisive classification, budget caps, max tier).
2. Trigger-based tier selection (modality gap -> Tier 2, evidence conflict -> Tier 3).
3. Ambiguous execution recovery condition (only escalate if materially different infra).
4. EscalationController lifecycle and diminishing-returns guard.
5. Audit trail records (EscalationStepRecord) for Run Ledger V2.
6. EscalationEvaluator metrics: Resolution Rate, Escalation Efficiency, Cost per Resolution,
   and empirical Cost Reduction vs fixed-tier baselines.
"""

from __future__ import annotations

import pytest

from pinocchio_research.calibration.calibrator import PlattSigmoidCalibrator
from pinocchio.core.calibration_models import CalibrationMethod
from pinocchio.core.decision.models import (
    AbstentionReason,
    DecisionThresholds,
    PatchVerdict,
    SelectiveDecision,
)
from pinocchio.core.decision.policy import DecisionPolicy
from pinocchio_research.escalation.models import (
    EscalationBudget,
    EscalationResult,
    EscalationStepRecord,
    EscalationStopReason,
    VerificationTier,
)
from pinocchio_research.escalation.controller import EscalationController
from pinocchio_research.escalation.evaluation import EscalationEvaluator
from pinocchio_research.escalation.policy import EscalationPolicy
from pinocchio.core.fusion_models import FusedEvidenceReport


def test_escalation_policy_decisive_classification_halts() -> None:
    """Verify that an initial ACCEPT or REJECT decision immediately halts escalation."""
    thresh = DecisionThresholds(tau_low=0.30, tau_high=0.85)
    dec_accept = SelectiveDecision(
        verdict=PatchVerdict.ACCEPT,
        p_correct=0.92,
        uncalibrated_soft_score=0.90,
        thresholds=thresh,
    )
    budget = EscalationBudget()

    should_esc, next_tier, stop_reason = EscalationPolicy.evaluate_escalation(
        current_tier=VerificationTier.TIER_1,
        decision=dec_accept,
        current_usd_spent=0.002,
        current_latency_ms=100.0,
        budget=budget,
    )

    assert not should_esc
    assert next_tier is None
    assert stop_reason == EscalationStopReason.DECISIVE_CLASSIFICATION


def test_escalation_policy_trigger_based_tier_selection() -> None:
    """Verify modality gap routes to Tier 2, and evidence conflict routes to Tier 3."""
    thresh = DecisionThresholds(tau_low=0.30, tau_high=0.85)
    budget = EscalationBudget()

    # Case 1: Modality Gap at Tier 1 -> Tier 2
    dec_gap = SelectiveDecision(
        verdict=PatchVerdict.ABSTAIN,
        p_correct=0.50,
        uncalibrated_soft_score=0.50,
        thresholds=thresh,
        abstention_reason=AbstentionReason.MODALITY_GAP,
    )
    should_esc, next_tier, _ = EscalationPolicy.evaluate_escalation(
        current_tier=VerificationTier.TIER_1,
        decision=dec_gap,
        current_usd_spent=0.002,
        current_latency_ms=100.0,
        budget=budget,
    )
    assert should_esc
    assert next_tier == VerificationTier.TIER_2

    # Case 2: Evidence Conflict at Tier 1 -> Tier 3 (deep semantic audit)
    dec_conflict = SelectiveDecision(
        verdict=PatchVerdict.ABSTAIN,
        p_correct=0.94,
        uncalibrated_soft_score=0.85,
        thresholds=thresh,
        abstention_reason=AbstentionReason.EVIDENCE_CONFLICT,
        structural_trigger_fired=True,
    )
    should_esc, next_tier, _ = EscalationPolicy.evaluate_escalation(
        current_tier=VerificationTier.TIER_1,
        decision=dec_conflict,
        current_usd_spent=0.002,
        current_latency_ms=100.0,
        budget=budget,
    )
    assert should_esc
    assert next_tier == VerificationTier.TIER_3


def test_escalation_policy_ambiguous_execution_infrastructure_rule() -> None:
    """Verify identical failed executions are NOT repeated unless infra is materially changed."""
    thresh = DecisionThresholds(tau_low=0.30, tau_high=0.85)
    budget = EscalationBudget()
    dec_infra = SelectiveDecision(
        verdict=PatchVerdict.ABSTAIN,
        p_correct=0.50,
        uncalibrated_soft_score=0.50,
        thresholds=thresh,
        abstention_reason=AbstentionReason.AMBIGUOUS_EXECUTION,
        structural_trigger_fired=True,
    )

    # Identical runner/env -> DO NOT ESCALATE
    should_esc, _, stop_reason = EscalationPolicy.evaluate_escalation(
        current_tier=VerificationTier.TIER_1,
        decision=dec_infra,
        current_usd_spent=0.002,
        current_latency_ms=500.0,
        budget=budget,
        materially_different_infra_available=False,
    )
    assert not should_esc
    assert stop_reason == EscalationStopReason.INFRASTRUCTURE_UNRESOLVED

    # Materially different recovery strategy available -> ALLOW ESCALATION
    should_esc_rec, next_tier, _ = EscalationPolicy.evaluate_escalation(
        current_tier=VerificationTier.TIER_1,
        decision=dec_infra,
        current_usd_spent=0.002,
        current_latency_ms=500.0,
        budget=budget,
        materially_different_infra_available=True,
    )
    assert should_esc_rec
    assert next_tier == VerificationTier.TIER_2


def test_escalation_policy_budget_cap_enforcement() -> None:
    """Verify that exceeding budget cap halts escalation with BUDGET_EXHAUSTED."""
    thresh = DecisionThresholds(tau_low=0.30, tau_high=0.85)
    budget = EscalationBudget(max_usd_per_patch=0.03)  # Tight budget
    dec_mid = SelectiveDecision(
        verdict=PatchVerdict.ABSTAIN,
        p_correct=0.55,
        uncalibrated_soft_score=0.50,
        thresholds=thresh,
        abstention_reason=AbstentionReason.LOW_CONFIDENCE,
    )

    should_esc, _, stop_reason = EscalationPolicy.evaluate_escalation(
        current_tier=VerificationTier.TIER_1,
        decision=dec_mid,
        current_usd_spent=0.028,  # Next tier estimate ($0.025) would exceed $0.03
        current_latency_ms=1000.0,
        budget=budget,
    )
    assert not should_esc
    assert stop_reason == EscalationStopReason.BUDGET_EXHAUSTED


def test_escalation_controller_successful_resolution() -> None:
    """Verify controller executes escalation, updates decision, and records audit trail."""
    thresh = DecisionThresholds(tau_low=0.30, tau_high=0.85)
    policy = DecisionPolicy(thresh)
    calibrator = PlattSigmoidCalibrator()
    calibrator.fit([0.2, 0.8], [0, 1])

    controller = EscalationController(
        decision_policy=policy,
        calibrator=calibrator,
        calibration_method=CalibrationMethod.PLATT_SIGMOID,
        budget=EscalationBudget(max_tier=VerificationTier.TIER_2),
    )

    initial_dec = SelectiveDecision(
        verdict=PatchVerdict.ABSTAIN,
        p_correct=0.50,
        uncalibrated_soft_score=0.50,
        thresholds=thresh,
        abstention_reason=AbstentionReason.MODALITY_GAP,
    )

    # Provider returning decisive Tier 2 evidence
    def tier2_provider(tier: VerificationTier) -> tuple[FusedEvidenceReport, int, float, float]:
        assert tier == VerificationTier.TIER_2
        report = FusedEvidenceReport(
            soft_score=0.92,
            breakdown=None,  # type: ignore[arg-type]
            has_ci_evidence=True,
            is_patch_attributable_regression=False,
            overfitting_score=0.0,
            llm_understanding_confidence=0.95,
            summary_explanation="Tier 2 CI passed",
            available_layers={"ci": True, "overfitting": True, "llm_rag": True},
            is_calibrated=False,
        )
        return report, 1200, 0.025, 12500.0

    result = controller.run_escalation(
        initial_decision=initial_dec,
        initial_tier=VerificationTier.TIER_1,
        tier_action_provider=tier2_provider,
    )

    assert result.was_resolved
    assert result.escalation_occurred
    assert result.final_decision.verdict == PatchVerdict.ACCEPT
    assert result.final_tier == VerificationTier.TIER_2
    assert len(result.steps_taken) == 1

    # Verify audit record
    step = result.steps_taken[0]
    assert isinstance(step, EscalationStepRecord)
    assert step.from_tier == VerificationTier.TIER_1
    assert step.to_tier == VerificationTier.TIER_2
    assert step.trigger_reason == AbstentionReason.MODALITY_GAP
    assert step.actual_cost_after == 0.025
    assert step.stop_reason == EscalationStopReason.DECISIVE_CLASSIFICATION


def test_escalation_controller_diminishing_returns_guard() -> None:
    """Verify controller stops on diminishing returns when dP < epsilon and still ABSTAIN."""
    thresh = DecisionThresholds(tau_low=0.30, tau_high=0.85)
    policy = DecisionPolicy(thresh)
    calibrator = PlattSigmoidCalibrator()
    calibrator.fit([0.2, 0.8], [0, 1])

    controller = EscalationController(
        decision_policy=policy,
        calibrator=calibrator,
        calibration_method=CalibrationMethod.PLATT_SIGMOID,
        budget=EscalationBudget(diminishing_returns_epsilon=0.05),
    )

    initial_dec = SelectiveDecision(
        verdict=PatchVerdict.ABSTAIN,
        p_correct=0.50,
        uncalibrated_soft_score=0.50,
        thresholds=thresh,
        abstention_reason=AbstentionReason.LOW_CONFIDENCE,
    )

    # Provider returning negligible change (dP = 0.01 < 0.05)
    def minor_change_provider(
        _tier: VerificationTier,
    ) -> tuple[FusedEvidenceReport, int, float, float]:
        report = FusedEvidenceReport(
            soft_score=0.51,
            breakdown=None,  # type: ignore[arg-type]
            has_ci_evidence=True,
            is_patch_attributable_regression=False,
            overfitting_score=0.10,
            llm_understanding_confidence=0.55,
            summary_explanation="Minimal delta",
            available_layers={"ci": True, "overfitting": True, "llm_rag": True},
            is_calibrated=False,
        )
        return report, 500, 0.010, 5000.0

    result = controller.run_escalation(
        initial_decision=initial_dec,
        initial_tier=VerificationTier.TIER_1,
        tier_action_provider=minor_change_provider,
    )

    assert not result.was_resolved
    assert result.stop_reason == EscalationStopReason.DIMINISHING_RETURNS


def test_escalation_evaluator_and_four_strategy_benchmark() -> None:
    """Verify EscalationEvaluator computes resolution rate, efficiency, and baseline comparison."""
    thresh = DecisionThresholds(tau_low=0.30, tau_high=0.85)

    # Cohort of 4 results:
    # r1: initially abstained, resolved by escalation
    # r2: initially abstained, resolved by escalation
    # r3: initially abstained, NOT resolved by escalation
    # r4: initially ACCEPT, no escalation
    init_abstain = SelectiveDecision(
        verdict=PatchVerdict.ABSTAIN,
        p_correct=0.50,
        uncalibrated_soft_score=0.50,
        thresholds=thresh,
        abstention_reason=AbstentionReason.LOW_CONFIDENCE,
    )
    final_accept = SelectiveDecision(
        verdict=PatchVerdict.ACCEPT,
        p_correct=0.90,
        uncalibrated_soft_score=0.85,
        thresholds=thresh,
    )
    final_abstain = SelectiveDecision(
        verdict=PatchVerdict.ABSTAIN,
        p_correct=0.52,
        uncalibrated_soft_score=0.51,
        thresholds=thresh,
        abstention_reason=AbstentionReason.LOW_CONFIDENCE,
    )

    step_mock = EscalationStepRecord(
        step_index=1,
        from_tier=VerificationTier.TIER_1,
        to_tier=VerificationTier.TIER_2,
        trigger_reason=AbstentionReason.LOW_CONFIDENCE,
        estimated_cost_before=0.025,
        actual_cost_after=0.025,
        tokens_spent=1000,
        latency_ms=10000.0,
        pre_decision=init_abstain,
        post_decision=final_accept,
    )

    r1 = EscalationResult(
        initial_decision=init_abstain,
        final_decision=final_accept,
        final_tier=VerificationTier.TIER_2,
        steps_taken=[step_mock],
        total_usd_spent=0.025,
        was_resolved=True,
    )
    r2 = EscalationResult(
        initial_decision=init_abstain,
        final_decision=final_accept,
        final_tier=VerificationTier.TIER_2,
        steps_taken=[step_mock],
        total_usd_spent=0.025,
        was_resolved=True,
    )
    r3 = EscalationResult(
        initial_decision=init_abstain,
        final_decision=final_abstain,
        final_tier=VerificationTier.TIER_2,
        steps_taken=[step_mock],
        total_usd_spent=0.025,
        was_resolved=False,
    )
    r4 = EscalationResult(
        initial_decision=final_accept,
        final_decision=final_accept,
        final_tier=VerificationTier.TIER_1,
        steps_taken=[],
        total_usd_spent=0.0,
        was_resolved=False,  # Already decided at Tier 1, no escalation resolution
    )

    cohort = [r1, r2, r3, r4]
    benchmark = EscalationEvaluator.evaluate_escalation_cohort(cohort)

    assert benchmark.total_evaluated == 4
    assert len(benchmark.strategies) == 4

    dyn = benchmark.strategies["dynamic"]
    # 3 initially abstained, 2 resolved -> res_rate = 2/3 = 66.67%
    assert dyn.resolution_rate == pytest.approx(0.6667, abs=0.01)
    # 3 escalated, 2 resolved -> esc_eff = 2/3 = 66.67%
    assert dyn.escalation_efficiency == pytest.approx(0.6667, abs=0.01)
    # Cost per resolved: 3 * 0.025 = 0.075 / 2 = 0.0375 USD
    assert dyn.cost_per_resolution == pytest.approx(0.0375, abs=0.001)

    # Cost reduction vs Tier 3 baseline (Tier 3 = 4 * 0.120 = 0.48 USD)
    # Dynamic total = 0.075 + 4*0.002 = 0.083 USD -> reduction = 1 - (0.083 / 0.48) = ~82.7%
    assert dyn.cost_reduction_vs_tier3 is not None
    assert dyn.cost_reduction_vs_tier3 > 0.50
