"""Phase 8: Advanced Evidence Jury for PINOCCHIO.

Provides structured multi-view corroboration, agreement metrics, grounding audits,
and conflict detection across independent evidence viewpoints.
"""

from __future__ import annotations

from pinocchio.jury.agents import (
    BaseJuryAgent,
    CorrectnessAgent,
    EdgeCaseAgent,
    EvidenceGroundingAgent,
    OverfittingAgent,
    PatchIntentAgent,
)
from pinocchio.jury.aggregator import JuryAggregator
from pinocchio.jury.conflict import JuryConflictDetector
from pinocchio.jury.engine import EvidenceJuryEngine
from pinocchio.jury.models import (
    Claim,
    ConflictSeverity,
    ConflictType,
    JuryAgreementMetrics,
    JuryConflict,
    JuryOpinion,
    JuryReport,
    JuryRole,
    JuryRunProvenance,
    SupportLevel,
    VerdictSignal,
)

__all__ = [
    "BaseJuryAgent",
    "Claim",
    "ConflictSeverity",
    "ConflictType",
    "CorrectnessAgent",
    "EdgeCaseAgent",
    "EvidenceGroundingAgent",
    "EvidenceJuryEngine",
    "JuryAgreementMetrics",
    "JuryConflict",
    "JuryConflictDetector",
    "JuryOpinion",
    "JuryReport",
    "JuryRole",
    "JuryRunProvenance",
    "OverfittingAgent",
    "PatchIntentAgent",
    "SupportLevel",
    "VerdictSignal",
    "JuryAggregator",
]
