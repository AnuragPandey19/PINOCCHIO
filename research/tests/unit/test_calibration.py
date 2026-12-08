"""Unit tests for Phase 5: Calibration and Empirical Reliability Evaluation.

Verifies:
1. Strict dataset split isolation (train / calibration / test non-overlapping).
2. Correct mathematical calculation of Brier score, ECE, and reliability curves.
3. Platt Sigmoid and Isotonic monotonic calibration behavior.
4. Clean separation: Calibration parameters fit ONLY on calibration split, evaluated on test split.
5. Generation of CalibratedPrediction from Phase 4 FusedEvidenceReport.
6. Target ECE is treated as an empirical comparison rather than a forced constraint.
"""

from __future__ import annotations

import pytest

from pinocchio.core.calibration_models import (
    CalibratedPrediction,
    CalibrationEvaluationReport,
    CalibrationMethod,
    DatasetSplit,
)
from pinocchio_research.calibration.pipeline import CalibrationPipeline
from pinocchio_research.calibration.calibrator import IsotonicCalibrator, PlattSigmoidCalibrator
from pinocchio_research.calibration.metrics import (
    compute_brier_score,
    compute_calibration_curve_and_ece,
)
from pinocchio.core.fusion_models import EvidenceBreakdown, FusedEvidenceReport


def test_dataset_split_isolation() -> None:
    """Verify train, calibration, and test splits are completely disjoint."""
    split = CalibrationPipeline.partition_data(total_n=100, seed=42)

    assert len(split.train_indices) == 50
    assert len(split.calibration_indices) == 25
    assert len(split.test_indices) == 25

    s_train = set(split.train_indices)
    s_calib = set(split.calibration_indices)
    s_test = set(split.test_indices)

    assert len(s_train & s_calib) == 0
    assert len(s_train & s_test) == 0
    assert len(s_calib & s_test) == 0

    # Overlapping indices must raise ValueError
    with pytest.raises(ValueError, match="train and calibration splits overlap"):
        DatasetSplit(train_indices=[1, 2], calibration_indices=[2, 3], test_indices=[4])


def test_brier_score_metric() -> None:
    """Verify Brier score MSE calculation."""
    # Perfect predictions
    assert compute_brier_score([1, 0, 1], [1.0, 0.0, 1.0]) == 0.0
    # Worst possible predictions
    assert compute_brier_score([1, 0, 1], [0.0, 1.0, 0.0]) == 1.0
    # Moderate error: (0.8-1)^2 + (0.2-0)^2 = 0.04 + 0.04 = 0.08 / 2 = 0.04
    assert compute_brier_score([1, 0], [0.8, 0.2]) == pytest.approx(0.04, abs=1e-5)


def test_ece_and_reliability_diagram() -> None:
    """Verify Expected Calibration Error calculation across probability bins."""
    y_true = [0, 0, 1, 1]
    y_prob = [0.1, 0.2, 0.8, 0.9]

    ece, mce, confs, accs, counts = compute_calibration_curve_and_ece(y_true, y_prob, n_bins=5)

    assert 0.0 <= ece <= 1.0
    assert 0.0 <= mce <= 1.0
    assert len(confs) == 5
    assert sum(counts) == 4


def test_isotonic_calibrator_monotonicity() -> None:
    """Verify IsotonicCalibrator produces non-decreasing monotonic probabilities."""
    calib = IsotonicCalibrator()

    # Scores and labels
    scores = [0.1, 0.2, 0.35, 0.5, 0.7, 0.85, 0.95]
    labels = [0, 0, 0, 1, 0, 1, 1]

    calib.fit(scores, labels)
    preds = calib.predict_proba([0.05, 0.2, 0.4, 0.6, 0.8, 0.99])

    # Monotonicity invariant: each prediction must be >= previous prediction
    for i in range(len(preds) - 1):
        assert preds[i] <= preds[i + 1]


def test_platt_sigmoid_calibrator() -> None:
    """Verify PlattSigmoidCalibrator smooth logistic curve fitting."""
    calib = PlattSigmoidCalibrator()

    scores = [0.1, 0.2, 0.3, 0.7, 0.8, 0.9]
    labels = [0, 0, 0, 1, 1, 1]

    calib.fit(scores, labels)
    low_p = calib.predict_single(0.15)
    high_p = calib.predict_single(0.85)

    assert 0.0 <= low_p <= 1.0
    assert 0.0 <= high_p <= 1.0
    assert low_p < high_p


def test_calibration_pipeline_held_out_evaluation() -> None:
    """Verify calibration pipeline trains on calib set and evaluates on held-out test set."""
    calib_scores = [0.1, 0.2, 0.3, 0.4, 0.7, 0.8, 0.85, 0.9]
    calib_labels = [0, 0, 0, 1, 0, 1, 1, 1]

    test_scores = [0.15, 0.25, 0.75, 0.88]
    test_labels = [0, 0, 1, 1]

    calibrator = IsotonicCalibrator()
    report = CalibrationPipeline.fit_and_evaluate(
        calibrator=calibrator,
        method=CalibrationMethod.ISOTONIC,
        calib_scores=calib_scores,
        calib_labels=calib_labels,
        test_scores=test_scores,
        test_labels=test_labels,
        target_ece=0.08,
    )

    assert isinstance(report, CalibrationEvaluationReport)
    assert report.method == CalibrationMethod.ISOTONIC
    assert report.calibration_set_size == 8
    assert report.test_set_size == 4
    assert 0.0 <= report.brier_score <= 1.0
    assert 0.0 <= report.expected_calibration_error <= 1.0
    # Target ECE check is empirical comparison
    assert isinstance(report.is_target_ece_met, bool)


def test_calibrate_fused_evidence_prediction() -> None:
    """Verify transforming an uncalibrated FusedEvidenceReport into CalibratedPrediction."""
    calibrator = PlattSigmoidCalibrator()
    calibrator.fit([0.2, 0.8], [0, 1])

    fused_report = FusedEvidenceReport(
        soft_score=0.82,
        breakdown=EvidenceBreakdown(
            ci_layer=None,
            overfitting_layer=None,
            llm_rag_layer=None,
            active_layers_count=2,
            available_layers={"ci": False, "overfitting": True, "llm_rag": True},
        ),
        has_ci_evidence=False,
        is_patch_attributable_regression=False,
        overfitting_score=0.10,
        llm_understanding_confidence=0.85,
        summary_explanation="Test summary",
        available_layers={"ci": False, "overfitting": True, "llm_rag": True},
        is_calibrated=False,
    )

    calib_pred = CalibrationPipeline.calibrate_prediction(
        fused_report=fused_report,
        calibrator=calibrator,
        method=CalibrationMethod.PLATT_SIGMOID,
    )

    assert isinstance(calib_pred, CalibratedPrediction)
    assert calib_pred.uncalibrated_soft_score == 0.82
    assert 0.0 <= calib_pred.p_correct <= 1.0
    assert calib_pred.calibration_method == CalibrationMethod.PLATT_SIGMOID
    assert calib_pred.available_layers == {"ci": False, "overfitting": True, "llm_rag": True}


def test_calibrated_prediction_invariants() -> None:
    """Verify strict bounds checking on CalibratedPrediction."""
    with pytest.raises(ValueError, match=r"p_correct must be in \[0.0, 1.0\]"):
        CalibratedPrediction(
            uncalibrated_soft_score=0.5,
            p_correct=1.25,  # Out of range!
            calibration_method=CalibrationMethod.ISOTONIC,
        )
