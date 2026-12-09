"""How related each piece of unprotected evidence is to the change: a number from 0 to 1.

This is R in the budget score S = 0.40 R + 0.35 E + 0.15 D - 0.10 C. In v3 every chunk got
the same R, so R contributed nothing and the knapsack simply took the most small chunks.

How R is computed (two stages, so a big repository stays fast on a laptop CPU):

1. **Keyword search (BM25)** ranks every candidate against the query (the changed lines, the
   changed functions' names, the issue text).
2. The top ``DENSE_POOL`` go to **embedding search** (BGE-small + FAISS), and the two rankings
   are merged with **reciprocal rank fusion**.
3. The top ``RERANK_TOP`` are re-scored by a **cross-encoder** that reads query and code together.
4. Scores are divided by the best one, so the most relevant chunk gets 1.0; a chunk keyword
   search did not match at all gets 0.

``PINOCCHIO_RETRIEVAL`` chooses how much of this runs: ``bm25`` (default since 9 Dec 2026:
keyword search only, no model downloads), ``full`` (all of the above) or ``off`` (every chunk 0,
as in v3).

Why bm25 is the default (v4 check, model off, budget 1500, 4 PRs: commons-lang #1919 and #680,
click #3901, attrs #1646; raw output in _v4_baseline/v4_ranking_compare.txt): ranking took
0.08-0.24 s instead of 15.6-22.4 s, and keyword ranking picked code at least as related, often
more (the changed function's sibling overloads, the help-text code a PR touched) where full
ranking picked unrelated one-liners. Four PRs is a small sample, not a measured result. Since
the jury reads the patch alone, ranking only changes what the person is shown, not the verdict. The embedding and reranker
models are downloaded on first use; if one cannot load, the modules fall back to simpler scorers.
Which parts really ran is returned in the status and stored with the run, never assumed.
"""

from __future__ import annotations

import os
import re
import time
from typing import Any

from pinocchio.retrieve.bm25 import BM25Retriever
from pinocchio.retrieve.models import CodeChunk, RetrievedChunk
from pinocchio.retrieve.rrf import reciprocal_rank_fusion

MODE_ENV = "PINOCCHIO_RETRIEVAL"
MODES = ("full", "bm25", "off")
DEFAULT_MODE = "bm25"
"""See the module docstring for why (v4 ranking comparison, 9 Dec 2026)."""
DENSE_POOL = 300
"""How many keyword-search results go on to embedding search."""
RERANK_TOP = 50
"""How many fused results the cross-encoder re-scores (about 50 model calls on the CPU)."""
QUERY_CHARS = 4000


def retrieval_mode() -> str:
    mode = (os.environ.get(MODE_ENV, "") or DEFAULT_MODE).strip().lower()
    if mode not in MODES:
        raise ValueError(f"unknown {MODE_ENV} {mode!r}; choose one of: {', '.join(MODES)}")
    return mode


def build_query(patch_diff: str, issue_text: str = "", changed_names: set[str] | None = None) -> str:
    """What the evidence should be relevant to: changed names, issue text, the changed lines."""
    changed_lines = [
        line[1:].strip() for line in patch_diff.splitlines()
        if line[:1] in "+-" and not line.startswith(("+++", "---")) and line[1:].strip()
    ]
    parts = [" ".join(sorted(changed_names or ())), issue_text.strip(), "\n".join(changed_lines)]
    return "\n".join(p for p in parts if p)[:QUERY_CHARS]


def score_relevance(items: list[Any], query: str, mode: str | None = None) -> tuple[dict[str, float], dict[str, Any]]:
    """Relevance in [0, 1] for each unprotected evidence item (by chunk_id), and what ran.

    ``items`` are EvidenceItem objects. Protected items are skipped: they are always kept.
    """
    mode = mode or retrieval_mode()
    started = time.perf_counter()
    candidates = [i for i in items if not i.is_protected]
    status: dict[str, Any] = {"mode": mode, "candidates": len(candidates), "keyword": False, "embeddings": "not used",
                              "reranker": "not used"}
    if mode == "off" or not candidates or not query.strip():
        status["seconds"] = round(time.perf_counter() - started, 2)
        return {}, status

    chunks = [
        CodeChunk(chunk_id=i.chunk_id, file=i.file_path, symbol=i.symbol_name, start_line=i.start_line,
                  end_line=i.end_line, chunk_type="function", commit="", language=i.language,
                  content=i.content, token_count=i.tokens)
        for i in candidates
    ]
    bm25 = BM25Retriever(chunks).search(query, top_k=len(chunks))
    status["keyword"] = True

    dense: list[tuple[CodeChunk, int, float]] = []
    if mode == "full":
        pool_ids = {c.chunk_id for c, _rank, _score in bm25[:DENSE_POOL]}
        pool = [c for c in chunks if c.chunk_id in pool_ids]
        if pool:
            from pinocchio.retrieve.dense import DenseRetriever  # loads torch only when used

            dr = DenseRetriever(chunks=pool)
            dense = dr.search(query, top_k=len(pool))
            status["embeddings"] = "fallback encoder (model not loaded)" if dr._is_fallback else dr.model_name

    fused: list[RetrievedChunk] = reciprocal_rank_fusion(bm25, dense, top_k=len(chunks))

    if mode == "full" and fused:
        from pinocchio.retrieve.reranker import CrossEncoderReranker

        top = fused[:RERANK_TOP]
        reranker = CrossEncoderReranker()
        reranker.rerank(query, top)
        status["reranker"] = reranker.model_name if reranker._model is not None else "word-overlap fallback (model not loaded)"

    best = max((r.rrf_score for r in fused), default=0.0)
    scores = {r.chunk.chunk_id: (r.rrf_score / best if best > 0 else 0.0) for r in fused}
    status["scored"] = sum(1 for s in scores.values() if s > 0)
    status["seconds"] = round(time.perf_counter() - started, 2)
    return scores, status


def changed_function_names(items: list[Any]) -> set[str]:
    """Names of the protected changed functions (diff_gold), for the query."""
    return {i.symbol_name for i in items if i.category == "diff_gold" and re.match(r"^\w+$", i.symbol_name)
            and i.symbol_name not in ("changed_region", "module")}
