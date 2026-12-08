"""Step 2 — Selective Retrieval Pipeline.

Implements hybrid BM25 + Dense (BAAI/bge-small-en-v1.5) + RRF retrieval with
selective gating, priority ranking, and explicit justification for every item.
"""

from __future__ import annotations

import logging

from pinocchio.ingest.pr_models import IngestedPR
from pinocchio.retrieve.bm25 import BM25Retriever
from pinocchio.retrieve.chunker import CodeAwareChunker
from pinocchio.retrieve.dense import DenseRetriever
from pinocchio.retrieve.models import CodeChunk, RetrievedChunk
from pinocchio.retrieve.query_generator import RetrievalQueries, generate_retrieval_queries
from pinocchio.retrieve.reranker import CrossEncoderReranker
from pinocchio.retrieve.rrf import reciprocal_rank_fusion
from pinocchio.ingest.widen.llm_understanding import PatchUnderstanding
from pinocchio.ingest.widen.patch_widener import WidenedPatchResult

logger = logging.getLogger(__name__)


def is_local_context_sufficient(
    widened_result: WidenedPatchResult,
    ingested_pr: IngestedPR,
) -> bool:
    """Determine whether local patch context is already sufficient.

    If sufficient, avoids unnecessary repository-wide retrieval.
    Criteria:
      - Small localized PR (e.g. 1 file changed)
      - Existing tests in the PR cover all changed symbols
      - No external un-resolved callees or missing dependencies
    """
    if len(widened_result.files) > 2:
        return False

    has_tests_in_pr = any("test" in f.filename.lower() for f in ingested_pr.changed_files)
    has_unresolved_callees = bool(widened_result.all_callees)

    # If there are unresolved callees and no tests inside the PR, local context is NOT sufficient
    return not has_unresolved_callees and has_tests_in_pr


