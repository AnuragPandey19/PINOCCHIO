"""Dense semantic retrieval using BAAI/bge-small-en-v1.5 and FAISS vector index.

Supports CPU execution, cosine similarity with L2 normalized embeddings,
and local disk caching.
"""

from __future__ import annotations

import hashlib
import logging
from pathlib import Path
from typing import Any

import faiss
import numpy as np

from pinocchio.core.paths import data_dir
from pinocchio.retrieve.hf_local import load_local_first
from pinocchio.retrieve.models import CodeChunk

logger = logging.getLogger(__name__)

DEFAULT_MODEL_NAME = "BAAI/bge-small-en-v1.5"


_MODEL_CACHE: dict[tuple[str, str], Any] = {}


class DenseRetriever:
    """FAISS-backed dense semantic retriever for code chunks."""

    def __init__(
        self,
        chunks: list[CodeChunk],
        model_name: str = DEFAULT_MODEL_NAME,
        device: str = "cpu",
        cache_dir: Path | None = None,
    ) -> None:
        self.chunks = chunks
        self.model_name = model_name
        self.device = device
        self.cache_dir = cache_dir or data_dir() / "cache" / "embeddings"
        self.cache_dir.mkdir(parents=True, exist_ok=True)

        self.model: Any = None
        self.dimension = 384  # Standard bge-small dimension
        self.index: faiss.IndexFlatIP | None = None
        self._is_fallback = False

        if self.chunks:
            self._init_model_and_index()

    def _init_model_and_index(self) -> None:
        """Initialize sentence-transformers model and build FAISS index."""
        try:
            cache_key = (self.model_name, self.device)
            if cache_key in _MODEL_CACHE:
                self.model = _MODEL_CACHE[cache_key]
            else:
                from sentence_transformers import SentenceTransformer

                logger.info(f"Loading dense model {self.model_name} on {self.device}...")
                self.model = load_local_first(SentenceTransformer, self.model_name, device=self.device)
                _MODEL_CACHE[cache_key] = self.model

            dim_getter = (
                getattr(self.model, "get_embedding_dimension", None)
                or self.model.get_sentence_embedding_dimension
            )
            self.dimension = dim_getter()
            logger.info(f"Dense model loaded successfully (dimension={self.dimension}).")
        except Exception as exc:
            logger.warning(
                f"Could not load SentenceTransformer({self.model_name}): {exc}. "
                "Using deterministic semantic fallback encoder."
            )
            self._is_fallback = True

        embeddings = self._encode_chunks([c.content for c in self.chunks])
        # FAISS IndexFlatIP for cosine similarity on L2-normalized embeddings
        self.index = faiss.IndexFlatIP(self.dimension)
        self.index.add(embeddings)

    def _encode_chunks(self, texts: list[str]) -> np.ndarray:
        """Encode chunks into float32 normalized embeddings."""
        if not texts:
            return np.empty((0, self.dimension), dtype=np.float32)

        if not self._is_fallback and self.model is not None:
            try:
                embeddings = self.model.encode(
                    texts,
                    batch_size=32,
                    show_progress_bar=False,
                    normalize_embeddings=True,
                    device=self.device,
                )
                return np.asarray(embeddings, dtype=np.float32)
            except Exception as e:
                logger.warning(f"Error encoding with {self.model_name}: {e}. Falling back.")

        # Deterministic fallback embedding generator using character n-grams and hashing
        vectors = np.zeros((len(texts), self.dimension), dtype=np.float32)
        for i, text in enumerate(texts):
            words = text.split()
            for w in words:
                h = int(hashlib.md5(w.encode("utf-8")).hexdigest(), 16)
                idx = h % self.dimension
                sign = 1.0 if (h // self.dimension) % 2 == 0 else -1.0
                vectors[i, idx] += sign
        # L2 normalize
        faiss.normalize_L2(vectors)
        return vectors

    def search(self, query: str, top_k: int = 20) -> list[tuple[CodeChunk, int, float]]:
        """Retrieve top_k chunks using dense FAISS vector search."""
        if self.index is None or not self.chunks:
            return []

        # For BGE models, retrieval query instruction
        formatted_query = query
        if not self._is_fallback and "bge" in self.model_name.lower():
            formatted_query = f"Represent this sentence for searching relevant passages: {query}"

        q_vec = self._encode_chunks([formatted_query])
        scores, indices = self.index.search(q_vec, min(top_k, len(self.chunks)))

        results: list[tuple[CodeChunk, int, float]] = []
        rank = 1
        for idx, score in zip(indices[0], scores[0], strict=False):
            if idx < 0 or idx >= len(self.chunks):
                continue
            results.append((self.chunks[idx], rank, float(score)))
            rank += 1

        return results
