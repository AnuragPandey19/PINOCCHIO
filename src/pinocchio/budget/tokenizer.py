"""Tokenization utilities.

v3: which counter is in use is now visible (`tokenizer_mode()`) and recorded with
every result. Without the cached cl100k_base vocabulary the counts are a
word/character ESTIMATE; setting PINOCCHIO_REQUIRE_EXACT_TOKENIZER=1 makes that a
hard error instead, for experiments whose numbers go into a paper.
"""

from __future__ import annotations
import math
import os
import re

try:
    import tiktoken
    _TIKTOKEN_ENCODER = tiktoken.get_encoding("cl100k_base")
    _LOAD_ERROR: str | None = None
except Exception as _exc:  # missing package or vocabulary not downloadable
    _TIKTOKEN_ENCODER = None
    _LOAD_ERROR = f"{type(_exc).__name__}: {_exc}"[:300]

EXACT_MODE = "tiktoken:cl100k_base"
HEURISTIC_MODE = "heuristic_estimate"


class ExactTokenizerUnavailable(RuntimeError):
    """Raised when exact counts are required but cl100k_base could not be loaded."""


def tokenizer_mode() -> str:
    """"tiktoken:cl100k_base" for exact counts, "heuristic_estimate" otherwise."""
    return EXACT_MODE if _TIKTOKEN_ENCODER is not None else HEURISTIC_MODE


def tokenizer_status() -> dict[str, object]:
    return {"mode": tokenizer_mode(), "exact": _TIKTOKEN_ENCODER is not None, "load_error": _LOAD_ERROR}


def _require_exact() -> bool:
    return os.environ.get("PINOCCHIO_REQUIRE_EXACT_TOKENIZER", "").strip().lower() in {"1", "true", "yes"}


def count_tokens(text: str) -> int:
    """Count tokens with tiktoken when available, else a deterministic estimate (see module doc)."""
    if not text:
        return 0
    if _TIKTOKEN_ENCODER is not None:
        try:
            return len(_TIKTOKEN_ENCODER.encode(text, disallowed_special=()))
        except Exception:
            pass
    if _require_exact():
        raise ExactTokenizerUnavailable(
            "exact token counts required (PINOCCHIO_REQUIRE_EXACT_TOKENIZER=1) but cl100k_base "
            f"is unavailable: {_LOAD_ERROR}. Run scripts/fetch_tokenizer.py once with internet."
        )
    # Deterministic character & word hybrid heuristic (approx 3.7 chars per token)
    words = len(re.findall(r"\w+|[^\w\s]", text, re.UNICODE))
    chars = len(text)
    return max(1, math.ceil((words * 0.7) + (chars * 0.15)))
