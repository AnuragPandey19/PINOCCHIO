"""Data models for Step 2 Selective Retrieval and RRF ranking."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Literal

ChunkType = Literal["function", "class", "test", "config", "history", "module"]


@dataclass(frozen=True)
class CodeChunk:
    """Code-aware intelligent chunk with full metadata according to specification."""

    chunk_id: str
    file: str
    symbol: str
    start_line: int
    end_line: int
    chunk_type: ChunkType
    commit: str
    language: str
    content: str
    token_count: int
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_metadata_dict(self) -> dict[str, Any]:
        return {
            "file": self.file,
            "symbol": self.symbol,
            "start_line": self.start_line,
            "end_line": self.end_line,
            "chunk_type": self.chunk_type,
            "commit": self.commit,
            "language": self.language,
        }


@dataclass
class RetrievedChunk:
    """A retrieved chunk enriched with hybrid retrieval ranks, RRF score, and reasons."""

    chunk: CodeChunk
    bm25_rank: int | None = None
    bm25_score: float = 0.0
    dense_rank: int | None = None
    dense_score: float = 0.0
    rrf_score: float = 0.0
    retrieval_method: str = "none"  # "bm25", "dense", "hybrid", "locality", etc.
    relevance_reason: str = ""
    is_critical: bool = False
    protected: bool = False
    priority: int = 10  # 1=changed function, 2=tests, 3=dependencies, 4=callers, etc.

    @property
    def chunk_id(self) -> str:
        return self.chunk.chunk_id

    @property
    def token_count(self) -> int:
        return self.chunk.token_count

    def to_dict(self) -> dict[str, Any]:
        return {
            "chunk_id": self.chunk.chunk_id,
            "metadata": self.chunk.to_metadata_dict(),
            "bm25_rank": self.bm25_rank,
            "dense_rank": self.dense_rank,
            "rrf_score": round(self.rrf_score, 6),
            "retrieval_method": self.retrieval_method,
            "relevance_reason": self.relevance_reason,
            "is_critical": self.is_critical,
            "protected": self.protected,
            "token_count": self.token_count,
        }
