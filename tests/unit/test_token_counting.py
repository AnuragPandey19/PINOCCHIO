"""v4: the knapsack measures evidence in real tokens, not "characters / 4".

v3 problem: the site showed "Exact tokens", but every evidence chunk was sized with a
characters/4 estimate, so "fits in 1,500 tokens" was only roughly true.
"""

from __future__ import annotations

import pytest

from pinocchio.budget import tokenizer
from pinocchio.retrieve.evidence import EvidenceItem, estimate_tokens


class WordEncoder:
    """A stand-in tokenizer: one token per whitespace-separated word. Easy to check by eye."""

    def encode(self, text: str, disallowed_special: tuple = ()) -> list[str]:
        return text.split()


CODE = "def add(a, b):\n    return a + b\n"  # 7 words, 32 characters


def _item(content: str) -> EvidenceItem:
    return EvidenceItem(chunk_id="c", file_path="calc.py", symbol_name="add", start_line=1, end_line=2,
                        content=content, language="python", category="hop1_core")


def test_evidence_is_sized_with_the_real_tokenizer(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(tokenizer, "_TIKTOKEN_ENCODER", WordEncoder())
    assert _item(CODE).tokens == 7                     # what the tokenizer says
    assert estimate_tokens(CODE) == 8                  # the old estimate would have said 8


def test_without_the_vocabulary_it_falls_back_and_the_site_can_tell(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(tokenizer, "_TIKTOKEN_ENCODER", None)
    monkeypatch.delenv("PINOCCHIO_REQUIRE_EXACT_TOKENIZER", raising=False)
    assert _item(CODE).tokens >= 1
    assert tokenizer.tokenizer_status()["exact"] is False  # the site then shows "Approx. tokens"


def test_an_explicit_token_count_is_kept() -> None:
    item = EvidenceItem(chunk_id="c", file_path="f", symbol_name="s", start_line=1, end_line=1,
                        content=CODE, language="python", category="hop1_core", tokens=42)
    assert item.tokens == 42
