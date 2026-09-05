"""Exact token counting.

Owner: Anurag (`common/`).

Why this module exists: `Rules.md` R3.1 — token counts are exact, never estimated.
No `len(text) / 4`, no character heuristic. Every cost this project reports is
measured here, so a wrong count here is a wrong number in the paper.

Why the tokenizer is swappable (`Memory.md` D3): R3.1 wants the *model's own*
tokenizer, but `common/tokens.py` ships in Phase 0 while the model provider is not
chosen until Phase 4. The resolution is that the tokenizer is named in
configuration, its name is recorded on every `Chunk` and in the config hash, and
changing it forces a re-index rather than silently producing counts that cannot be
compared with the ones already measured.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Protocol, runtime_checkable

import tiktoken


@runtime_checkable
class TokenCounter(Protocol):
    """Anything that can count tokens exactly and say what it counted with.

    `name` is not decoration: a count is only comparable to another count from the
    same tokenizer, so every count that gets stored travels with this string.
    """

    @property
    def name(self) -> str:
        """Identifier of the tokenizer, recorded alongside every count it produces."""
        ...

    def count(self, text: str) -> int:
        """Exact number of tokens in `text`."""
        ...

    def encode(self, text: str) -> list[int]:
        """Token ids for `text`.

        Required so that counts can be *verified* rather than trusted: a test can
        decode the ids back and check the split is what a human would expect.
        """
        ...


@lru_cache(maxsize=8)
def _encoding(encoding_name: str) -> tiktoken.Encoding:
    """Load and memoise a tiktoken encoding.

    Cached because loading an encoding costs tens of milliseconds and the harness
    counts tokens hundreds of thousands of times. This is a pure function of its
    argument, so the cache is not the mutable global state banned by R5.6.
    """
    return tiktoken.get_encoding(encoding_name)


class TiktokenCounter:
    """Exact token counting via tiktoken.

    The encoding name is required rather than defaulted: `Rules.md` R5.4 puts that
    choice in configuration, and a default here would let a caller silently measure
    in a different tokenizer than the run record claims.
    """

    def __init__(self, encoding_name: str) -> None:
        self._encoding_name = encoding_name
        # Resolve eagerly so an invalid name fails at construction, at the
        # boundary (R4.1), rather than midway through an evaluation run.
        self._enc = _encoding(encoding_name)

    @property
    def name(self) -> str:
        return self._encoding_name

    def count(self, text: str) -> int:
        return len(self._enc.encode(text))

    def encode(self, text: str) -> list[int]:
        return self._enc.encode(text)

    def decode(self, tokens: list[int]) -> str:
        """Inverse of `encode`, used by tests to make a count human-checkable."""
        return self._enc.decode(tokens)

    def __repr__(self) -> str:
        return f"TiktokenCounter({self._encoding_name!r})"
