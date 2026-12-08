"""Step 3 — LLM-Assisted Context Pruning.

Provides an LLM-assisted relevance scoring stage behind a configurable feature flag,
along with a deterministic fallback based on RRF, locality, dependency, and test relevance.
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from typing import Any

from pinocchio.core.runtime_status import LLMRuntimeStatus
from pinocchio.retrieve.models import RetrievedChunk
from pinocchio.ingest.widen.llm_understanding import PatchUnderstanding

logger = logging.getLogger(__name__)


@dataclass
class ChunkRelevance:
    """Relevance judgment for a single candidate chunk."""

    chunk_id: str
    relevance: float  # 0.0 to 1.0
    reason: str
    critical: bool = False


def evaluate_chunk_relevance_llm(
    candidates: list[RetrievedChunk],
    understanding: PatchUnderstanding,
    llm_callable: Any | None = None,
    runtime_status: LLMRuntimeStatus | None = None,
) -> dict[str, ChunkRelevance]:
    active_callable = llm_callable
    if active_callable is not None:
        if runtime_status is not None:
            runtime_status.llm_pruning_calls += 1
        try:
            return _score_with_llm(candidates, understanding, active_callable)
        except Exception as exc:
            if runtime_status is not None:
                runtime_status.llm_pruning_fallback = True
            logger.warning(f"LLM pruning evaluation failed: {exc}. Using deterministic fallback.")

    return _score_deterministic(candidates, understanding)


def _score_with_llm(
    candidates: list[RetrievedChunk],
    understanding: PatchUnderstanding,
    llm_callable: Any,
) -> dict[str, ChunkRelevance]:
    """Call LLM to evaluate relevance of candidate chunks."""
    # Build candidate summaries
    chunk_summaries = []
    for c in candidates:
        chunk_summaries.append(
            f"Chunk ID: {c.chunk_id}\n"
            f"Type: {c.chunk.chunk_type}, Symbol: {c.chunk.symbol}, File: {c.chunk.file}\n"
            f"Retrieval Method: {c.retrieval_method}, RRF Score: {c.rrf_score:.4f}\n"
            f"Snippet:\n{c.chunk.content[:300]}\n"
        )

    prompt = f"""You are the Step 3 Context Pruning component for PINOCCHIO.
Your job is ONLY to decide the relevance of already retrieved evidence chunks.
You must NOT invent code, and you must NOT decide whether the patch is correct.

Bug Summary: {understanding.bug_summary}
Patch Summary: {understanding.patch_summary}
Changed Symbols: {", ".join(understanding.changed_symbols)}

Candidate Chunks:
{"---".join(chunk_summaries[:15])}

Return a JSON array of objects, one per chunk:
[
  {{
    "chunk_id": "...",
    "relevance": 0.91,
    "reason": "Contains the regression test directly related to the changed function",
    "critical": true
  }}
]
"""
    raw_response = llm_callable(prompt)
    results: dict[str, ChunkRelevance] = {}

    # Extract JSON array
    text = raw_response.strip()
    match = re.search(r"\[.*\]", text, re.DOTALL)
    if match:
        data = json.loads(match.group(0))
        for item in data:
            cid = item.get("chunk_id")
            if cid:
                results[cid] = ChunkRelevance(
                    chunk_id=cid,
                    relevance=float(item.get("relevance", 0.5)),
                    reason=str(item.get("reason", "")),
                    critical=bool(item.get("critical", False)),
                )

    # For any chunks missing from LLM response, fall back deterministically
    fallback = _score_deterministic(candidates, understanding)
    for cid, val in fallback.items():
        if cid not in results:
            results[cid] = val

    return results


def _score_deterministic(
    candidates: list[RetrievedChunk],
    understanding: PatchUnderstanding,
) -> dict[str, ChunkRelevance]:
    """Deterministic fallback for chunk relevance scoring.

    Formula:
        Score = RRF score + dependency relevance + test relevance + patch locality
    """
    scores: dict[str, ChunkRelevance] = {}

    for c in candidates:
        base_rrf = min(1.0, c.rrf_score * 15.0)  # scale RRF into 0-0.4 range
        rel_score = base_rrf
        reason_parts: list[str] = []
        is_critical = False

        # Patch locality bonus
        if c.retrieval_method == "patch_locality" or c.priority == 1:
            rel_score += 0.5
            is_critical = True
            reason_parts.append("Directly in changed function/class")

        # Test coverage bonus
        if c.chunk.chunk_type == "test" or c.retrieval_method == "test_coverage":
            rel_score += 0.35
            # If directly named after a changed symbol, mark critical
            for sym in understanding.changed_symbols:
                if sym.lower() in c.chunk.symbol.lower() or sym.lower() in c.chunk.content.lower():
                    is_critical = True
                    reason_parts.append(f"Regression test directly covering {sym}")
                    break
            if not reason_parts:
                reason_parts.append("Relevant test suite")

        # Dependency bonus
        if c.retrieval_method == "dependency" or c.protected:
            rel_score += 0.25
            reason_parts.append("Direct structural dependency / caller-callee")

        # Clamp to 0.0 - 1.0
        final_relevance = min(1.0, max(0.05, rel_score))
        if reason_parts:
            reason = "; ".join(reason_parts)
        else:
            reason = c.relevance_reason or "Retrieved semantic match"

        scores[c.chunk_id] = ChunkRelevance(
            chunk_id=c.chunk_id,
            relevance=round(final_relevance, 3),
            reason=reason,
            critical=is_critical or c.protected,
        )

    return scores
