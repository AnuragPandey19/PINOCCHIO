"""Threshold optimization strictly on calibration data.

Learns DecisionThresholds (tau_low, tau_high) strictly on calibration split
by maximizing coverage subject to a maximum acceptable selective risk constraint.
"""

from __future__ import annotations

from pinocchio.core.decision.models import DecisionThresholds


class ThresholdOptimizer:
    """Finds optimal decision thresholds (tau_low, tau_high) on calibration data."""

    @staticmethod
    def optimize(
        calib_probs: list[float],
        calib_labels: list[int],
        max_acceptable_risk: float = 0.10,
        min_tau_low: float = 0.10,
        max_tau_low: float = 0.45,
        min_tau_high: float = 0.55,
        max_tau_high: float = 0.95,
        step: float = 0.05,
    ) -> DecisionThresholds:
        """Grid-search optimal (tau_low, tau_high) strictly on calibration data.

        Objective: Maximize Coverage subject to Selective Risk <= max_acceptable_risk.
        """
        if len(calib_probs) != len(calib_labels):
            raise ValueError("calib_probs and calib_labels must have identical lengths")
        if not calib_probs:
            return DecisionThresholds(tau_low=0.30, tau_high=0.85)

        best_thresholds = DecisionThresholds(tau_low=0.30, tau_high=0.85)
        best_coverage = -1.0
        best_risk = 1.0

        low_candidates: list[float] = []
        val = min_tau_low
        while val <= max_tau_low + 1e-6:
            low_candidates.append(round(val, 3))
            val += step

        high_candidates: list[float] = []
        val = min_tau_high
        while val <= max_tau_high + 1e-6:
            high_candidates.append(round(val, 3))
            val += step

        for t_low in low_candidates:
            for t_high in high_candidates:
                if t_low >= t_high:
                    continue

                # Simulate decisions on calibration set
                n_decided = 0
                n_errors = 0

                for p, y in zip(calib_probs, calib_labels, strict=True):
                    if p >= t_high:
                        n_decided += 1
                        if y != 1:  # False Accept
                            n_errors += 1
                    elif p <= t_low:
                        n_decided += 1
                        if y != 0:  # False Reject
                            n_errors += 1

                if n_decided == 0:
                    continue

                coverage = n_decided / len(calib_probs)
                risk = n_errors / n_decided

                # Feasible solution: risk <= max_acceptable_risk
                if risk <= max_acceptable_risk:
                    if coverage > best_coverage:
                        best_coverage = coverage
                        best_risk = risk
                        best_thresholds = DecisionThresholds(tau_low=t_low, tau_high=t_high)
                # If no feasible solution found yet, keep lowest risk
                elif best_coverage < 0 and risk < best_risk:
                    best_risk = risk
                    best_thresholds = DecisionThresholds(tau_low=t_low, tau_high=t_high)

        return best_thresholds
