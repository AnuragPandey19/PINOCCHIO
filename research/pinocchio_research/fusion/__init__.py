"""Phase 4: Grounded Evidence Fusion.

Provides:
- Multi-layer evidence integration across CI, Overfitting, and LLM/RAG context
- Step-by-step interpretable evidence breakdown
- Computation of uncalibrated soft_score in [0.0, 1.0]

CRITICAL BOUNDARY:
- soft_score != P(correct | evidence)
- No final patch verdicts (ACCEPT / REJECT)
- Calibration is strictly deferred to Phase 5
"""

from pinocchio_research.fusion.engine import GroundedEvidenceFusionEngine
from pinocchio.core.fusion_models import EvidenceBreakdown, FusedEvidenceReport, LayerContribution

__all__ = [
    "EvidenceBreakdown",
    "FusedEvidenceReport",
    "GroundedEvidenceFusionEngine",
    "LayerContribution",
]
