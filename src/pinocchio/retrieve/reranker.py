"""Cross-Encoder Semantic Reranker for PINOCCHIO RAG Retrieval.

Pipeline:
    BM25 (sparse) ────┐
                      ├──→ Reciprocal Rank Fusion (RRF) ──→ Candidate Chunks
    Dense FAISS ──────┘                                            ↓
                                                          Cross-Encoder Reranker
                                                                   ↓
                                                            Final Ranked Top-K
"""

from __future__ import annotations

import logging
import math
import re
from typing import Any

from pinocchio.retrieve.models import RetrievedChunk
from pinocchio.retrieve.hf_local import load_local_first

logger = logging.getLogger(__name__)

# v4: loaded models stay in memory for the life of the server (the embedding model already did);
# loading the cross-encoder from disk on every verify cost seconds each time.
_MODEL_CACHE: dict[str, Any] = {}


class CrossEncoderReranker:
    """Reranker that scores (query, chunk_content) pairs jointly.

    Supports neural Cross-Encoder models (e.g. 'cross-encoder/ms-marco-MiniLM-L-6-v2')
    with automatic fallback to a high-precision lexical-semantic cross-scorer
    combining symbol proximity, coverage, and query alignment.
    """

    def __init__(
        self,
        model_name: str = "cross-encoder/ms-marco-MiniLM-L-6-v2",
        enabled: bool = True,
    ) -> None:
        self.model_name = model_name
        self.enabled = enabled
        self._model: Any = None
        self._attempted_load: bool = False

    def _get_model(self) -> Any:
        if not self.enabled:
            return None
        if not self._attempted_load:
            self._attempted_load = True
            if self.model_name in _MODEL_CACHE:
                self._model = _MODEL_CACHE[self.model_name]
                return self._model
            try:
                from sentence_transformers import CrossEncoder

                logger.info(f"Loading neural CrossEncoder model: {self.model_name}")
                self._model = load_local_first(CrossEncoder, self.model_name)
                _MODEL_CACHE[self.model_name] = self._model
            except Exception as exc:
                logger.info(
                    f"Neural CrossEncoder not loaded ({exc}). "
                    "Using fast lexical-semantic cross scorer."
                )
                self._model = None
        return self._model

    def rerank(
        self,
        query: str,
        candidates: list[RetrievedChunk],
        top_k: int | None = None,
    ) -> list[RetrievedChunk]:
        """Rerank candidates based on joint query-document cross-encoding."""
        if not candidates:
            return []

        model = self._get_model()
        if model is not None:
            try:
                pairs = [[query, c.chunk.content[:2000]] for c in candidates]
                scores = model.predict(pairs)
                for chunk, raw_score in zip(candidates, scores, strict=False):
                    # Sigmoid normalize cross-encoder logits into [0.0, 1.0]
                    norm_score = 1.0 / (1.0 + math.exp(-max(-15.0, min(15.0, float(raw_score)))))
                    chunk.rrf_score = 0.5 * chunk.rrf_score + 0.5 * norm_score
            except Exception as exc:
                logger.warning(f"Neural reranker prediction failed: {exc}. Using fallback.")
                self._apply_fallback_reranker(query, candidates)
        else:
            self._apply_fallback_reranker(query, candidates)

        # Re-sort candidates by priority (tier) and fused score
        # Priority 1 (changed functions) and protected chunks remain preserved at the top
        candidates.sort(
            key=lambda c: (c.priority, -c.rrf_score),
        )

        if top_k is not None:
            return candidates[:top_k]
        return candidates

    def _apply_fallback_reranker(
        self,
        query: str,
        candidates: list[RetrievedChunk],
    ) -> None:
        """High-precision lexical-semantic cross-scoring fallback.

        Scores candidates based on:
        1. Exact token and symbol overlap
        2. Proximity of query terms in the snippet
        3. Match in definition headers (def/class) vs body
        4. Test relevance boost for changed symbols
        """
        query_terms = [t.lower() for t in re.findall(r"\b\w{3,}\b", query)]
        if not query_terms:
            return

        for c in candidates:
            content_lower = c.chunk.content.lower()
            symbol_lower = c.chunk.symbol.lower()

            term_hits = sum(1 for t in query_terms if t in content_lower)
            coverage = term_hits / len(query_terms)

            # Symbol match bonus
            symbol_bonus = 0.3 if any(t in symbol_lower for t in query_terms) else 0.0

            # Header match bonus (def / class)
            matches_header = any(
                f"def {t}" in content_lower or f"class {t}" in content_lower for t in query_terms
            )
            header_bonus = 0.2 if matches_header else 0.0

            # Length normalization (favor concise high-density snippets)
            len_penalty = math.log10(max(10, len(c.chunk.content))) / 4.0

            cross_score = (coverage * 0.5 + symbol_bonus + header_bonus) / max(0.5, len_penalty)

            # Fuse with existing RRF score
            c.rrf_score = 0.6 * c.rrf_score + 0.4 * cross_score
