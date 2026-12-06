"""Runtime status and observability models for PINOCCHIO execution."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass
class LLMRuntimeStatus:
    """Runtime observability record tracking LLM provider, models, and fallback state.

    Never stores secrets, API keys, or raw authorization headers.
    """

    enabled: bool = False
    provider: str = "None"
    requested_model: str = "None"
    actual_model: str = "unknown"
    calls_made: int = 0
    successful_calls: int = 0
    failed_calls: int = 0
    fallback_used: bool = False
    last_error: str | None = None
    latency_ms: float = 0.0
    llm_pruning_enabled: bool = False
    llm_pruning_calls: int = 0
    llm_pruning_fallback: bool = False
    embedding_model: str = "BAAI/bge-small-en-v1.5"
    reranker_model: str = "cross-encoder/ms-marco-MiniLM-L-6-v2"
    patch_hash: str = ""
    prompt_version: str = "v1.3"

    def record_call_success(self, actual_model: str, latency_ms: float) -> None:
        """Record successful completion call with actual model slug and response latency."""
        self.calls_made += 1
        self.successful_calls += 1
        self.actual_model = actual_model or "unknown"
        self.latency_ms = latency_ms

    def record_call_failure(self, error: str) -> None:
        """Record failed completion call with sanitized error string."""
        self.calls_made += 1
        self.failed_calls += 1
        self.fallback_used = True
        self.last_error = error

    def to_dict(self) -> dict[str, Any]:
        """Convert runtime status to dictionary for JSON/YAML serialization without secrets."""
        return {
            "enabled": self.enabled,
            "provider": self.provider,
            "requested_model": self.requested_model,
            "actual_model": self.actual_model,
            "calls_made": self.calls_made,
            "successful_calls": self.successful_calls,
            "failed_calls": self.failed_calls,
            "fallback_used": self.fallback_used,
            "last_error": self.last_error,
            "latency_ms": round(self.latency_ms, 2),
            "llm_pruning_enabled": self.llm_pruning_enabled,
            "llm_pruning_calls": self.llm_pruning_calls,
            "llm_pruning_fallback": self.llm_pruning_fallback,
            "embedding_model": self.embedding_model,
            "reranker_model": self.reranker_model,
            "patch_hash": self.patch_hash,
            "prompt_version": self.prompt_version,
        }
