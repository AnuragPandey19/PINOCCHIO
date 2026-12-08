"""Unit tests for Phase 4: Grounded Evidence Fusion.

Verifies:
1. Computation of uncalibrated composite soft_score in [0.0, 1.0].
2. Strict isolation from calibration (is_calibrated=False) and verdicts.
3. Integration of CI evidence (attributable regressions penalize, non-attributable do not).
4. Integration of heuristic overfitting signals (Phase 1).
5. Integration of LLM understanding and RAG protected context retention.
6. Dynamic weight rebalancing when layers are absent (e.g., zero-token or offline mode).
7. Traceable step-by-step evidence breakdown.
"""

from __future__ import annotations

import pytest

from pinocchio_research.analysis.overfitting import OverfittingReport
from pinocchio_research.execution.models import (
    AttributedExecutionEvidence,
    AttributionCategory,
    CIExecutionOutcome,
)
from pinocchio.core.fusion_models import EvidenceBreakdown, FusedEvidenceReport
from pinocchio_research.fusion.engine import GroundedEvidenceFusionEngine
from pinocchio_research.pruning.pruner import PruningReport
from pinocchio.ingest.widen.llm_understanding import PatchUnderstanding


def test_fusion_clean_passing_patch() -> None:
    """Verify clean passing patch achieves high composite soft_score across all layers."""
    engine = GroundedEvidenceFusionEngine()

    ci_ev = AttributedExecutionEvidence(
        is_patch_attributable=False,
        candidate_outcome=CIExecutionOutcome.PASS,
        attribution_category=AttributionCategory.CLEAN_PASS,
        attribution_reason="All test suites passed cleanly.",
        attribution_confidence=1.0,
    )
    overfit = OverfittingReport(
        overfitting_score=0.0,
        is_suspicious=False,
        signals=[],
        summary="Clean patch; no shortcut heuristics detected.",
    )
    understanding = PatchUnderstanding(
        bug_summary="Fixed off-by-one sort boundary",
        patch_summary="Inverted comparator",
        confidence=0.90,
    )

    report = engine.fuse_evidence(
        ci_evidence=ci_ev,
        overfitting_report=overfit,
        understanding=understanding,
    )

    assert not report.is_calibrated
    assert report.has_ci_evidence
    assert not report.is_patch_attributable_regression
    assert 0.90 <= report.soft_score <= 1.0

    # Verify breakdown items
    bd = report.breakdown
    assert bd.ci_layer is not None and bd.ci_layer.normalized_signal == 1.0
    assert bd.overfitting_layer is not None and bd.overfitting_layer.normalized_signal == 1.0
    assert bd.llm_rag_layer is not None and bd.llm_rag_layer.normalized_signal == 0.90
    assert bd.active_layers_count == 3
    assert len(bd.step_by_step_rationale) >= 4


def test_fusion_patch_attributable_regression_penalizes_score() -> None:
    """Verify that confirmed patch regression strongly pulls down composite soft_score."""
    engine = GroundedEvidenceFusionEngine()

    ci_ev = AttributedExecutionEvidence(
        is_patch_attributable=True,
        candidate_outcome=CIExecutionOutcome.TEST_FAILURE,
        attribution_category=AttributionCategory.REGRESSION_INTRODUCED,
        attribution_reason="Candidate patch caused test_sort_order to fail.",
        newly_failing_tests=["test_sort_order"],
        attribution_confidence=1.0,
        is_hard_rejection_candidate=True,
    )
    overfit = OverfittingReport(
        overfitting_score=0.0,
        is_suspicious=False,
        signals=[],
        summary="Clean patch syntax.",
    )
    understanding = PatchUnderstanding(confidence=0.80)

    report = engine.fuse_evidence(
        ci_evidence=ci_ev,
        overfitting_report=overfit,
        understanding=understanding,
    )

    assert report.is_patch_attributable_regression
    assert report.breakdown.ci_layer is not None
    assert report.breakdown.ci_layer.normalized_signal == 0.0

    # With CI=0.0 (weight 0.45), Overfitting=1.0 (weight 0.35), LLM=0.80 (weight 0.20):
    # expected composite = 0.45*0.0 + 0.35*1.0 + 0.20*0.80 = 0.35 + 0.16 = 0.51
    assert report.soft_score == pytest.approx(0.51, abs=0.02)


