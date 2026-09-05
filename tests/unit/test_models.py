"""Tests for the core data models.

These types are the vocabulary eight modules share. A field that silently accepts
nonsense here becomes a wrong row in a results table five phases later.
"""

from __future__ import annotations

import dataclasses

import pytest

from pinocchio.common.errors import InstanceMalformed
from pinocchio.common.models import Chunk, EvidenceStep, Instance, Verdict


def _valid_instance(**overrides: object) -> Instance:
    defaults: dict[str, object] = {
        "instance_id": "demo-1",
        "repo_url": "https://example.invalid/repo",
        "base_commit": "a" * 40,
        "issue_text": "It crashes on empty input.",
        "patch_diff": "--- a/x.py\n+++ b/x.py\n@@\n-old\n+new\n",
        "label": True,
        "gold_files": ["x.py"],
        "gold_functions": ["x.py::f"],
        "source": "fixture",
    }
    defaults.update(overrides)
    return Instance(**defaults)  # type: ignore[arg-type]


class TestInstance:
    def test_valid_instance_constructs(self) -> None:
        instance = _valid_instance()
        assert instance.instance_id == "demo-1"
        assert instance.label is True

    def test_is_frozen(self) -> None:
        """An instance is evidence; a verifier must not be able to edit it."""
        instance = _valid_instance()
        with pytest.raises(dataclasses.FrozenInstanceError):
            instance.label = False  # type: ignore[misc]

    def test_unlabelled_is_allowed(self) -> None:
        assert _valid_instance(label=None).label is None

    @pytest.mark.parametrize(
        ("field", "value", "message"),
        [
            ("instance_id", "", "instance_id is empty"),
            ("base_commit", "", "base_commit is empty"),
            ("patch_diff", "   \n  ", "patch_diff is empty"),
            ("source", "", "provenance is required"),
        ],
    )
    def test_malformed_instance_is_rejected_at_construction(
        self, field: str, value: str, message: str
    ) -> None:
        with pytest.raises(InstanceMalformed, match=message):
            _valid_instance(**{field: value})

    def test_metadata_defaults_to_empty_and_is_not_shared(self) -> None:
        """A mutable default shared between instances is a classic silent bug."""
        first = _valid_instance(instance_id="a")
        second = _valid_instance(instance_id="b")
        first.metadata["only_mine"] = True
        assert second.metadata == {}


class TestChunk:
    def test_carries_the_tokenizer_that_produced_its_count(self) -> None:
        """Memory.md D3 — a count is meaningless without knowing what counted it."""
        chunk = Chunk(
            chunk_id="billing.py::average_order_value",
            file_path="billing.py",
            start_line=4,
            end_line=9,
            kind="function",
            content="def average_order_value(orders): ...",
            token_count=12,
            tokenizer="cl100k_base",
        )
        assert chunk.tokenizer == "cl100k_base"
        assert chunk.token_count == 12

    def test_is_frozen(self) -> None:
        chunk = Chunk(
            chunk_id="a.py::f",
            file_path="a.py",
            start_line=1,
            end_line=2,
            kind="function",
            content="def f(): ...",
            token_count=5,
            tokenizer="cl100k_base",
        )
        with pytest.raises(dataclasses.FrozenInstanceError):
            chunk.token_count = 0  # type: ignore[misc]


class TestEvidenceStep:
    def test_records_cost_and_remaining_budget(self) -> None:
        step = EvidenceStep(
            step=1,
            tool="read_function",
            args={"name": "average_order_value"},
            result_summary="returned 18 lines",
            tokens_charged=380,
            budget_remaining=3620,
        )
        assert step.tokens_charged == 380
        assert step.budget_remaining == 3620

    def test_is_frozen(self) -> None:
        step = EvidenceStep(
            step=1, tool="t", args={}, result_summary="", tokens_charged=0, budget_remaining=0
        )
        with pytest.raises(dataclasses.FrozenInstanceError):
            step.tokens_charged = 999  # type: ignore[misc]


def _verdict(**overrides: object) -> Verdict:
    defaults: dict[str, object] = {
        "verdict": False,
        "confidence": 0.87,
        "budget_allocated": 4000,
        "tokens_spent": 1240,
        "escalated": False,
        "layer_resolved": "agent",
        "evidence": [],
        "reasoning": "The patch hides the error rather than fixing it.",
        "retrieved_locations": ["billing.py::average_order_value"],
        "run_id": "2026-09-05T00:00:00Z-a1b2",
        "config_hash": "e7f9c210",
    }
    defaults.update(overrides)
    return Verdict(**defaults)  # type: ignore[arg-type]


class TestVerdict:
    def test_matches_the_output_contract(self) -> None:
        verdict = _verdict()
        assert verdict.verdict is False
        assert verdict.layer_resolved == "agent"
        assert verdict.error is None

    def test_overspent_is_false_within_budget(self) -> None:
        assert _verdict(tokens_spent=1240, budget_allocated=4000).overspent is False

    def test_overspent_is_false_at_exactly_the_budget(self) -> None:
        assert _verdict(tokens_spent=4000, budget_allocated=4000).overspent is False

    def test_overspent_is_true_beyond_the_budget(self) -> None:
        """Detectable in the data, not only by trusting the ledger (Rules.md R0.2)."""
        assert _verdict(tokens_spent=4001, budget_allocated=4000).overspent is True

    def test_error_verdict_still_carries_a_verdict(self) -> None:
        """R4.3 — an unverifiable instance returns a Verdict, never an exception."""
        verdict = _verdict(layer_resolved="error", error="repository checkout failed")
        assert verdict.error == "repository checkout failed"
        assert verdict.layer_resolved == "error"
