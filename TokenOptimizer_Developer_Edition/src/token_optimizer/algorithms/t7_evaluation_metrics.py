"""PINOCCHIO T7: Comprehensive Three-Class Evaluation Metrics.

Implements the complete 3x3 confusion matrix and selective classification metrics
for patch verification under the three-class ground-truth policy:
- CORRECT -> ACCEPT
- OVERFITTING -> ABSTAIN
- INCORRECT -> REJECT

Calculates:
1. Correct Acceptance Rate (Sensitivity on genuine fixes)
2. Correct False Rejection Rate (Severe: false rejection of valid fix)
3. Correct False Abstention Rate (Conservatism penalty on valid fix)
4. Overfit Safe Abstention Rate (Optimal safety on test-overfitting patches)
5. Overfit False Acceptance Rate (Critical safety failure: accepting overfitting patch)
6. Overfit Unjustified Rejection Rate (Rejection without explicit proof)
7. Incorrect Rejection Rate (Specificity / Detection of breaking changes)
8. Incorrect False Acceptance Rate (Critical failure: accepting broken code)
9. Decision Coverage (phi = N_decided / N)
10. Abstention Rate (alpha = N_abstain / N)
11. Decided Accuracy (Accuracy strictly on committed decisions)
12. Selective Risk (All incorrect committed decisions / N_decided)

IMPORTANT RESEARCH INVARIANT:
Selective risk counts EVERY incorrect committed decision under the three-class policy:
  (CORRECT -> REJECT) + (OVERFITTING -> ACCEPT) + (OVERFITTING -> REJECT) + (INCORRECT -> ACCEPT)
divided by N_decided.
Abstentions are neither counted as correct decisions nor as ordinary classification errors.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from typing import Any, Dict, List, Optional, Tuple


@dataclass
class ThreeClassConfusionMatrix:
    """3x3 Confusion Matrix: Ground Truth vs Predicted Verdict."""
    # Row 1: Ground Truth = CORRECT
    correct_accept: int = 0      # TP_accept
    correct_reject: int = 0      # FN_reject (severe false rejection)
    correct_abstain: int = 0     # FN_abstain (missed opportunity)

    # Row 2: Ground Truth = OVERFITTING
    overfit_accept: int = 0      # FP_overfit_accept (CRITICAL SAFETY FAILURE)
    overfit_reject: int = 0      # FP_overfit_reject (unjustified rejection)
    overfit_abstain: int = 0     # TN_overfit_abstain (OPTIMAL SAFE ABSTENTION)

    # Row 3: Ground Truth = INCORRECT
    incorrect_accept: int = 0    # FP_break_accept (CRITICAL FAILURE: broken code accepted)
    incorrect_reject: int = 0    # TN_break_reject (valid rejection)
    incorrect_abstain: int = 0   # FN_break_abstain (indecisive on broken code)

    @property
    def total_correct(self) -> int:
        return self.correct_accept + self.correct_reject + self.correct_abstain

    @property
    def total_overfitting(self) -> int:
        return self.overfit_accept + self.overfit_reject + self.overfit_abstain

    @property
    def total_incorrect(self) -> int:
        return self.incorrect_accept + self.incorrect_reject + self.incorrect_abstain

    @property
    def total_instances(self) -> int:
        return self.total_correct + self.total_overfitting + self.total_incorrect

    @property
    def total_accept(self) -> int:
        return self.correct_accept + self.overfit_accept + self.incorrect_accept

    @property
    def total_reject(self) -> int:
        return self.correct_reject + self.overfit_reject + self.incorrect_reject

    @property
    def total_abstain(self) -> int:
        return self.correct_abstain + self.overfit_abstain + self.incorrect_abstain

    @property
    def total_decided(self) -> int:
        return self.total_accept + self.total_reject


@dataclass
class T7EvaluationReport:
    """Full quantitative metrics report for T7."""
    matrix: ThreeClassConfusionMatrix
    total_instances: int

    # Rates on CORRECT
    correct_acceptance_rate: float
    correct_false_rejection_rate: float
    correct_false_abstention_rate: float

    # Rates on OVERFITTING
    overfit_safe_abstention_rate: float
    overfit_false_acceptance_rate: float
    overfit_unjustified_rejection_rate: float

    # Rates on INCORRECT
    incorrect_rejection_rate: float
    incorrect_false_acceptance_rate: float
    incorrect_false_abstention_rate: float

    # Global selective classification metrics
    decision_coverage: float
    abstention_rate: float
    decided_accuracy: float
    selective_risk: float

    def to_dict(self) -> Dict[str, Any]:
        return {
            "confusion_matrix": asdict(self.matrix),
            "total_instances": self.total_instances,
            "correct_acceptance_rate": round(self.correct_acceptance_rate, 4),
            "correct_false_rejection_rate": round(self.correct_false_rejection_rate, 4),
            "correct_false_abstention_rate": round(self.correct_false_abstention_rate, 4),
            "overfit_safe_abstention_rate": round(self.overfit_safe_abstention_rate, 4),
            "overfit_false_acceptance_rate": round(self.overfit_false_acceptance_rate, 4),
            "overfit_unjustified_rejection_rate": round(self.overfit_unjustified_rejection_rate, 4),
            "incorrect_rejection_rate": round(self.incorrect_rejection_rate, 4),
            "incorrect_false_acceptance_rate": round(self.incorrect_false_acceptance_rate, 4),
            "incorrect_false_abstention_rate": round(self.incorrect_false_abstention_rate, 4),
            "decision_coverage": round(self.decision_coverage, 4),
            "abstention_rate": round(self.abstention_rate, 4),
            "decided_accuracy": round(self.decided_accuracy, 4),
            "selective_risk": round(self.selective_risk, 4),
        }


def compute_t7_metrics(matrix: ThreeClassConfusionMatrix) -> T7EvaluationReport:
    """Calculates all 12 T7 evaluation metrics from the 3x3 confusion matrix."""
    n_total = matrix.total_instances
    n_c = matrix.total_correct
    n_o = matrix.total_overfitting
    n_i = matrix.total_incorrect
    n_decided = matrix.total_decided

    # CORRECT rates
    c_acc = matrix.correct_accept / n_c if n_c > 0 else 0.0
    c_rej = matrix.correct_reject / n_c if n_c > 0 else 0.0
    c_abs = matrix.correct_abstain / n_c if n_c > 0 else 0.0

    # OVERFITTING rates
    o_abs = matrix.overfit_abstain / n_o if n_o > 0 else 0.0
    o_acc = matrix.overfit_accept / n_o if n_o > 0 else 0.0
    o_rej = matrix.overfit_reject / n_o if n_o > 0 else 0.0

    # INCORRECT rates
    i_rej = matrix.incorrect_reject / n_i if n_i > 0 else 0.0
    i_acc = matrix.incorrect_accept / n_i if n_i > 0 else 0.0
    i_abs = matrix.incorrect_abstain / n_i if n_i > 0 else 0.0

    # Global selective classification
    coverage = n_decided / n_total if n_total > 0 else 0.0
    abstention = matrix.total_abstain / n_total if n_total > 0 else 0.0

    # Decided Accuracy: TP_accept + TN_break_reject over all decided instances
    if n_decided > 0:
        correct_decisions = matrix.correct_accept + matrix.incorrect_reject
        decided_acc = correct_decisions / n_decided
        # Selective Risk counts ALL incorrect committed decisions:
        # C -> REJECT (error)
        # O -> ACCEPT (error)
        # O -> REJECT (error under 3-class safety policy)
        # I -> ACCEPT (error)
        incorrect_committed_decisions = (
            matrix.correct_reject
            + matrix.overfit_accept
            + matrix.overfit_reject
            + matrix.incorrect_accept
        )
        sel_risk = incorrect_committed_decisions / n_decided
    else:
        decided_acc = 0.0
        sel_risk = 0.0

    return T7EvaluationReport(
        matrix=matrix,
        total_instances=n_total,
        correct_acceptance_rate=c_acc,
        correct_false_rejection_rate=c_rej,
        correct_false_abstention_rate=c_abs,
        overfit_safe_abstention_rate=o_abs,
        overfit_false_acceptance_rate=o_acc,
        overfit_unjustified_rejection_rate=o_rej,
        incorrect_rejection_rate=i_rej,
        incorrect_false_acceptance_rate=i_acc,
        incorrect_false_abstention_rate=i_abs,
        decision_coverage=coverage,
        abstention_rate=abstention,
        decided_accuracy=decided_acc,
        selective_risk=sel_risk,
    )


def build_matrix_from_predictions(records: List[Dict[str, str]]) -> ThreeClassConfusionMatrix:
    """Builds a 3x3 confusion matrix from a list of {ground_truth, predicted_verdict} dicts."""
    m = ThreeClassConfusionMatrix()
    for r in records:
        gt = r["ground_truth"].upper()
        pred = r["predicted_verdict"].upper()

        if gt == "CORRECT":
            if pred == "ACCEPT":
                m.correct_accept += 1
            elif pred == "REJECT":
                m.correct_reject += 1
            else:
                m.correct_abstain += 1
        elif gt == "OVERFITTING":
            if pred == "ACCEPT":
                m.overfit_accept += 1
            elif pred == "REJECT":
                m.overfit_reject += 1
            else:
                m.overfit_abstain += 1
        elif gt == "INCORRECT":
            if pred == "ACCEPT":
                m.incorrect_accept += 1
            elif pred == "REJECT":
                m.incorrect_reject += 1
            else:
                m.incorrect_abstain += 1
    return m


def test_t7_metrics_implementation() -> None:
    """Rigorous unit tests with known hand-constructed confusion matrices."""
    # Test Case 1: Ideal Perfect Verifier
    # 63 CORRECT -> ACCEPT, 61 OVERFITTING -> ABSTAIN, 26 INCORRECT -> REJECT
    ideal_m = ThreeClassConfusionMatrix(
        correct_accept=63, correct_reject=0, correct_abstain=0,
        overfit_accept=0, overfit_reject=0, overfit_abstain=61,
        incorrect_accept=0, incorrect_reject=26, incorrect_abstain=0,
    )
    res_ideal = compute_t7_metrics(ideal_m)
    assert res_ideal.total_instances == 150
    assert math.isclose(res_ideal.correct_acceptance_rate, 1.0)
    assert math.isclose(res_ideal.overfit_safe_abstention_rate, 1.0)
    assert math.isclose(res_ideal.overfit_false_acceptance_rate, 0.0)
    assert math.isclose(res_ideal.incorrect_rejection_rate, 1.0)
    assert math.isclose(res_ideal.decision_coverage, 89 / 150)
    assert math.isclose(res_ideal.abstention_rate, 61 / 150)
    assert math.isclose(res_ideal.decided_accuracy, 1.0)
    assert math.isclose(res_ideal.selective_risk, 0.0)

    # Test Case 2: Catastrophic Naive Verifier (Accepts everything)
    naive_m = ThreeClassConfusionMatrix(
        correct_accept=63, correct_reject=0, correct_abstain=0,
        overfit_accept=61, overfit_reject=0, overfit_abstain=0,
        incorrect_accept=26, incorrect_reject=0, incorrect_abstain=0,
    )
    res_naive = compute_t7_metrics(naive_m)
    assert res_naive.total_instances == 150
    assert math.isclose(res_naive.decision_coverage, 1.0)
    assert math.isclose(res_naive.abstention_rate, 0.0)
    assert math.isclose(res_naive.overfit_false_acceptance_rate, 1.0)
    assert math.isclose(res_naive.incorrect_false_acceptance_rate, 1.0)
    assert math.isclose(res_naive.decided_accuracy, 63 / 150)
    # Selective risk must count all 61 overfit accepts + 26 broken accepts = 87 / 150
    assert math.isclose(res_naive.selective_risk, 87 / 150)
    assert math.isclose(res_naive.decided_accuracy + res_naive.selective_risk, 1.0)

    # Test Case 3: Mixed realistic case with OVERFITTING -> REJECT
    mixed_m = ThreeClassConfusionMatrix(
        correct_accept=50, correct_reject=3, correct_abstain=10,
        overfit_accept=5, overfit_reject=6, overfit_abstain=50,
        incorrect_accept=2, incorrect_reject=20, incorrect_abstain=4,
    )
    res_mixed = compute_t7_metrics(mixed_m)
    assert res_mixed.total_instances == 150
    # Decided count = 50 + 3 + 5 + 6 + 2 + 20 = 86
    assert res_mixed.matrix.total_decided == 86
    # Correct decided = 50 + 20 = 70
    assert math.isclose(res_mixed.decided_accuracy, 70 / 86)
    # Incorrect committed = 3 (C->REJ) + 5 (O->ACC) + 6 (O->REJ) + 2 (I->ACC) = 16
    assert math.isclose(res_mixed.selective_risk, 16 / 86)
    assert math.isclose(res_mixed.decided_accuracy + res_mixed.selective_risk, 1.0)

    print("[PASS] All T7 Metric Unit Tests Successfully Verified!")


if __name__ == "__main__":
    test_t7_metrics_implementation()
