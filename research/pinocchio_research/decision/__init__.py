"""Phase 6: Selective Classification and Abstention.

Provides:
- Three-way decision space: ACCEPT, REJECT, ABSTAIN
- Multi-modal structural abstention triggers (conflict, modality gap, ambiguous execution)
- Threshold optimization strictly on calibration split
- Selective classification evaluation: coverage, selective risk, RC curve, and AURC
"""

from pinocchio_research.decision.evaluation import SelectiveClassificationEvaluator
from pinocchio.core.decision.models import (
    AbstentionReason,
    DecisionThresholds,
    PatchVerdict,
    RiskCoveragePoint,
    SelectiveDecision,
    SelectiveEvaluationReport,
)
from pinocchio_research.decision.optimizer import ThresholdOptimizer
from pinocchio.core.decision.policy import DecisionPolicy

__all__ = [
    "AbstentionReason",
    "DecisionPolicy",
    "DecisionThresholds",
    "PatchVerdict",
    "RiskCoveragePoint",
    "SelectiveClassificationEvaluator",
    "SelectiveDecision",
    "SelectiveEvaluationReport",
    "ThresholdOptimizer",
]
