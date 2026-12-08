"""Step 3 — Context / Pruning Layer.

Executes:
1. Duplicate removal
2. Low-relevance filtering
3. RRF / Relevance ranking
4. Dependency protection
5. Test coverage protection
6. Top-K selection
7. Token-budget enforcement
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any

from pinocchio.core.runtime_status import LLMRuntimeStatus
from pinocchio.budget.tokens import TokenCounter
from pinocchio_research.pruning.llm_pruner import evaluate_chunk_relevance_llm
from pinocchio.retrieve.chunker import get_default_token_counter
from pinocchio.retrieve.models import RetrievedChunk
from pinocchio.ingest.widen.llm_understanding import PatchUnderstanding

logger = logging.getLogger(__name__)


@dataclass
class PruningReport:
    """Detailed accounting of pruning metrics and token budgets."""

    tokens_before: int
    tokens_after: int
    chunks_before: int
    chunks_after: int
    protected_chunks_kept: int
    pruned_chunks_count: int
    max_budget: int
    selected_chunks: list[RetrievedChunk] = field(default_factory=list)
    protected_tests_kept: int = 0
    protected_functions_kept: int = 0
    protected_dependencies_kept: int = 0
    duplicates_removed: int = 0
    low_relevance_removed: int = 0
    budget_exceeded_removed: int = 0
    important_evidence_retained: bool = True
    relevant_test_retained: bool = True
    changed_function_retained: bool = True
    dependency_retained: bool = True

    def summary_dict(self) -> dict[str, Any]:
        return {
            "tokens_before_pruning": self.tokens_before,
            "tokens_after_pruning": self.tokens_after,
            "chunks_before_pruning": self.chunks_before,
            "chunks_after_pruning": self.chunks_after,
            "protected_chunks_kept": self.protected_chunks_kept,
            "protected_tests_kept": self.protected_tests_kept,
            "protected_functions_kept": self.protected_functions_kept,
            "protected_dependencies_kept": self.protected_dependencies_kept,
            "pruned_chunks_count": self.pruned_chunks_count,
            "duplicates_removed": self.duplicates_removed,
            "low_relevance_removed": self.low_relevance_removed,
            "budget_exceeded_removed": self.budget_exceeded_removed,
            "important_evidence_retained": self.important_evidence_retained,
            "relevant_test_retained": self.relevant_test_retained,
            "changed_function_retained": self.changed_function_retained,
            "dependency_retained": self.dependency_retained,
            "token_budget": self.max_budget,
            "budget_utilized_percent": round((self.tokens_after / self.max_budget) * 100, 1)
            if self.max_budget > 0
            else 0,
        }


class ContextPruner:
    """Enforces dependency protection, relevance filtering, and token budget limits."""

    def __init__(
        self,
        max_context_tokens: int = 8000,
        enable_llm_pruning: bool = False,
        min_relevance_threshold: float = 0.15,
        token_counter: TokenCounter | None = None,
    ) -> None:
        self.max_context_tokens = max_context_tokens
        self.enable_llm_pruning = enable_llm_pruning
        self.min_relevance_threshold = min_relevance_threshold
        self.token_counter = token_counter or get_default_token_counter()

    def prune(
        self,
        candidate_chunks: list[RetrievedChunk],
        understanding: PatchUnderstanding,
        llm_callable: Any | None = None,
        budget_override: int | None = None,
        runtime_status: LLMRuntimeStatus | None = None,
    ) -> tuple[list[RetrievedChunk], PruningReport]:
        """Prune candidate chunks into an optimized context bundle under budget."""
        budget = budget_override if budget_override is not None else self.max_context_tokens

        # Initial metrics
        chunks_before = len(candidate_chunks)
        tokens_before = sum(c.token_count for c in candidate_chunks)

        # 1. Duplicate Removal (by chunk_id and overlapping line ranges)
        unique_candidates: list[RetrievedChunk] = []
        seen_keys: set[str] = set()

        for c in candidate_chunks:
            norm_key = f"{c.chunk.file}::{c.chunk.symbol}::{c.chunk.start_line}-{c.chunk.end_line}"
            if norm_key not in seen_keys and c.chunk_id not in seen_keys:
                seen_keys.add(norm_key)
                seen_keys.add(c.chunk_id)
                unique_candidates.append(c)

        duplicates_removed = chunks_before - len(unique_candidates)

        # 2 & 3. LLM / Deterministic Relevance Scoring
        if runtime_status is not None:
            runtime_status.llm_pruning_enabled = self.enable_llm_pruning

        use_llm = self.enable_llm_pruning and (llm_callable is not None)
        relevance_map = evaluate_chunk_relevance_llm(
            candidates=unique_candidates,
            understanding=understanding,
            llm_callable=llm_callable if use_llm else None,
            runtime_status=runtime_status if use_llm else None,
        )

        for c in unique_candidates:
            rel_info = relevance_map.get(c.chunk_id)
            if rel_info:
                if rel_info.critical:
                    c.protected = True
                    c.is_critical = True
                if rel_info.reason:
                    c.relevance_reason = rel_info.reason
                # Adjust RRF / relevance score
                c.rrf_score = max(c.rrf_score, rel_info.relevance)

        # 4 & 5. Dependency & Test Coverage Protection
        # Chunks marked as protected (changed functions, direct callees, regression tests)
        # MUST NOT be removed for low retrieval score.
        filtered_candidates: list[RetrievedChunk] = []
        for c in unique_candidates:
            if c.protected or c.is_critical or c.rrf_score >= self.min_relevance_threshold:
                filtered_candidates.append(c)
            else:
                logger.debug(f"Pruned low-relevance chunk: {c.chunk_id} (score {c.rrf_score})")

        low_relevance_removed = len(unique_candidates) - len(filtered_candidates)

        # 6. Top-K Sorting (Protected items first, then priority, then score)
        filtered_candidates.sort(
            key=lambda x: (
                0 if x.protected else 1,
                0 if x.is_critical else 1,
                x.priority,
                -x.rrf_score,
            )
        )

        # 7. Token-Budget Enforcement (Greedy Knapsack Packing)
        selected_chunks: list[RetrievedChunk] = []
        current_tokens = 0
        protected_kept = 0

        # Pass 1: Pack all protected chunks first (Dependency & Test protection)
        for c in filtered_candidates:
            if c.protected:
                if current_tokens + c.token_count <= budget:
                    selected_chunks.append(c)
                    current_tokens += c.token_count
                    protected_kept += 1
                else:
                    # Protected chunk exceeds remaining budget
                    logger.warning(
                        f"Budget nearly full ({current_tokens}/{budget}). "
                        f"Protected chunk {c.chunk_id} exceeds remaining budget."
                    )
                    # If nothing added yet, keep at least one critical chunk
                    if not selected_chunks:
                        selected_chunks.append(c)
                        current_tokens += c.token_count
                        protected_kept += 1
                        break

        # Pass 2: Fill remaining budget with highest relevance non-protected chunks
        for c in filtered_candidates:
            if not c.protected and c not in selected_chunks:
                if current_tokens + c.token_count <= budget:
                    selected_chunks.append(c)
                    current_tokens += c.token_count
                else:
                    logger.debug(f"Chunk {c.chunk_id} skipped due to token budget constraint.")

        tokens_after = sum(c.token_count for c in selected_chunks)
        chunks_after = len(selected_chunks)
        budget_exceeded_removed = len(filtered_candidates) - chunks_after

        # Accounting of protected subcategories
        tests_kept = sum(
            1
            for c in selected_chunks
            if "test" in c.chunk_id.lower() or c.chunk.chunk_type == "test"
        )
        functions_kept = sum(
            1 for c in selected_chunks if c.priority <= 2 and "test" not in c.chunk_id.lower()
        )
        dependencies_kept = sum(1 for c in selected_chunks if c.priority in (3, 4, 5))

        # Evidence retention verification
        had_tests = any(
            "test" in c.chunk_id.lower() or c.chunk.chunk_type == "test" for c in candidate_chunks
        )
        had_functions = any(c.priority <= 2 for c in candidate_chunks)
        had_dependencies = any(c.priority in (3, 4, 5) for c in candidate_chunks)

        if chunks_before == 0:
            rel_test_retained = False
            chg_func_retained = False
            dep_retained = False
            all_important_retained = False
        else:
            rel_test_retained = tests_kept > 0 if had_tests else True
            chg_func_retained = functions_kept > 0 if had_functions else True
            dep_retained = dependencies_kept > 0 if had_dependencies else True
            all_important_retained = rel_test_retained and chg_func_retained and dep_retained

        report = PruningReport(
            tokens_before=tokens_before,
            tokens_after=tokens_after,
            chunks_before=chunks_before,
            chunks_after=chunks_after,
            protected_chunks_kept=protected_kept,
            pruned_chunks_count=chunks_before - chunks_after,
            max_budget=budget,
            selected_chunks=selected_chunks,
            protected_tests_kept=tests_kept,
            protected_functions_kept=functions_kept,
            protected_dependencies_kept=dependencies_kept,
            duplicates_removed=duplicates_removed,
            low_relevance_removed=low_relevance_removed,
            budget_exceeded_removed=max(0, budget_exceeded_removed),
            important_evidence_retained=all_important_retained,
            relevant_test_retained=rel_test_retained,
            changed_function_retained=chg_func_retained,
            dependency_retained=dep_retained,
        )

        return selected_chunks, report
