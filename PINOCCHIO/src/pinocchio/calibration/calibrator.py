"""Calibrator implementations for Phase 5.

Implements:
1. PlattSigmoidCalibrator: Logistic / sigmoid scaling on soft scores.
2. IsotonicCalibrator: Non-parametric monotonic piecewise regression.
3. HistogramBinningCalibrator: Uniform bin quantile discretization.
"""

from __future__ import annotations

import math
from abc import ABC, abstractmethod


class BaseCalibrator(ABC):
    """Abstract base class for probability calibration models."""

    @abstractmethod
    def fit(self, scores: list[float], labels: list[int]) -> BaseCalibrator:
        """Fit calibration mapping on calibration dataset."""

    @abstractmethod
    def predict_single(self, score: float) -> float:
        """Map a single uncalibrated soft_score into P(patch is correct | evidence)."""

    def predict_proba(self, scores: list[float]) -> list[float]:
        """Map a batch of uncalibrated soft scores into calibrated probabilities."""
        return [self.predict_single(s) for s in scores]


class PlattSigmoidCalibrator(BaseCalibrator):
    """Parametric sigmoid (logistic) calibration mapping: P = 1 / (1 + exp(-(A*s + B)))."""

    def __init__(self) -> None:
        self.a: float = 1.0
        self.b: float = 0.0
        self.is_fitted: bool = False

    def fit(self, scores: list[float], labels: list[int]) -> PlattSigmoidCalibrator:
        """Fit logistic regression slope A and intercept B via gradient descent."""
        if len(scores) != len(labels):
            raise ValueError("scores and labels must have identical lengths")
        if len(scores) < 2:
            raise ValueError("At least 2 samples required to fit Platt calibrator")

        # Initialize
        a = 2.0
        b = -1.0
        lr = 0.05
        n = len(scores)

        for _ in range(500):
            grad_a = 0.0
            grad_b = 0.0
            for s, y in zip(scores, labels, strict=True):
                z = a * s + b
                # Numerical stability clamp
                z_clamped = min(max(z, -30.0), 30.0)
                p = 1.0 / (1.0 + math.exp(-z_clamped))
                err = p - y
                grad_a += err * s
                grad_b += err

            a -= lr * (grad_a / n)
            b -= lr * (grad_b / n)

        self.a = round(a, 6)
        self.b = round(b, 6)
        self.is_fitted = True
        return self

    def predict_single(self, score: float) -> float:
        if not self.is_fitted:
            raise RuntimeError("Calibrator must be fitted before predict_single()")
        clamped_score = min(max(score, 0.0), 1.0)
        z = self.a * clamped_score + self.b
        z_clamped = min(max(z, -30.0), 30.0)
        p = 1.0 / (1.0 + math.exp(-z_clamped))
        return round(min(max(p, 0.0), 1.0), 4)


class IsotonicCalibrator(BaseCalibrator):
    """Non-parametric monotonic piecewise constant regression (Pool Adjacent Violators)."""

    def __init__(self) -> None:
        self.thresholds: list[float] = []
        self.values: list[float] = []
        self.is_fitted: bool = False

    def fit(self, scores: list[float], labels: list[int]) -> IsotonicCalibrator:
        """Fit isotonic monotonic mapping via Pool Adjacent Violators Algorithm (PAVA)."""
        if len(scores) != len(labels):
            raise ValueError("scores and labels must have identical lengths")
        if not scores:
            raise ValueError("Cannot fit on empty dataset")

        # Sort by score ascending
        pairs = sorted(zip(scores, labels, strict=True), key=lambda x: x[0])
        sorted_x = [p[0] for p in pairs]
        sorted_y = [float(p[1]) for p in pairs]

        # PAVA implementation
        # Represent blocks as [weight, sum_y, min_x, max_x]
        blocks: list[list[float]] = []
        for x, y in zip(sorted_x, sorted_y, strict=True):
            blocks.append([1.0, y, x, x])
            while len(blocks) >= 2:
                # Check monotonicity: block[-2] avg <= block[-1] avg
                prev_avg = blocks[-2][1] / blocks[-2][0]
                curr_avg = blocks[-1][1] / blocks[-1][0]
                if prev_avg <= curr_avg:
                    break
                # Pool adjacent blocks
                b_curr = blocks.pop()
                blocks[-1][0] += b_curr[0]
                blocks[-1][1] += b_curr[1]
                blocks[-1][3] = b_curr[3]

        self.thresholds = [b[3] for b in blocks]
        self.values = [round(min(max(b[1] / b[0], 0.0), 1.0), 4) for b in blocks]
        self.is_fitted = True
        return self

    def predict_single(self, score: float) -> float:
        if not self.is_fitted:
            raise RuntimeError("Calibrator must be fitted before predict_single()")
        clamped_s = min(max(score, 0.0), 1.0)
        # Piecewise step lookup
        if clamped_s <= self.thresholds[0]:
            return self.values[0]
        for t, v in zip(self.thresholds, self.values, strict=True):
            if clamped_s <= t:
                return v
        return self.values[-1]
