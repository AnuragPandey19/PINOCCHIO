"""Retrieval Evaluation Metrics for PINOCCHIO RAG.

Calculates:
- Precision@K
- Recall@K
- Mean Reciprocal Rank (MRR)
- Normalized Discounted Cumulative Gain (nDCG@K)
- Token Efficiency: relevant_tokens / total_selected_tokens
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any


def precision_at_k(retrieved: list[str], gold: set[str] | list[str], k: int) -> float:
    """Calculate Precision@K: fraction of top-K retrieved items that are relevant."""
    if k <= 0 or not retrieved:
        return 0.0
    top_k = retrieved[:k]
    gold_set = set(gold)
    hits = sum(1 for item in top_k if item in gold_set)
    return hits / min(k, len(top_k))


def recall_at_k(retrieved: list[str], gold: set[str] | list[str], k: int) -> float:
    """Calculate Recall@K: fraction of all relevant items found in top-K."""
    gold_set = set(gold)
    if not gold_set or k <= 0:
        return 0.0
    top_k = retrieved[:k]
    hits = sum(1 for item in top_k if item in gold_set)
    return hits / len(gold_set)


def mean_reciprocal_rank(retrieved: list[str], gold: set[str] | list[str]) -> float:
    """Calculate Reciprocal Rank (RR): 1 / rank of first relevant item."""
    gold_set = set(gold)
    for rank, item in enumerate(retrieved, start=1):
        if item in gold_set:
            return 1.0 / rank
    return 0.0


def dcg_at_k(retrieved: list[str], gold: set[str] | list[str], k: int) -> float:
    """Calculate Discounted Cumulative Gain at rank K."""
    gold_set = set(gold)
    score = 0.0
    for rank, item in enumerate(retrieved[:k], start=1):
        rel = 1.0 if item in gold_set else 0.0
        score += rel / math.log2(rank + 1)
    return score


def ndcg_at_k(retrieved: list[str], gold: set[str] | list[str], k: int) -> float:
    """Calculate Normalized Discounted Cumulative Gain at rank K."""
    actual_dcg = dcg_at_k(retrieved, gold, k)
    if actual_dcg == 0.0:
        return 0.0

    # Ideal DCG: all relevant items ranked first
    gold_set = set(gold)
    ideal_retrieved = list(gold_set) + [x for x in retrieved if x not in gold_set]
    ideal_dcg = dcg_at_k(ideal_retrieved, gold, k)
    return actual_dcg / ideal_dcg if ideal_dcg > 0 else 0.0


def token_efficiency(selected_tokens: int, relevant_tokens: int) -> float:
    """Calculate token efficiency ratio.

    Measures how much useful evidence was retrieved per token consumed.
    """
    if selected_tokens <= 0:
        return 0.0
    return min(1.0, max(0.0, relevant_tokens / selected_tokens))


@dataclass
class RetrievalEvaluationReport:
    """Standardized benchmark report for RAG retrieval."""

    mrr: float
    precision_at_k: dict[int, float] = field(default_factory=dict)
    recall_at_k: dict[int, float] = field(default_factory=dict)
    ndcg_at_k: dict[int, float] = field(default_factory=dict)
    token_efficiency: float = 0.0
    total_tokens: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "mrr": round(self.mrr, 4),
            "precision_at_k": {k: round(v, 4) for k, v in self.precision_at_k.items()},
            "recall_at_k": {k: round(v, 4) for k, v in self.recall_at_k.items()},
            "ndcg_at_k": {k: round(v, 4) for k, v in self.ndcg_at_k.items()},
            "token_efficiency": round(self.token_efficiency, 4),
            "total_tokens": self.total_tokens,
        }


def evaluate_retrieval(
    retrieved_chunk_ids: list[str],
    gold_chunk_ids: list[str] | set[str],
    total_tokens: int = 0,
    relevant_tokens: int = 0,
    k_values: tuple[int, ...] = (1, 3, 5, 10),
) -> RetrievalEvaluationReport:
    """Compute comprehensive evaluation metrics for a retrieval run."""
    precisions = {k: precision_at_k(retrieved_chunk_ids, gold_chunk_ids, k) for k in k_values}
    recalls = {k: recall_at_k(retrieved_chunk_ids, gold_chunk_ids, k) for k in k_values}
    ndcgs = {k: ndcg_at_k(retrieved_chunk_ids, gold_chunk_ids, k) for k in k_values}
    rr = mean_reciprocal_rank(retrieved_chunk_ids, gold_chunk_ids)
    eff = token_efficiency(total_tokens, relevant_tokens)

    return RetrievalEvaluationReport(
        mrr=rr,
        precision_at_k=precisions,
        recall_at_k=recalls,
        ndcg_at_k=ndcgs,
        token_efficiency=eff,
        total_tokens=total_tokens,
    )
