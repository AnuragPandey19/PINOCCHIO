"""BM25 keyword retrieval over repository code chunks."""

from __future__ import annotations

import re

from rank_bm25 import BM25Okapi  # type: ignore[import-untyped]

from pinocchio.retrieval.models import CodeChunk


def tokenize_code(text: str) -> list[str]:
    """Tokenize code text into tokens splitting on snake_case, camelCase, and punctuation."""
    # Split on non-alphanumeric
    raw_tokens = re.findall(r"[a-zA-Z0-9]+", text)
    tokens: list[str] = []
    for token in raw_tokens:
        tokens.append(token.lower())
        # Also split camelCase:
        camel_parts = re.findall(r"[A-Z]?[a-z]+|[A-Z]+(?=[A-Z][a-z]|\d|\W|$)|\d+", token)
        if len(camel_parts) > 1:
            for part in camel_parts:
                tokens.append(part.lower())
    return tokens


class BM25Retriever:
    """Exact/keyword BM25 retrieval index over code chunks."""

    def __init__(self, chunks: list[CodeChunk]) -> None:
        self.chunks = chunks
        self.corpus: list[list[str]] = []
        for c in chunks:
            # Emphasize symbol name and file path by repeating them
            symbol_tokens = tokenize_code(c.symbol) * 3
            file_tokens = tokenize_code(c.file) * 2
            content_tokens = tokenize_code(c.content)
            self.corpus.append(symbol_tokens + file_tokens + content_tokens)

        self.index = BM25Okapi(self.corpus) if self.corpus else None

    def search(self, query: str, top_k: int = 20) -> list[tuple[CodeChunk, int, float]]:
        """Retrieve top_k chunks for query. Returns list of (chunk, rank_1_indexed, score)."""
        if not self.index or not self.chunks:
            return []

        tokenized_query = tokenize_code(query)
        if not tokenized_query:
            return []

        scores = self.index.get_scores(tokenized_query)
        # Rank descending
        ranked_indices = sorted(range(len(scores)), key=lambda i: scores[i], reverse=True)

        results: list[tuple[CodeChunk, int, float]] = []
        rank = 1
        for idx in ranked_indices:
            score = float(scores[idx])
            if score <= 0.0 and rank > 5:
                # Discard non-matching chunks after top 5
                break
            results.append((self.chunks[idx], rank, score))
            rank += 1
            if rank > top_k:
                break

        return results
