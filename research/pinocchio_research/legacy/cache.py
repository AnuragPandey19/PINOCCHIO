"""Content-addressed caching.

Owner: Anurag (`common/`).

Why this module exists: `Rules.md` R7.1 gives the project a hard 30-minute limit
on regenerating a full results table, and R7.2 says everything expensive is cached
and keyed by content. A cache keyed by anything other than the content it derives
from can return a stale value for changed input, which R7.2 correctly calls worse
than no cache at all — so keys here are hashes of the inputs, never names or
timestamps.

Phase 0 provides the mechanism only. Its two users arrive later: the repository
index (Phase 2, keyed by `repo@commit`) and model responses (Phase 4, keyed by a
hash of prompt, model and temperature).
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from types import TracebackType
from typing import Any

import diskcache  # type: ignore[import-untyped]


def content_key(*parts: object) -> str:
    """Build a stable cache key from the values a result actually depends on.

    Uses SHA-256 over a canonical JSON encoding so that key ordering and float
    formatting cannot make two identical inputs produce different keys. Anything
    not JSON-encodable is rejected rather than coerced with `str()`, because
    `str()` on an object includes its memory address and would silently produce a
    key that never hits.
    """
    try:
        canonical = json.dumps(parts, sort_keys=True, separators=(",", ":"), default=None)
    except TypeError as exc:
        raise ValueError(
            f"cache key parts must be JSON-encodable; got {[type(p).__name__ for p in parts]}"
        ) from exc
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class ContentCache:
    """A disk-backed cache addressed by the content of its inputs.

    Thin by intent: it wraps `diskcache` rather than reimplementing it, and adds
    only the key discipline above plus a `hits`/`misses` count. The counts exist
    because R7.2's promise — that re-runs are near-free — is a claim that should be
    checkable from a run record rather than believed.
    """

    def __init__(self, directory: Path, namespace: str) -> None:
        """Open (or create) a cache under `directory/namespace`.

        `namespace` separates unrelated caches — index data from model responses —
        so that clearing one cannot discard the other.
        """
        if not namespace.strip():
            raise ValueError("namespace must be a non-empty string")
        self._directory = directory / namespace
        self._directory.mkdir(parents=True, exist_ok=True)
        self._cache = diskcache.Cache(str(self._directory))
        self._hits = 0
        self._misses = 0

    @property
    def hits(self) -> int:
        """Lookups served from disk since this object was created."""
        return self._hits

    @property
    def misses(self) -> int:
        """Lookups that had to be computed since this object was created."""
        return self._misses

    def get(self, key: str, default: Any = None) -> Any:
        """Return the cached value for `key`, or `default`."""
        sentinel = object()
        value = self._cache.get(key, default=sentinel)
        if value is sentinel:
            self._misses += 1
            return default
        self._hits += 1
        return value

    def set(self, key: str, value: Any) -> None:
        """Store `value` under `key`."""
        self._cache.set(key, value)

    def __contains__(self, key: str) -> bool:
        return key in self._cache

    def __len__(self) -> int:
        return len(self._cache)

    def clear(self) -> None:
        """Discard everything in this namespace."""
        self._cache.clear()

    def close(self) -> None:
        """Release the underlying database handle."""
        self._cache.close()

    def __enter__(self) -> ContentCache:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.close()
