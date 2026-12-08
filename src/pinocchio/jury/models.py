"""Data models for Phase 8: Advanced Evidence Jury.

Defines:
1. JuryRole: Role-specialized verification agents.
2. VerdictSignal: SUPPORT, OPPOSE, UNCERTAIN.
3. SupportLevel: DIRECT, INDIRECT, UNSUPPORTED grounding levels.
4. ConflictType: JURY_CONFLICT, EVIDENCE_CONFLICT, GROUNDING_GAP,
   OVERFITTING_CONFLICT, CI_JURY_CONFLICT, NO_EVIDENCE.
5. ConflictSeverity: LOW, MEDIUM, HIGH.
6. Claim: Grounded atomic assertion with citations and support level.
7. JuryOpinion: Structured output for each jury member (confidence is NOT P(correct)).
8. JuryConflict: Explicitly typed disagreement or evidence contradiction.
9. JuryAgreementMetrics: Deterministic consensus metrics without probability multiplication.
10. JuryRunProvenance: Reproducibility trace for Run Ledger V2 integration.
11. JuryReport: Final aggregated evidence jury report.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any


class JuryRole(StrEnum):
    """Role-specialized evidence agents forming the Phase 8 jury."""

    PATCH_INTENT = "PATCH_INTENT"
    CORRECTNESS = "CORRECTNESS"
    OVERFITTING = "OVERFITTING"
    EDGE_CASE = "EDGE_CASE"
    EVIDENCE_GROUNDING = "EVIDENCE_GROUNDING"


class VerdictSignal(StrEnum):
    """Directional verdict signal returned by a jury member.

    IMPORTANT: A verdict signal is an evidence corroboration opinion,
    NOT a calibrated classification decision.
    """

    SUPPORT = "SUPPORT"
    OPPOSE = "OPPOSE"
    UNCERTAIN = "UNCERTAIN"


class SupportLevel(StrEnum):
    """Degree of grounding for an individual claim against repository evidence."""

    DIRECT = "DIRECT"  # Explicitly cited in patch, source, test, or CI chunk
    INDIRECT = "INDIRECT"  # Inferred from surrounding architectural context
    UNSUPPORTED = "UNSUPPORTED"  # Speculative claim lacking repository evidence backing


class ConflictType(StrEnum):
    """Explicit taxonomy of evidence and semantic conflicts."""

    JURY_CONFLICT = "JURY_CONFLICT"  # Substantial opposition between jury opinions
    EVIDENCE_CONFLICT = "EVIDENCE_CONFLICT"  # Contradictory citations of repository artifacts
    GROUNDING_GAP = "GROUNDING_GAP"  # Claims ungrounded in repository evidence
    OVERFITTING_CONFLICT = (
        "OVERFITTING_CONFLICT"  # Heuristic flags vs legitimate boundary/regression tests
    )
    CI_JURY_CONFLICT = "CI_JURY_CONFLICT"  # CI says PASS but jury identifies semantic risk
    NO_EVIDENCE = "NO_EVIDENCE"  # Insufficient repository evidence retrieved


class ConflictSeverity(StrEnum):
    """Severity of identified evidence or semantic conflict."""

    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"


@dataclass(frozen=True)
class Claim:
    """An individual structured claim made by an evidence agent."""

    text: str
    evidence_refs: list[str] = field(default_factory=list)
    support_level: SupportLevel = SupportLevel.UNSUPPORTED

    def to_dict(self) -> dict[str, Any]:
        """Serialize claim to dictionary."""
        return {
            "text": self.text,
            "evidence_refs": list(self.evidence_refs),
            "support_level": self.support_level.value,
        }


@dataclass(frozen=True)
class JuryOpinion:
    """Structured opinion produced by an individual jury member.

    CRITICAL SCIENTIFIC INVARIANT:
    `confidence` is a subjective model confidence score [0, 1].
    It is NOT a calibrated probability of correctness P(correct).
    Never multiply jury confidences or treat agents as statistically independent.
    """

    role: JuryRole
    verdict_signal: VerdictSignal
    confidence: float
    claims: list[Claim] = field(default_factory=list)
    evidence_refs: list[str] = field(default_factory=list)
    uncertainties: list[str] = field(default_factory=list)
    assumptions: list[str] = field(default_factory=list)
    reasoning_summary: str = ""
    is_fallback: bool = False
    # v4: why the model was not used for this opinion ("no model configured", the error). Empty when it was.
    fallback_reason: str = ""
    tokens_used: int = 0
    latency_ms: float = 0.0
    model_name: str = ""
    estimated_cost: float | None = None
    cost_status: str = "UNKNOWN"

    def __post_init__(self) -> None:
        if not (0.0 <= self.confidence <= 1.0):
            raise ValueError(
                f"Jury opinion confidence must be in [0.0, 1.0], got {self.confidence}"
            )

    def to_dict(self) -> dict[str, Any]:
        """Serialize jury opinion to dictionary."""
        return {
            "role": self.role.value,
            "verdict_signal": self.verdict_signal.value,
            "confidence": self.confidence,
            "claims": [c.to_dict() for c in self.claims],
            "evidence_refs": list(self.evidence_refs),
            "uncertainties": list(self.uncertainties),
            "assumptions": list(self.assumptions),
            "reasoning_summary": self.reasoning_summary,
            "is_fallback": self.is_fallback,
            "fallback_reason": self.fallback_reason,
            "tokens_used": self.tokens_used,
            "latency_ms": self.latency_ms,
            "model_name": self.model_name,
            "estimated_cost": self.estimated_cost,
            "cost_status": self.cost_status,
        }


@dataclass(frozen=True)
class JuryConflict:
    """Explicit structured record of an evidence or opinion conflict."""

    conflict_type: ConflictType
    involved_roles: list[JuryRole]
    supporting_evidence: list[str]
    description: str
    severity: ConflictSeverity
    recommended_action: str

    def to_dict(self) -> dict[str, Any]:
        """Serialize conflict to dictionary."""
        return {
            "conflict_type": self.conflict_type.value,
            "involved_roles": [r.value for r in self.involved_roles],
            "supporting_evidence": list(self.supporting_evidence),
            "description": self.description,
            "severity": self.severity.value,
            "recommended_action": self.recommended_action,
        }


@dataclass(frozen=True)
class JuryAgreementMetrics:
    """Deterministic aggregation metrics for jury consensus.

    NO PROBABILITY MULTIPLICATION:
    Consensus is measured via deterministic ratios and coverage bounds,
    never by joint probability products.
    """

    role_agreement_ratio: float
    support_ratio: float
    oppose_ratio: float
    uncertainty_ratio: float
    evidence_coverage: float
    unsupported_claim_ratio: float
    total_claims: int = 0
    unsupported_claims: int = 0
    total_opinions: int = 0

    def to_dict(self) -> dict[str, Any]:
        """Serialize metrics to dictionary."""
        return {
            "role_agreement_ratio": self.role_agreement_ratio,
            "support_ratio": self.support_ratio,
            "oppose_ratio": self.oppose_ratio,
            "uncertainty_ratio": self.uncertainty_ratio,
            "evidence_coverage": self.evidence_coverage,
            "unsupported_claim_ratio": self.unsupported_claim_ratio,
            "total_claims": self.total_claims,
            "unsupported_claims": self.unsupported_claims,
            "total_opinions": self.total_opinions,
        }


@dataclass(frozen=True)
class JuryRunProvenance:
    """Audit provenance capturing execution facts for reproducibility."""

    run_id: str
    patch_hash: str
    timestamp_utc: str
    requested_model: str = "None"
    actual_model: str = "unknown"
    provider: str = "None"
    evidence_ids: list[str] = field(default_factory=list)
    deterministic_seed: int | None = None
    budget_cap_usd: float | None = None
    budget_exhausted: bool = False

    def to_dict(self) -> dict[str, Any]:
        """Serialize provenance to dictionary."""
        return {
            "run_id": self.run_id,
            "patch_hash": self.patch_hash,
            "timestamp_utc": self.timestamp_utc,
            "requested_model": self.requested_model,
            "actual_model": self.actual_model,
            "provider": self.provider,
            "evidence_ids": list(self.evidence_ids),
            "deterministic_seed": self.deterministic_seed,
            "budget_cap_usd": self.budget_cap_usd,
            "budget_exhausted": self.budget_exhausted,
        }


@dataclass(frozen=True)
class JuryReport:
    """Comprehensive structured report produced by the Phase 8 Evidence Jury.

    Serves as an evidence corroboration layer feeding into Phase 7 escalation
    and Phase 6 selective classification without overriding frozen thresholds.
    """

    opinions: list[JuryOpinion]
    metrics: JuryAgreementMetrics
    conflicts: list[JuryConflict] = field(default_factory=list)
    provenance: JuryRunProvenance = field(
        default_factory=lambda: JuryRunProvenance(
            run_id="unknown",
            patch_hash="unknown",
            timestamp_utc="",
        )
    )
    has_high_severity_conflict: bool = False
    recommended_escalation: bool = False
    total_tokens: int = 0
    total_usd: float | None = None
    cost_status: str = "UNKNOWN"
    summary_verdict_signal: VerdictSignal = VerdictSignal.UNCERTAIN
    summary_explanation: str = ""

    def to_dict(self) -> dict[str, Any]:
        """Serialize full jury report to dictionary."""
        return {
            "opinions": [o.to_dict() for o in self.opinions],
            "metrics": self.metrics.to_dict(),
            "conflicts": [c.to_dict() for c in self.conflicts],
            "provenance": self.provenance.to_dict(),
            "has_high_severity_conflict": self.has_high_severity_conflict,
            "recommended_escalation": self.recommended_escalation,
            "total_tokens": self.total_tokens,
            "total_usd": self.total_usd,
            "cost_status": self.cost_status,
            "summary_verdict_signal": self.summary_verdict_signal.value,
            "summary_explanation": self.summary_explanation,
        }
