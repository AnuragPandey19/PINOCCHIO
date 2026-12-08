"""Phase 5: Calibration and Empirical Reliability Evaluation.

Provides:
- Translation of uncalibrated soft_score into P(patch is correct | evidence)
- Non-parametric (Isotonic) and parametric (Platt Sigmoid) calibrators
- Strict partition of development, calibration, and held-out test sets
- Empirical calibration evaluation: Brier score, ECE, MCE, and reliability curves

CRITICAL BOUNDARIES:
- Calibration parameters are never fit on the held-out test set
- Target ECE is an empirical benchmark, not a forced outcome
- Abstention thresholds (tau_low, tau_high) are strictly deferred to Phase 6
"""

from pinocchio_research.calibration.calibrator import (
    BaseCalibrator,
    IsotonicCalibrator,
    PlattSigmoidCalibrator,
)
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
from pinocchio_research.calibration.pipeline import CalibrationPipeline

__all__ = [
    "BaseCalibrator",
    "CalibratedPrediction",
    "CalibrationEvaluationReport",
    "CalibrationMethod",
    "CalibrationPipeline",
    "DatasetSplit",
    "IsotonicCalibrator",
    "PlattSigmoidCalibrator",
    "compute_brier_score",
    "compute_calibration_curve_and_ece",
]
