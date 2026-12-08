"""Multi-Model Cross-Checking and Agreement Analysis for Patch Understanding.

Compares independent understandings from two models (e.g., Model A vs Model B)
to measure consensus before escalating to the Evidence Jury or recommending ABSTAIN.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

from pinocchio.ingest.widen.llm_understanding import StructuredPatchUnderstanding

logger = logging.getLogger(__name__)


def _jaccard_similarity(list_a: list[str], list_b: list[str]) -> float:
    """Calculate Jaccard similarity over normalized token lists."""
    set_a = {x.lower().strip() for x in list_a if x.strip()}
    set_b = {x.lower().strip() for x in list_b if x.strip()}
    if not set_a and not set_b:
        return 1.0
    if not set_a or not set_b:
        return 0.0
    intersection = len(set_a.intersection(set_b))
    union = len(set_a.union(set_b))
    return intersection / union if union > 0 else 0.0


@dataclass
class ModelAgreementReport:
    """Consensus and divergence report between two model understandings."""

    agreement_score: float  # 0.0 to 1.0
    is_concordant: bool  # True if agreement meets consensus threshold
    escalate_to_abstain: bool  # True if severe disagreement indicates ambiguity
    symbol_agreement: float
    dependency_agreement: float
    edge_case_agreement: float
    consensus_symbols: list[str] = field(default_factory=list)
    divergences: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "agreement_score": round(self.agreement_score, 3),
            "is_concordant": self.is_concordant,
            "escalate_to_abstain": self.escalate_to_abstain,
            "symbol_agreement": round(self.symbol_agreement, 3),
            "dependency_agreement": round(self.dependency_agreement, 3),
            "edge_case_agreement": round(self.edge_case_agreement, 3),
            "consensus_symbols": self.consensus_symbols,
            "divergences": self.divergences,
        }


def evaluate_cross_model_agreement(
    model_a: StructuredPatchUnderstanding,
    model_b: StructuredPatchUnderstanding,
    threshold: float = 0.60,
) -> ModelAgreementReport:
    """Compare two independent patch understandings to check for agreement."""
    # 1. Affected symbols agreement (highest weight)
    sym_a = model_a.affected_symbols
    sym_b = model_b.affected_symbols
    sym_sim = _jaccard_similarity(sym_a, sym_b)

    consensus_syms = list({s for s in sym_a if any(s.lower() == sb.lower() for sb in sym_b)})

    # 2. Dependencies agreement
    dep_sim = _jaccard_similarity(model_a.dependencies, model_b.dependencies)

    # 3. Edge cases agreement
    edge_sim = _jaccard_similarity(model_a.suspected_edge_cases, model_b.suspected_edge_cases)

    # Weighted agreement score: 50% symbols, 30% dependencies, 20% edge cases
    overall_agreement = (0.50 * sym_sim) + (0.30 * dep_sim) + (0.20 * edge_sim)

    divergences: list[str] = []
    if sym_sim < 0.50:
        msg = (
            f"Divergent affected symbols: Model A identified {sym_a}, "
            f"but Model B identified {sym_b}"
        )
        divergences.append(msg)
    if dep_sim < 0.40:
        divergences.append("Disagreement on likely functional dependencies")
    if abs(model_a.confidence - model_b.confidence) > 0.40:
        divergences.append(
            f"High confidence disparity: Model A ({model_a.confidence:.2f}) vs "
            f"Model B ({model_b.confidence:.2f})"
        )

    is_concordant = overall_agreement >= threshold
    has_symbols = bool(sym_a) and bool(sym_b)
    escalate_to_abstain = overall_agreement < 0.35 or (has_symbols and not consensus_syms)

    return ModelAgreementReport(
        agreement_score=overall_agreement,
        is_concordant=is_concordant,
        escalate_to_abstain=escalate_to_abstain,
        symbol_agreement=sym_sim,
        dependency_agreement=dep_sim,
        edge_case_agreement=edge_sim,
        consensus_symbols=consensus_syms,
        divergences=divergences,
    )
