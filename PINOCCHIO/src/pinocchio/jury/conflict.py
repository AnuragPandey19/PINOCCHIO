"""Conflict detection engine for Phase 8 Evidence Jury.

Implements explicit conflict categorization:
1. JURY_CONFLICT: Support and oppose opinions both substantial.
2. EVIDENCE_CONFLICT: Contradictory citations of repository artifacts.
3. GROUNDING_GAP: High ratio of unsupported claims.
4. OVERFITTING_CONFLICT: Overfitting flags vs legitimate boundary/regression tests.
5. CI_JURY_CONFLICT: CI says PASS but jury identifies unresolved semantic risk.
6. NO_EVIDENCE: Insufficient repository evidence retrieved.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from pinocchio.jury.models import (
    ConflictSeverity,
    ConflictType,
    JuryConflict,
    JuryOpinion,
    JuryRole,
    SupportLevel,
    VerdictSignal,
)

if TYPE_CHECKING:
    from pinocchio.jury.models import JuryAgreementMetrics


class JuryConflictDetector:
    """Detects and categorizes evidence conflicts, modality gaps, and opinion divergence."""

    @classmethod
    def detect_conflicts(
        cls,
        opinions: list[JuryOpinion],
        metrics: JuryAgreementMetrics,
        ci_status: str | None = None,
        evidence_pool: dict[str, str] | None = None,
    ) -> list[JuryConflict]:
        """Exhaustively inspect opinions, metrics, and CI status for structured conflicts."""
        conflicts: list[JuryConflict] = []
        pool = evidence_pool or {}

        # 1. NO_EVIDENCE Conflict
        if len(pool) == 0 and metrics.evidence_coverage == 0.0:
            conflicts.append(
                JuryConflict(
                    conflict_type=ConflictType.NO_EVIDENCE,
                    involved_roles=[op.role for op in opinions],
                    supporting_evidence=[],
                    description=(
                        "Jury operates with zero retrieved repository evidence chunks; "
                        "semantic claims cannot be verified against repository context."
                    ),
                    severity=ConflictSeverity.HIGH,
                    recommended_action=(
                        "Execute wider context retrieval or abstain under MODALITY_GAP."
                    ),
                )
            )

        # 2. JURY_CONFLICT: Substantial support and oppose both present
        supporting_ops = [o for o in opinions if o.verdict_signal == VerdictSignal.SUPPORT]
        opposing_ops = [o for o in opinions if o.verdict_signal == VerdictSignal.OPPOSE]

        if supporting_ops and opposing_ops:
            severity = (
                ConflictSeverity.HIGH
                if (metrics.support_ratio >= 0.20 and metrics.oppose_ratio >= 0.20)
                else ConflictSeverity.MEDIUM
            )
            support_roles = [o.role for o in supporting_ops]
            oppose_roles = [o.role for o in opposing_ops]
            desc = (
                f"Substantial jury divergence: {len(supporting_ops)} role(s) SUPPORT "
                f"while {len(opposing_ops)} role(s) OPPOSE."
            )
            action = "Escalate to Tier 3 deep inspection or human review; preserve abstention."
            conflicts.append(
                JuryConflict(
                    conflict_type=ConflictType.JURY_CONFLICT,
                    involved_roles=support_roles + oppose_roles,
                    supporting_evidence=list({ref for o in opinions for ref in o.evidence_refs})[
                        :5
                    ],
                    description=desc,
                    severity=severity,
                    recommended_action=action,
                )
            )

        # 3. GROUNDING_GAP: High ratio of claims lack evidence references
        if metrics.unsupported_claim_ratio >= 0.25:
            severity = (
                ConflictSeverity.HIGH
                if metrics.unsupported_claim_ratio >= 0.50
                else ConflictSeverity.MEDIUM
            )
            ungrounded_roles = [
                op.role
                for op in opinions
                if any(c.support_level == SupportLevel.UNSUPPORTED for c in op.claims)
            ]
            desc = (
                f"Grounding gap detected: {metrics.unsupported_claims}/{metrics.total_claims} "
                f"({metrics.unsupported_claim_ratio:.1%}) claims lack supporting evidence."
            )
            conflicts.append(
                JuryConflict(
                    conflict_type=ConflictType.GROUNDING_GAP,
                    involved_roles=ungrounded_roles or [JuryRole.EVIDENCE_GROUNDING],
                    supporting_evidence=[],
                    description=desc,
                    severity=severity,
                    recommended_action=(
                        "Query targeted repository chunks to corroborate unsupported claims."
                    ),
                )
            )

        # 4. OVERFITTING_CONFLICT: Overfitting agent flags concern vs legitimate boundary/intent
        ovf_op = next((o for o in opinions if o.role == JuryRole.OVERFITTING), None)
        intent_op = next((o for o in opinions if o.role == JuryRole.PATCH_INTENT), None)
        corr_op = next((o for o in opinions if o.role == JuryRole.CORRECTNESS), None)

        has_ovf_oppose = ovf_op is not None and ovf_op.verdict_signal == VerdictSignal.OPPOSE
        has_intent_or_corr_support = (
            intent_op is not None and intent_op.verdict_signal == VerdictSignal.SUPPORT
        ) or (corr_op is not None and corr_op.verdict_signal == VerdictSignal.SUPPORT)

        if has_ovf_oppose and has_intent_or_corr_support and ovf_op is not None:
            involved = [
                r
                for r in [
                    JuryRole.OVERFITTING,
                    JuryRole.PATCH_INTENT,
                    JuryRole.CORRECTNESS,
                ]
                if any(o.role == r for o in opinions)
            ]
            desc = (
                "Overfitting agent flags test-specificity or suspicious constants, "
                "whereas intent/correctness evidence indicates legitimate fix or boundary test."
            )
            conflicts.append(
                JuryConflict(
                    conflict_type=ConflictType.OVERFITTING_CONFLICT,
                    involved_roles=involved,
                    supporting_evidence=list(set(ovf_op.evidence_refs))[:4],
                    description=desc,
                    severity=ConflictSeverity.MEDIUM,
                    recommended_action=(
                        "Perform manual inspection to distinguish TEST_SPECIFIC_CONSTANT "
                        "from legitimate regression testing."
                    ),
                )
            )

        # 5. CI_JURY_CONFLICT: CI says PASS, but jury identifies unresolved semantic risk
        ci_clean = ci_status is not None and ci_status.upper() in {"PASS", "SUCCESS"}
        semantic_risk = [
            o
            for o in opinions
            if o.role in {JuryRole.CORRECTNESS, JuryRole.EDGE_CASE}
            and (
                o.verdict_signal == VerdictSignal.OPPOSE
                or (
                    o.verdict_signal == VerdictSignal.UNCERTAIN
                    and any("risk" in u.lower() or "error" in u.lower() for u in o.uncertainties)
                )
            )
        ]
        if ci_clean and semantic_risk:
            desc = (
                f"CI execution reported {ci_status}, but {len(semantic_risk)} jury member(s) "
                "identify unhandled semantic defects or boundary risks."
            )
            action = (
                "Do not blindly trust CI PASS; synthesize targeted edge-case tests "
                "for the unverified code path."
            )
            conflicts.append(
                JuryConflict(
                    conflict_type=ConflictType.CI_JURY_CONFLICT,
                    involved_roles=[o.role for o in semantic_risk],
                    supporting_evidence=list(
                        {ref for o in semantic_risk for ref in o.evidence_refs}
                    )[:5],
                    description=desc,
                    severity=ConflictSeverity.HIGH,
                    recommended_action=action,
                )
            )

        # 6. EVIDENCE_CONFLICT: Opposing claims citing overlapping evidence chunks
        if supporting_ops and opposing_ops:
            overlapping_refs: set[str] = set()
            for s_op in supporting_ops:
                for s_ref in s_op.evidence_refs:
                    if s_ref in {"patch_diff", "ci_execution"}:
                        continue
                    for o_op in opposing_ops:
                        if s_ref in o_op.evidence_refs:
                            overlapping_refs.add(s_ref)

            if overlapping_refs:
                c_refs = list(overlapping_refs)
                desc = (
                    f"Contradictory interpretations of identical repository chunk(s): "
                    f"{', '.join(c_refs[:3])}."
                )
                action = "Inspect cited repository chunks for subtle invariant violations."
                conflicts.append(
                    JuryConflict(
                        conflict_type=ConflictType.EVIDENCE_CONFLICT,
                        involved_roles=[o.role for o in supporting_ops + opposing_ops],
                        supporting_evidence=c_refs[:5],
                        description=desc,
                        severity=ConflictSeverity.HIGH,
                        recommended_action=action,
                    )
                )

        return conflicts