def test_fusion_non_attributable_failure_does_not_penalize_patch() -> None:
    """Verify pre-existing baseline failures or infra faults yield neutral (0.5) CI signal."""
    engine = GroundedEvidenceFusionEngine()

    ci_ev = AttributedExecutionEvidence(
        is_patch_attributable=False,
        candidate_outcome=CIExecutionOutcome.TEST_FAILURE,
        attribution_category=AttributionCategory.PRE_EXISTING_BASELINE_FAILURE,
        attribution_reason="Failure pre-existed on baseline repository.",
        pre_existing_failing_tests=["test_legacy_db"],
        is_hard_rejection_candidate=False,
    )
    overfit = OverfittingReport(overfitting_score=0.0, is_suspicious=False)
    understanding = PatchUnderstanding(confidence=0.85)

    report = engine.fuse_evidence(
        ci_evidence=ci_ev,
        overfitting_report=overfit,
        understanding=understanding,
    )

    assert not report.is_patch_attributable_regression
    assert report.breakdown.ci_layer is not None
    assert report.breakdown.ci_layer.normalized_signal == 0.50
    # CI does not pull down score to 0.0, score remains solidly positive (> 0.70)
    assert report.soft_score >= 0.70


def test_fusion_dynamic_rebalancing_without_ci() -> None:
    """Verify absent CI evidence rebalances weights cleanly without inventing data."""
    engine = GroundedEvidenceFusionEngine()

    overfit = OverfittingReport(overfitting_score=0.20, is_suspicious=False)  # Signal = 0.80
    understanding = PatchUnderstanding(confidence=0.90)  # Signal = 0.90

    report = engine.fuse_evidence(
        ci_evidence=None,
        overfitting_report=overfit,
        understanding=understanding,
    )

    assert not report.has_ci_evidence
    assert report.breakdown.ci_layer is None
    assert report.breakdown.active_layers_count == 2
    assert report.available_layers == {"ci": False, "overfitting": True, "llm_rag": True}

    # Weights: Overfitting 0.35 / (0.35 + 0.20) = 0.6364, LLM 0.20 / 0.55 = 0.3636
    # Expected: 0.6364 * 0.80 + 0.3636 * 0.90 = 0.5091 + 0.3272 = 0.8363
    assert report.soft_score == pytest.approx(0.8364, abs=0.02)


def test_fusion_with_rag_pruning_context_blend() -> None:
    """Verify RAG protected chunk retention blends into LLM layer signal."""
    engine = GroundedEvidenceFusionEngine()

    understanding = PatchUnderstanding(confidence=0.80)
    pruning = PruningReport(
        tokens_before=500,
        tokens_after=200,
        chunks_before=5,
        chunks_after=2,
        protected_chunks_kept=2,
        pruned_chunks_count=3,
        max_budget=1000,
    )

    report = engine.fuse_evidence(
        ci_evidence=None,
        overfitting_score=0.0,
        understanding=understanding,
        pruning_report=pruning,
    )

    assert report.breakdown.llm_rag_layer is not None
    # Retention ratio = 2 / (2 + 3) = 0.40
    # Blend: 0.70 * 0.80 + 0.30 * 0.40 = 0.56 + 0.12 = 0.68
    assert report.breakdown.llm_rag_layer.normalized_signal == pytest.approx(0.68, abs=0.02)


def test_fusion_invariants_and_calibration_guard() -> None:
    """Verify strict invariant: is_calibrated must remain False and soft_score in [0, 1]."""
    empty_bd = EvidenceBreakdown(
        ci_layer=None,
        overfitting_layer=None,
        llm_rag_layer=None,
        active_layers_count=0,
    )

    # Invariant 1: Cannot declare calibrated in Phase 4
    with pytest.raises(
        ValueError,
        match="Phase 4 fused evidence must remain uncalibrated",
    ):
        FusedEvidenceReport(
            soft_score=0.85,
            breakdown=empty_bd,
            has_ci_evidence=False,
            is_patch_attributable_regression=False,
            overfitting_score=None,
            llm_understanding_confidence=None,
            summary_explanation="test",
            is_calibrated=True,  # Prohibited!
        )

    # Invariant 2: soft_score bounds
    with pytest.raises(ValueError, match=r"soft_score must be in \[0.0, 1.0\]"):
        FusedEvidenceReport(
            soft_score=1.50,
            breakdown=empty_bd,
            has_ci_evidence=False,
            is_patch_attributable_regression=False,
            overfitting_score=None,
            llm_understanding_confidence=None,
            summary_explanation="test",
            is_calibrated=False,
        )
