"""Tests for content-addressed caching.

`Rules.md` R7.2 — a cache that can return a stale result for changed input is worse
than no cache. These tests pin that property: the key changes when the content
changes, and only then.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from pinocchio_research.legacy.cache import ContentCache, content_key


class TestContentKey:
    def test_same_inputs_give_the_same_key(self) -> None:
        assert content_key("repo", "abc123") == content_key("repo", "abc123")

    def test_different_inputs_give_different_keys(self) -> None:
        assert content_key("repo", "abc123") != content_key("repo", "abc124")

    def test_argument_order_matters(self) -> None:
        assert content_key("a", "b") != content_key("b", "a")

    def test_types_are_not_conflated(self) -> None:
        """A cache that treats 1 and "1" as the same key returns the wrong object."""
        assert content_key(1) != content_key("1")

    def test_dict_key_order_does_not_change_the_key(self) -> None:
        """Otherwise two identical configurations would miss each other's cache."""
        assert content_key({"a": 1, "b": 2}) == content_key({"b": 2, "a": 1})

    def test_nested_structures_are_supported(self) -> None:
        key = content_key({"model": "x", "budgets": [0, 2000, 4000]}, 0.0)
        assert len(key) == 64

    def test_unencodable_input_is_rejected_rather_than_coerced(self) -> None:
        """`str()` on an object embeds its address; the key would never hit twice."""

        class Opaque:
            pass

        with pytest.raises(ValueError, match="JSON-encodable"):
            content_key(Opaque())


class TestContentCache:
    def test_set_then_get_round_trips(self, tmp_path: Path) -> None:
        with ContentCache(tmp_path, "index") as cache:
            cache.set("k", {"chunks": 12})
            assert cache.get("k") == {"chunks": 12}

    def test_missing_key_returns_the_default(self, tmp_path: Path) -> None:
        with ContentCache(tmp_path, "index") as cache:
            assert cache.get("absent") is None
            assert cache.get("absent", "fallback") == "fallback"

    def test_hits_and_misses_are_counted(self, tmp_path: Path) -> None:
        """R7.2's promise that re-runs are near-free should be checkable, not believed."""
        with ContentCache(tmp_path, "index") as cache:
            cache.get("absent")
            cache.set("present", 1)
            cache.get("present")
            cache.get("present")
            assert cache.misses == 1
            assert cache.hits == 2

    def test_a_stored_none_is_a_hit_not_a_miss(self, tmp_path: Path) -> None:
        """Distinguishing "cached None" from "absent" prevents recomputing forever."""
        with ContentCache(tmp_path, "index") as cache:
            cache.set("k", None)
            assert cache.get("k", "fallback") is None
            assert cache.hits == 1
            assert cache.misses == 0

    def test_namespaces_are_isolated(self, tmp_path: Path) -> None:
        """Clearing the model-response cache must not discard the index."""
        with ContentCache(tmp_path, "index") as index, ContentCache(tmp_path, "llm") as llm:
            index.set("shared-key", "index-value")
            llm.set("shared-key", "llm-value")
            assert index.get("shared-key") == "index-value"
            assert llm.get("shared-key") == "llm-value"
            llm.clear()
            assert index.get("shared-key") == "index-value"

    def test_persists_across_reopening(self, tmp_path: Path) -> None:
        with ContentCache(tmp_path, "index") as cache:
            cache.set("k", "v")
        with ContentCache(tmp_path, "index") as reopened:
            assert reopened.get("k") == "v"

    def test_contains_and_len(self, tmp_path: Path) -> None:
        with ContentCache(tmp_path, "index") as cache:
            assert len(cache) == 0
            cache.set("k", "v")
            assert "k" in cache
            assert len(cache) == 1

    def test_empty_namespace_is_rejected(self, tmp_path: Path) -> None:
        with pytest.raises(ValueError, match="non-empty"):
            ContentCache(tmp_path, "   ")
