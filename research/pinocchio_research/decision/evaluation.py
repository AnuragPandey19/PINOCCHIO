"""Evaluation of selective classification and risk-coverage trade-offs.

Computes:
1. Coverage: Proportion of patches for which a definitive decision (ACCEPT/REJECT) is made.
2. Selective Accuracy & Selective Risk: Precision and error rate on the non-abstained subset.
3. Abstention Breakdown: Categorization of abstentions across reasons.
4. Risk-Coverage (RC) Curve and Area Under the Risk-Coverage Curve (AURC).
"""

from __future__ import annotations

from pinocchio.core.decision.models import (
    AbstentionReason,
    DecisionThresholds,
    PatchVerdict,
    RiskCoveragePoint,
    SelectiveDecision,
    SelectiveEvaluationReport,
)


class SelectiveClassificationEvaluator:
    """Evaluates selective classification performance on held-out test data."""

    @staticmethod
    def evaluate(
        decisions: list[SelectiveDecision],
        ground_truth: list[int],
        thresholds: DecisionThresholds,
        all_calibrated_probs: list[float] | None = None,
    ) -> SelectiveEvaluationReport:
        """Compute coverage, selective risk, abstention breakdown, and RC curve."""
        if len(decisions) != len(ground_truth):
            raise ValueError("decisions and ground_truth must have identical lengths")
        if not decisions:
            return SelectiveEvaluationReport(
                total_samples=0,
                accept_count=0,
                reject_count=0,
                abstain_count=0,
                coverage=0.0,
                selective_accuracy=0.0,
                selective_risk=0.0,
                aurc=0.0,
                thresholds=thresholds,
            )

        n = len(decisions)
        accepts = 0
        rejects = 0
        abstains = 0
        errors = 0
        corrects = 0

        breakdown: dict[str, int] = {
            AbstentionReason.LOW_CONFIDENCE.value: 0,
            AbstentionReason.EVIDENCE_CONFLICT.value: 0,
            AbstentionReason.MODALITY_GAP.value: 0,
            AbstentionReason.AMBIGUOUS_EXECUTION.value: 0,
        }

        for d, y in zip(decisions, ground_truth, strict=True):
            if d.verdict == PatchVerdict.ACCEPT:
                accepts += 1
                if y == 1:
                    corrects += 1
                else:
                    errors += 1
            elif d.verdict == PatchVerdict.REJECT:
                rejects += 1
                if y == 0:
                    corrects += 1
                else:
                    errors += 1
            else:
                abstains += 1
                if d.abstention_reason:
                    breakdown[d.abstention_reason.value] = (
                        breakdown.get(d.abstention_reason.value, 0) + 1
                    )

        n_decided = accepts + rejects
        coverage = round(n_decided / n, 4)
        if n_decided > 0:
            sel_acc = round(corrects / n_decided, 4)
            sel_risk = round(errors / n_decided, 4)
        else:
            sel_acc = 0.0
            sel_risk = 0.0

        # Construct Risk-Coverage Curve across threshold sweeps if probs provided
        rc_points: list[RiskCoveragePoint] = []
        aurc = 0.0

        if all_calibrated_probs and len(all_calibrated_probs) == n:
            # Sweep threshold delta from 0.0 to 0.45
            deltas = [i * 0.05 for i in range(10)]
            for delta in deltas:
                t_l = round(max(0.0, 0.50 - delta), 3)
                t_h = round(min(1.0, 0.50 + delta), 3)
                if t_l >= t_h:
                    continue
                d_cnt = 0
                e_cnt = 0
                for p, y in zip(all_calibrated_probs, ground_truth, strict=True):
                    if p >= t_h:
                        d_cnt += 1
                        if y != 1:
                            e_cnt += 1
                    elif p <= t_l:
                        d_cnt += 1
                        if y != 0:
                            e_cnt += 1

                c_val = round(d_cnt / n, 4)
                r_val = round(e_cnt / d_cnt, 4) if d_cnt > 0 else 0.0
                a_val = round(1.0 - r_val, 4) if d_cnt > 0 else 0.0
                rc_points.append(
                    RiskCoveragePoint(
                        coverage=c_val,
                        selective_risk=r_val,
                        selective_accuracy=a_val,
                        tau_low=t_l,
                        tau_high=t_h,
                    )
                )

            # Sort RC points by coverage ascending
            rc_points.sort(key=lambda pt: pt.coverage)
            # Compute AURC via trapezoidal rule
            for i in range(len(rc_points) - 1):
                cov_diff = rc_points[i + 1].coverage - rc_points[i].coverage
                avg_risk = (rc_points[i].selective_risk + rc_points[i + 1].selective_risk) / 2.0
                aurc += cov_diff * avg_risk
            aurc = round(aurc, 4)

        notes = [
            f"Evaluated on {n} test patches under frozen thresholds "
            f"(tau_low={thresholds.tau_low}, tau_high={thresholds.tau_high}).",
            f"Coverage={coverage:.2%} ({n_decided}/{n} decided), "
            f"Selective Accuracy={sel_acc:.2%}, Selective Risk={sel_risk:.2%}.",
            f"Abstentions: {abstains}/{n} ({breakdown}).",
        ]

        return SelectiveEvaluationReport(
            total_samples=n,
            accept_count=accepts,
            reject_count=rejects,
            abstain_count=abstains,
            coverage=coverage,
            selective_accuracy=sel_acc,
            selective_risk=sel_risk,
            aurc=aurc,
            thresholds=thresholds,
            abstention_breakdown=breakdown,
            rc_curve=rc_points,
            evaluation_notes=notes,
        )
