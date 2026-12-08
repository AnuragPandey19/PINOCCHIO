"""Calibration pipeline and rigorous train / calibration / test partitioner.

Coordinates:
1. Strict separation of data into train / calibration / test splits.
2. Fitting calibration mappings strictly on calibration data.
3. Evaluating calibration performance (Brier score, ECE, reliability curves)
   strictly on untouched held-out test data.
4. Generating CalibratedPrediction instances from FusedEvidenceReports.
"""

from __future__ import annotations

import random

from pinocchio_research.calibration.calibrator import BaseCalibrator
from pinocchio_research.calibration.metrics import (
    compute_brier_score,
    compute_calibration_curve_and_ece,
)
from pinocchio.core.calibration_models import (
    CalibratedPrediction,
    CalibrationEvaluationReport,
    CalibrationMethod,
    DatasetSplit,
)
from pinocchio.core.fusion_models import FusedEvidenceReport


class CalibrationPipeline:
    """Manages empirical calibration workflows and validation guarantees."""

    @staticmethod
    def partition_data(
        total_n: int,
        train_ratio: float = 0.50,
        calib_ratio: float = 0.25,
        test_ratio: float = 0.25,
        seed: int = 42,
    ) -> DatasetSplit:
        """Partition N records into disjoint train / calibration / test splits."""
        if total_n <= 0:
            raise ValueError("total_n must be positive")
        if not abs(train_ratio + calib_ratio + test_ratio - 1.0) < 1e-5:
            raise ValueError("Ratios must sum to 1.0")

        indices = list(range(total_n))
        rng = random.Random(seed)
        rng.shuffle(indices)

        n_train = int(total_n * train_ratio)
        n_calib = int(total_n * calib_ratio)

        train_idx = indices[:n_train]
        calib_idx = indices[n_train : n_train + n_calib]
        test_idx = indices[n_train + n_calib :]

        return DatasetSplit(
            train_indices=sorted(train_idx),
            calibration_indices=sorted(calib_idx),
            test_indices=sorted(test_idx),
        )

    @staticmethod
    def fit_and_evaluate(
        calibrator: BaseCalibrator,
        method: CalibrationMethod,
        calib_scores: list[float],
        calib_labels: list[int],
        test_scores: list[float],
        test_labels: list[int],
        target_ece: float = 0.08,
    ) -> CalibrationEvaluationReport:
        """Fit calibrator on calibration data and evaluate strictly on held-out test data."""
        # 1. Fit calibrator strictly on calibration data
        calibrator.fit(calib_scores, calib_labels)

        # 2. Predict probabilities on held-out test data
        test_probs = calibrator.predict_proba(test_scores)

        # 3. Compute empirical evaluation metrics on test set
        brier = compute_brier_score(test_labels, test_probs)
        ece, mce, bin_confs, bin_accs, bin_counts = compute_calibration_curve_and_ece(
            test_labels, test_probs, n_bins=10
        )

        notes = [
            f"Fitted on {len(calib_scores)} calibration samples using {method.value}.",
            f"Evaluated on {len(test_scores)} held-out test samples.",
            f"ECE={ece:.4f} (target < {target_ece:.2f}), Brier={brier:.4f}, MCE={mce:.4f}.",
        ]

        return CalibrationEvaluationReport(
            method=method,
            brier_score=brier,
            expected_calibration_error=ece,
            max_calibration_error=mce,
            calibration_set_size=len(calib_scores),
            test_set_size=len(test_scores),
            bin_confidences=bin_confs,
            bin_accuracies=bin_accs,
            bin_counts=bin_counts,
            target_ece=target_ece,
            is_target_ece_met=(ece <= target_ece),
            evaluation_notes=notes,
        )

    @staticmethod
    def calibrate_prediction(
        fused_report: FusedEvidenceReport,
        calibrator: BaseCalibrator,
        method: CalibrationMethod,
    ) -> CalibratedPrediction:
        """Transform an uncalibrated FusedEvidenceReport into a CalibratedPrediction."""
        prob = calibrator.predict_single(fused_report.soft_score)
        return CalibratedPrediction(
            uncalibrated_soft_score=fused_report.soft_score,
            p_correct=prob,
            calibration_method=method,
            available_layers=dict(fused_report.available_layers),
            calibration_version="v1.0",
        )
