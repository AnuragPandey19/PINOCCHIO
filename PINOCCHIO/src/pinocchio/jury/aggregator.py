"""Deterministic aggregator for Phase 8 Evidence Jury.

Calculates:
- role_agreement_ratio
- support_ratio
- oppose_ratio
- uncertainty_ratio
- evidence_coverage
- unsupported_claim_ratio

CRITICAL SCIENTIFIC INVARIANTS:
1. Do NOT treat agents as statistically independent.
2. Do NOT multiply probabilities from different agents.
3. Do NOT claim that N agents agreeing means N times stronger probability.
4. The jury is an evidence corroboration layer, NOT a probability multiplier.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from pinocchio.jury.models import (
    ConflictSeverity,
    JuryAgreementMetrics,
    JuryOpinion,
    SupportLevel,
    VerdictSignal,
)

if TYPE_CHECKING:
    from pinocchio.jury.models import JuryConflict


class JuryAggregator:
    """Computes deterministic consensus and coverage metrics across jury opinions."""

    @classmethod
    def aggregate_metrics(
        cls,
        opinions: list[JuryOpinion],
        evidence_pool: dict[str, str] | None = None,
    ) -> JuryAgreementMetrics:
        """Compute deterministic agreement ratios without probability multiplication."""
        pool = evidence_pool or {}
        n_ops = len(opinions)
        if n_ops == 0:
            return JuryAgreementMetrics(
                role_agreement_ratio=0.0,
                support_ratio=0.0,
                oppose_ratio=0.0,
                uncertainty_ratio=1.0,
                evidence_coverage=0.0,
                unsupported_claim_ratio=0.0,
                total_claims=0,
                unsupported_claims=0,
                total_opinions=0,
            )

        n_support = sum(1 for o in opinions if o.verdict_signal == VerdictSignal.SUPPORT)
        n_oppose = sum(1 for o in opinions if o.verdict_signal == VerdictSignal.OPPOSE)
        n_uncertain = sum(1 for o in opinions if o.verdict_signal == VerdictSignal.UNCERTAIN)

        support_ratio = n_support / n_ops
        oppose_ratio = n_oppose / n_ops
        uncertain_ratio = n_uncertain / n_ops

        # Decisive agreement ratio
        n_decisive = n_support + n_oppose
        if n_decisive > 0:
            majority_count = max(n_support, n_oppose)
            role_agreement_ratio = majority_count / n_decisive
        else:
            role_agreement_ratio = 1.0

        # Claims & grounding
        all_claims = [c for o in opinions for c in o.claims]
        total_claims = len(all_claims)
        unsupported_claims = sum(
            1 for c in all_claims if c.support_level == SupportLevel.UNSUPPORTED
        )
        unsupported_ratio = (unsupported_claims / total_claims) if total_claims > 0 else 0.0

        # Evidence coverage
        cited_keys: set[str] = set()
        for o in opinions:
            for ref in o.evidence_refs:
                if ref in pool:
                    cited_keys.add(ref)
            for c in o.claims:
                for ref in c.evidence_refs:
                    if ref in pool:
                        cited_keys.add(ref)

        coverage = len(cited_keys) / len(pool) if pool else 0.0

        return JuryAgreementMetrics(
            role_agreement_ratio=round(role_agreement_ratio, 4),
            support_ratio=round(support_ratio, 4),
            oppose_ratio=round(oppose_ratio, 4),
            uncertainty_ratio=round(uncertain_ratio, 4),
            evidence_coverage=round(coverage, 4),
            unsupported_claim_ratio=round(unsupported_ratio, 4),
            total_claims=total_claims,
            unsupported_claims=unsupported_claims,
            total_opinions=n_ops,
        )

    @classmethod
    def determine_summary_signal(
        cls,
        metrics: JuryAgreementMetrics,
        conflicts: list[JuryConflict],
    ) -> tuple[VerdictSignal, str]:
        """Compute the deterministic summary jury signal and explanation.

        Never produces ACCEPT or REJECT: returns an evidence corroboration signal
        (SUPPORT, OPPOSE, or UNCERTAIN).
        """
        has_high_conflict = any(c.severity == ConflictSeverity.HIGH for c in conflicts)
        if has_high_conflict:
            high_conf_names = [
                c.conflict_type.value for c in conflicts if c.severity == ConflictSeverity.HIGH
            ]
            joined_names = ", ".join(high_conf_names)
            msg = f"Jury consensus blocked by HIGH severity conflict(s): {joined_names}."
            return (VerdictSignal.UNCERTAIN, msg)

        if metrics.support_ratio >= 0.60 and metrics.oppose_ratio == 0.0:
            msg = (
                f"Jury corroborates patch: {metrics.support_ratio:.0%} support "
                "across roles with zero opposition."
            )
            return (VerdictSignal.SUPPORT, msg)

        if metrics.oppose_ratio >= 0.60 and metrics.support_ratio == 0.0:
            msg = (
                f"Jury identifies semantic defects: {metrics.oppose_ratio:.0%} "
                "opposition across roles."
            )
            return (VerdictSignal.OPPOSE, msg)

        return (
            VerdictSignal.UNCERTAIN,
            f"Jury split or inconclusive: support={metrics.support_ratio:.0%}, "
            f"oppose={metrics.oppose_ratio:.0%}, uncertain={metrics.uncertainty_ratio:.0%}.",
        )
