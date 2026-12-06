"""Data models for Phase 5: Calibration and Empirical Reliability Evaluation.

Provides structured models for:
1. Calibration methods (ISOTONIC, PLATT_SIGMOID, HISTOGRAM_BINNING).
2. Calibrated predictions mapping soft_score -> P(correct | evidence).
3. Calibration evaluation metrics (ECE, MCE, Brier score, reliability curve bins).
4. Strictly isolated train / calibration / test dataset splits.

CRITICAL INVARIANTS:
- p_correct in [0.0, 1.0] represents P(patch is correct | evidence).
- Calibration parameters MUST be fit strictly on calibration data, never on the held-out test set.
- Target ECE (e.g. 0.08) is an empirical benchmark, not a guaranteed or forced constraint.
- Abstention thresholds (tau_low, tau_high) are strictly deferred to Phase 6.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum


class CalibrationMethod(StrEnum):
    """Supported post-hoc calibration algorithms."""

    ISOTONIC = "ISOTONIC"
    PLATT_SIGMOID = "PLATT_SIGMOID"
    HISTOGRAM_BINNING = "HISTOGRAM_BINNING"
    UNCALIBRATED = "UNCALIBRATED"
    """v3: a raw score that no calibrator has been fitted to. Must never be labelled ISOTONIC."""


@dataclass(frozen=True)
class DatasetSplit:
    """Strict partition of evidence records into non-overlapping splits."""

    train_indices: list[int]
    calibration_indices: list[int]
    test_indices: list[int]

    def __post_init__(self) -> None:
        s_train = set(self.train_indices)
        s_calib = set(self.calibration_indices)
        s_test = set(self.test_indices)
        if s_train & s_calib:
            raise ValueError("train and calibration splits overlap")
        if s_train & s_test:
            raise ValueError("train and test splits overlap")
        if s_calib & s_test:
            raise ValueError("calibration and test splits overlap")


@dataclass(frozen=True)
class CalibratedPrediction:
    """Probabilistic prediction output by a calibrated model."""

    uncalibrated_soft_score: float
    p_correct: float  # Strictly P(patch is correct | evidence) in [0.0, 1.0]
    calibration_method: CalibrationMethod
    available_layers: dict[str, bool] = field(default_factory=dict)
    calibration_version: str = "v1.0"

    def __post_init__(self) -> None:
        if not (0.0 <= self.p_correct <= 1.0):
            raise ValueError(f"p_correct must be in [0.0, 1.0], got {self.p_correct}")
        if not (0.0 <= self.uncalibrated_soft_score <= 1.0):
            raise ValueError(
                f"uncalibrated_soft_score must be in [0.0, 1.0], got {self.uncalibrated_soft_score}"
            )


@dataclass(frozen=True)
class CalibrationEvaluationReport:
    """Rigorous evaluation of calibration quality on held-out test data."""

    method: CalibrationMethod
    brier_score: float
    expected_calibration_error: float  # ECE
    max_calibration_error: float  # MCE
    calibration_set_size: int
    test_set_size: int
    bin_confidences: list[float]
    bin_accuracies: list[float]
    bin_counts: list[int]
    target_ece: float = 0.08
    is_target_ece_met: bool = False
    evaluation_notes: list[str] = field(default_factory=list)
