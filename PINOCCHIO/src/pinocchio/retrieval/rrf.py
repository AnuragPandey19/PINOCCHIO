"""Reciprocal Rank Fusion (RRF) for combining BM25 and Dense retrieval rankings.

Formula:
    RRF(d) = Σ 1 / (k + rank_r(d))

Does not directly add raw scores from different distributions.
"""

from __future__ import annotations

from pinocchio.retrieval.models import CodeChunk, RetrievedChunk


def reciprocal_rank_fusion(
    bm25_results: list[tuple[CodeChunk, int, float]],  # (chunk, rank, score)
    dense_results: list[tuple[CodeChunk, int, float]],  # (chunk, rank, score)
    k: int = 60,
    top_k: int = 30,
) -> list[RetrievedChunk]:
    """Fuse BM25 and dense retrieval rankings using Reciprocal Rank Fusion."""
    chunk_map: dict[str, CodeChunk] = {}
    bm25_data: dict[str, tuple[int, float]] = {}  # id -> (rank, score)
    dense_data: dict[str, tuple[int, float]] = {}  # id -> (rank, score)

    for chunk, rank, score in bm25_results:
        chunk_map[chunk.chunk_id] = chunk
        bm25_data[chunk.chunk_id] = (rank, score)

    for chunk, rank, score in dense_results:
        chunk_map[chunk.chunk_id] = chunk
        dense_data[chunk.chunk_id] = (rank, score)

    fused_chunks: list[RetrievedChunk] = []

    for chunk_id, chunk in chunk_map.items():
        b_info = bm25_data.get(chunk_id)
        d_info = dense_data.get(chunk_id)

        rrf_score = 0.0
        method = "none"

        b_rank: int | None = None
        b_score = 0.0
        if b_info is not None:
            b_rank, b_score = b_info
            rrf_score += 1.0 / (k + b_rank)
            method = "bm25"

        d_rank: int | None = None
        d_score = 0.0
        if d_info is not None:
            d_rank, d_score = d_info
            rrf_score += 1.0 / (k + d_rank)
            method = "hybrid" if method == "bm25" else "dense"

        fused_chunks.append(
            RetrievedChunk(
                chunk=chunk,
                bm25_rank=b_rank,
                bm25_score=b_score,
                dense_rank=d_rank,
                dense_score=d_score,
                rrf_score=rrf_score,
                retrieval_method=method,
            )
        )

    # Sort descending by RRF score
    fused_chunks.sort(key=lambda x: x.rrf_score, reverse=True)
    return fused_chunks[:top_k]