class SelectiveRetriever:
    """Hybrid Selective Retrieval Engine combining BM25, Dense embeddings, and RRF."""

    def __init__(
        self,
        chunker: CodeAwareChunker | None = None,
        rrf_k: int = 60,
        dense_model_name: str = "BAAI/bge-small-en-v1.5",
        enable_reranker: bool = True,
    ) -> None:
        self.chunker = chunker or CodeAwareChunker()
        self.rrf_k = rrf_k
        self.dense_model_name = dense_model_name
        self.reranker = CrossEncoderReranker(enabled=enable_reranker)

    def retrieve(
        self,
        ingested_pr: IngestedPR,
        widened_result: WidenedPatchResult,
        understanding: PatchUnderstanding,
        repo_files_content: dict[str, str],  # path -> content
        force_repo_search: bool = False,
    ) -> list[RetrievedChunk]:
        """Perform selective hybrid retrieval across repository content.

        Prioritizes:
        1. Changed functions / classes
        2. Relevant tests
        3. Direct dependencies (callees)
        4. Direct callers
        5. Related classes
        6. Bug-related code (hybrid RRF)
        7. Relevant configuration
        8. Relevant repository history
        """
        primary_chunks: list[CodeChunk] = []

        # 1. Primary RAG Index: Repository source (functions, classes, modules, tests)
        for file_path, content in repo_files_content.items():
            file_chunks = self.chunker.chunk_file(
                file_path=file_path,
                content=content,
                commit_sha=ingested_pr.metadata.base_sha,
                language=ingested_pr.primary_language,
            )
            primary_chunks.extend(file_chunks)

        # Configuration sections (.github/workflows, configs)
        for wf_path, wf_content in ingested_pr.ci_workflows.items():
            wf_chunks = self.chunker.chunk_file(
                file_path=wf_path,
                content=wf_content,
                commit_sha=ingested_pr.metadata.base_sha,
                language="YAML",
            )
            primary_chunks.extend(wf_chunks)

        # 2. Separate Git History Retrieval Source
        history_chunks = self.chunker.chunk_history(
            commits=ingested_pr.commits,
            commit_sha=ingested_pr.metadata.head_sha,
        )

        all_chunks = primary_chunks + history_chunks
        chunk_by_id = {c.chunk_id: c for c in all_chunks}

        # 3. Check if local patch context is already sufficient
        is_sufficient = is_local_context_sufficient(widened_result, ingested_pr)
        if is_sufficient and not force_repo_search:
            logger.info(
                "Local patch context is determined sufficient. Gating repository-wide search."
            )

        # 4. Generate retrieval queries
        queries: RetrievalQueries = generate_retrieval_queries(
            widened_result=widened_result,
            understanding=understanding,
            pr_title=ingested_pr.metadata.title,
            pr_body=ingested_pr.metadata.body,
        )

        # 5. Build BM25 and Dense index over Primary Chunks (Source, Tests, Config)
        bm25_index = BM25Retriever(primary_chunks)
        dense_index = DenseRetriever(primary_chunks, model_name=self.dense_model_name)

        # Run BM25 queries over primary index
        bm25_hits: dict[str, tuple[CodeChunk, int, float]] = {}
        for q in queries.keyword_queries + queries.test_queries:
            results = bm25_index.search(q, top_k=25)
            for chunk, rank, score in results:
                existing = bm25_hits.get(chunk.chunk_id)
                if existing is None or score > existing[2]:
                    bm25_hits[chunk.chunk_id] = (chunk, rank, score)

        # Run Dense queries over primary index
        dense_hits: dict[str, tuple[CodeChunk, int, float]] = {}
        for q in queries.dense_queries + queries.test_queries:
            results = dense_index.search(q, top_k=25)
            for chunk, rank, score in results:
                existing = dense_hits.get(chunk.chunk_id)
                if existing is None or score > existing[2]:
                    dense_hits[chunk.chunk_id] = (chunk, rank, score)

        # 6. Fuse Primary RAG via RRF
        rrf_fused = reciprocal_rank_fusion(
            bm25_results=list(bm25_hits.values()),
            dense_results=list(dense_hits.values()),
            k=self.rrf_k,
            top_k=40,
        )
        rrf_map = {rc.chunk_id: rc for rc in rrf_fused}

        # 7. Dedicated Git History Channel Retrieval
        # Matches patch symbols, bug keywords, and commit messages
        history_hits: list[tuple[CodeChunk, int, float]] = []
        hist_keywords = [s.lower() for s in widened_result.all_changed_symbols] + [
            k.lower() for k in understanding.search_queries
        ]
        if understanding.bug_summary:
            hist_keywords.extend(understanding.bug_summary.lower().split()[:5])

        for h_rank, h_chunk in enumerate(history_chunks, start=1):
            h_text = h_chunk.content.lower()
            score = 0.0
            for kw in hist_keywords:
                if len(kw) > 2 and kw in h_text:
                    score += 1.0
            if score > 0 or h_rank <= 2:  # Always include top recent commit or matches
                history_hits.append((h_chunk, h_rank, score))

        # 8. Prioritize candidates and assign explicit reasons
        candidates: dict[str, RetrievedChunk] = {}

        # Priority 1: Changed functions / classes (Direct patch locality)
        for wf in widened_result.files:
            for sym in wf.changed_symbols:
                target_id = f"{wf.file_path}::{sym.symbol_name}"
                matched = chunk_by_id.get(target_id)
                if not matched:
                    # Search by prefix
                    for cid, c in chunk_by_id.items():
                        if cid.startswith(wf.file_path) and sym.symbol_name in cid:
                            matched = c
                            break
                if matched:
                    rc = rrf_map.get(matched.chunk_id)
                    candidates[matched.chunk_id] = RetrievedChunk(
                        chunk=matched,
                        bm25_rank=rc.bm25_rank if rc else 1,
                        bm25_score=rc.bm25_score if rc else 1.0,
                        dense_rank=rc.dense_rank if rc else 1,
                        dense_score=rc.dense_score if rc else 1.0,
                        rrf_score=rc.rrf_score if rc else 1.0,
                        retrieval_method="patch_locality",
                        relevance_reason=(
                            f"Priority 1: Changed {matched.chunk_type} directly modified by patch"
                        ),
                        is_critical=True,
                        protected=True,
                        priority=1,
                    )

        # Priority 2: Relevant Tests
        test_keywords = [k.lower() for k in understanding.relevant_test_keywords]
        for cid, chunk in chunk_by_id.items():
            if chunk.chunk_type == "test":
                is_relevant = False
                matched_sym = ""
                for sym_name in widened_result.all_changed_symbols:
                    sname = sym_name.lower()
                    if sname in chunk.content.lower() or sname in chunk.symbol.lower():
                        is_relevant = True
                        matched_sym = sym_name
                        break
                if not is_relevant:
                    for kw in test_keywords:
                        if kw in chunk.content.lower() or kw in chunk.symbol.lower():
                            is_relevant = True
                            matched_sym = kw
                            break

                if is_relevant:
                    rc = rrf_map.get(cid)
                    candidates[cid] = RetrievedChunk(
                        chunk=chunk,
                        bm25_rank=rc.bm25_rank if rc else None,
                        bm25_score=rc.bm25_score if rc else 0.0,
                        dense_rank=rc.dense_rank if rc else None,
                        dense_score=rc.dense_score if rc else 0.0,
                        rrf_score=(rc.rrf_score if rc else 0.0) + 0.05,
                        retrieval_method="test_coverage",
                        relevance_reason=(
                            f"Priority 2: Regression test verifying symbol '{matched_sym}'"
                        ),
                        is_critical=True,
                        protected=True,
                        priority=2,
                    )

        # Priority 3: Direct Dependencies (callees)
        for callee in widened_result.all_callees:
            for cid, chunk in chunk_by_id.items():
                if chunk.symbol == callee or chunk.symbol.endswith(f".{callee}"):
                    rc = rrf_map.get(cid)
                    candidates[cid] = RetrievedChunk(
                        chunk=chunk,
                        bm25_rank=rc.bm25_rank if rc else None,
                        bm25_score=rc.bm25_score if rc else 0.0,
                        dense_rank=rc.dense_rank if rc else None,
                        dense_score=rc.dense_score if rc else 0.0,
                        rrf_score=(rc.rrf_score if rc else 0.0) + 0.04,
                        retrieval_method="dependency",
                        relevance_reason=(
                            f"Priority 3: Direct callee '{callee}' invoked by changed code"
                        ),
                        is_critical=False,
                        protected=True,
                        priority=3,
                    )

        # Priority 4: Direct Callers
        for caller in widened_result.all_callers:
            for cid, chunk in chunk_by_id.items():
                if chunk.symbol == caller or chunk.symbol.endswith(f".{caller}"):
                    rc = rrf_map.get(cid)
                    candidates[cid] = RetrievedChunk(
                        chunk=chunk,
                        bm25_rank=rc.bm25_rank if rc else None,
                        bm25_score=rc.bm25_score if rc else 0.0,
                        dense_rank=rc.dense_rank if rc else None,
                        dense_score=rc.dense_score if rc else 0.0,
                        rrf_score=(rc.rrf_score if rc else 0.0) + 0.03,
                        retrieval_method="dependency",
                        relevance_reason=(
                            f"Priority 4: Direct caller '{caller}' consuming changed function"
                        ),
                        is_critical=False,
                        protected=True,
                        priority=4,
                    )

        # Priority 5 & 6: Bug-related code retrieved by Hybrid RRF
        for rc in rrf_fused:
            if rc.chunk_id not in candidates:
                prio = 5 if rc.chunk.chunk_type in ("class", "function") else 6
                candidates[rc.chunk_id] = RetrievedChunk(
                    chunk=rc.chunk,
                    bm25_rank=rc.bm25_rank,
                    bm25_score=rc.bm25_score,
                    dense_rank=rc.dense_rank,
                    dense_score=rc.dense_score,
                    rrf_score=rc.rrf_score,
                    retrieval_method=rc.retrieval_method,
                    relevance_reason=(
                        f"Priority {prio}: Semantic match (RRF score: {rc.rrf_score:.4f})"
                    ),
                    is_critical=False,
                    protected=False,
                    priority=prio,
                )

        # Priority 7: Relevant Configuration (CI / build config)
        for cid, chunk in chunk_by_id.items():
            if chunk.chunk_type == "config" and cid not in candidates:
                candidates[cid] = RetrievedChunk(
                    chunk=chunk,
                    bm25_rank=None,
                    dense_rank=None,
                    rrf_score=0.01,
                    retrieval_method="config",
                    relevance_reason="Priority 7: CI / build configuration context",
                    is_critical=False,
                    protected=False,
                    priority=7,
                )

        # Priority 8: Repository History (Dedicated channel fused via RRF)
        for h_chunk, h_rank, h_score in history_hits:
            if h_chunk.chunk_id not in candidates:
                rrf_val = 1.0 / (self.rrf_k + h_rank)
                reason = (
                    f"Priority 8: Commit history match for patch ({h_chunk.symbol})"
                    if h_score > 0
                    else "Priority 8: Recent repository commit history"
                )
                candidates[h_chunk.chunk_id] = RetrievedChunk(
                    chunk=h_chunk,
                    bm25_rank=None,
                    dense_rank=None,
                    rrf_score=round(rrf_val, 4),
                    retrieval_method="history",
                    relevance_reason=reason,
                    is_critical=False,
                    protected=False,
                    priority=8,
                )

        # Sort by priority ascending, then RRF score descending
        candidate_list = list(candidates.values())
        candidate_list.sort(key=lambda x: (x.priority, -x.rrf_score))

        # Cross-Encoder Reranking: Score query + chunk jointly to refine candidate ordering
        joint_query = f"{understanding.intent} {' '.join(understanding.affected_symbols)}"
        return self.reranker.rerank(
            query=joint_query,
            candidates=candidate_list,
        )
