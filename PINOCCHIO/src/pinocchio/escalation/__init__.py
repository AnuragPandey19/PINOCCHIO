"""Phase 7: Cost-Aware Escalation Policies.

Provides:
- Hierarchical verification tiers: TIER_1, TIER_2, TIER_3
- Trigger-based escalation policy with budget caps and diminishing-returns guards
- Controller orchestrating re-verification, re-fusion, and re-decision
- Escalation evaluation measuring resolution rate, efficiency, and baseline cost reduction
"""

from pinocchio.escalation.controller import EscalationController
from pinocchio.escalation.evaluation import (
    EscalationBenchmarkReport,
    EscalationEvaluator,
    StrategyPerformanceRecord,
)
from pinocchio.escalation.models import (
    EscalationBudget,
    EscalationResult,
    EscalationStepRecord,
    EscalationStopReason,
    VerificationTier,
)
from pinocchio.escalation.policy import EscalationPolicy

__all__ = [
    "EscalationBenchmarkReport",
    "EscalationBudget",
    "EscalationController",
    "EscalationEvaluator",
    "EscalationPolicy",
    "EscalationResult",
    "EscalationStepRecord",
    "EscalationStopReason",
    "StrategyPerformanceRecord",
    "VerificationTier",
]
