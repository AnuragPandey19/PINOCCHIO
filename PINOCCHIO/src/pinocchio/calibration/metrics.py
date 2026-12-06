"""Statistical metrics for calibration evaluation.

Computes:
1. Brier Score: Mean squared error of probabilistic predictions against binary ground truth.
2. Expected Calibration Error (ECE): Weighted difference between confidence and empirical accuracy.
3. Maximum Calibration Error (MCE): Worst-case bin calibration gap.
4. Reliability diagram bins (bin confidences, empirical accuracies, bin counts).
"""

from __future__ import annotations


def compute_brier_score(y_true: list[int], y_prob: list[float]) -> float:
    """Calculate the Brier score: mean((p_i - y_i)^2). Range [0.0, 1.0]."""
    if len(y_true) != len(y_prob):
        raise ValueError("y_true and y_prob must have identical lengths")
    if not y_true:
        return 0.0

    total = sum((p - y) ** 2 for y, p in zip(y_true, y_prob, strict=True))
    return round(total / len(y_true), 6)


def compute_calibration_curve_and_ece(
    y_true: list[int],
    y_prob: list[float],
    n_bins: int = 10,
) -> tuple[float, float, list[float], list[float], list[int]]:
    """Partition predictions into bins and calculate ECE, MCE, and reliability points.

    Returns:
        (ece, mce, bin_confidences, bin_accuracies, bin_counts)
    """
    if len(y_true) != len(y_prob):
        raise ValueError("y_true and y_prob must have identical lengths")
    if not y_true:
        return 0.0, 0.0, [], [], []

    n = len(y_true)
    bin_size = 1.0 / n_bins

    bin_sums_conf = [0.0] * n_bins
    bin_sums_true = [0.0] * n_bins
    bin_counts = [0] * n_bins

    for y, p in zip(y_true, y_prob, strict=True):
        # Clip to [0, 1]
        clamped_p = min(max(p, 0.0), 1.0)
        bin_idx = int(clamped_p // bin_size)
        if bin_idx >= n_bins:
            bin_idx = n_bins - 1
        bin_sums_conf[bin_idx] += clamped_p
        bin_sums_true[bin_idx] += y
        bin_counts[bin_idx] += 1

    bin_confidences: list[float] = []
    bin_accuracies: list[float] = []
    ece = 0.0
    mce = 0.0

    for i in range(n_bins):
        cnt = bin_counts[i]
        if cnt > 0:
            avg_conf = bin_sums_conf[i] / cnt
            avg_acc = bin_sums_true[i] / cnt
            gap = abs(avg_acc - avg_conf)
            ece += (cnt / n) * gap
            if gap > mce:
                mce = gap
            bin_confidences.append(round(avg_conf, 4))
            bin_accuracies.append(round(avg_acc, 4))
        else:
            bin_confidences.append(round((i + 0.5) * bin_size, 4))
            bin_accuracies.append(0.0)

    return round(ece, 6), round(mce, 6), bin_confidences, bin_accuracies, bin_counts
