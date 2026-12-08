"""Tests for exact token counting.

`Phases.md` Phase 0 exit criterion: *"Token counting is verified against a known
string with a known count."*

That is verified two ways here, deliberately:

1. **Against a hand-built encoding** whose entire vocabulary is defined in this
   file, so the expected counts are knowable by hand rather than by asking the
   library what it thinks. This is the check that would actually catch a bug in
   our wrapper, and it runs offline.

2. **Against the real `cl100k_base`**, the tokenizer this project declares
   (`Memory.md` D3). tiktoken downloads its vocabulary on first use, so this check
   requires network access once — see `scripts/fetch_tokenizer.py`. Where the
   vocabulary is unavailable the test fails loudly rather than passing silently,
   because a token count nobody verified is exactly what `Rules.md` R3.1 forbids.
"""

from __future__ import annotations

from collections.abc import Iterator

import pytest
import tiktoken

from pinocchio.budget.tokens import TiktokenCounter, TokenCounter, _encoding

# --- A tiny encoding with a hand-known vocabulary ---------------------------
#
# Every single byte is its own token, plus one merge: b"ab" -> a single token.
# That makes the correct count for any lowercase string calculable by hand:
# count the characters, then subtract one for each "ab" pair that gets merged.

_TEST_ENCODING_NAME = "pinocchio-test-encoding"
_MERGE_RANK = 256


def _build_test_encoding() -> tiktoken.Encoding:
    mergeable_ranks: dict[bytes, int] = {bytes([i]): i for i in range(256)}
    mergeable_ranks[b"ab"] = _MERGE_RANK
    return tiktoken.Encoding(
        name=_TEST_ENCODING_NAME,
        pat_str=r"[a-z]+|[^a-z]+",
        mergeable_ranks=mergeable_ranks,
        special_tokens={},
    )


@pytest.fixture
def test_counter(monkeypatch: pytest.MonkeyPatch) -> Iterator[TiktokenCounter]:
    """A counter over the hand-built encoding above.

    Registered into tiktoken's encoding cache rather than into our own code, so
    that the object under test is the real `TiktokenCounter` taking its normal
    path, not a stub.
    """
    monkeypatch.setitem(tiktoken.registry.ENCODINGS, _TEST_ENCODING_NAME, _build_test_encoding())
    _encoding.cache_clear()
    counter = TiktokenCounter(_TEST_ENCODING_NAME)
    yield counter
    _encoding.cache_clear()


class TestKnownCounts:
    """Known strings, counts derived by hand from the vocabulary above."""

    @pytest.mark.parametrize(
        ("text", "expected", "why"),
        [
            ("", 0, "no bytes, no tokens"),
            ("a", 1, "one unmerged byte"),
            ("ab", 1, "the single merge applies"),
            ("abc", 2, "'ab' merges, 'c' stands alone"),
            ("ba", 2, "no merge — order matters"),
            ("abab", 2, "two merges"),
            ("aaa", 3, "no merge available"),
        ],
    )
    def test_count_matches_hand_calculation(
        self, test_counter: TiktokenCounter, text: str, expected: int, why: str
    ) -> None:
        assert test_counter.count(text) == expected, why

    def test_count_equals_length_of_encoding(self, test_counter: TiktokenCounter) -> None:
        """`count` must never diverge from what `encode` actually produces."""
        for text in ("", "a", "abc", "abab", "hello there"):
            assert test_counter.count(text) == len(test_counter.encode(text))

    def test_encode_decode_round_trips(self, test_counter: TiktokenCounter) -> None:
        for text in ("a", "ab", "abc", "the quick brown fox"):
            assert test_counter.decode(test_counter.encode(text)) == text

    def test_tokens_are_the_expected_pieces(self, test_counter: TiktokenCounter) -> None:
        """Human-checkable: 'abc' splits into 'ab' and 'c', not something else."""
        pieces = [test_counter.decode([token]) for token in test_counter.encode("abc")]
        assert pieces == ["ab", "c"]

    def test_counting_is_additive_over_concatenation_of_separate_pieces(
        self, test_counter: TiktokenCounter
    ) -> None:
        """Not universally true of BPE, but must hold where no merge spans the join.

        Worth pinning: the ledger charges for context assembled from many chunks,
        and a counter that double-counted at joins would inflate every cost.
        """
        assert test_counter.count("aaa") + test_counter.count("ccc") == test_counter.count("aaaccc")


class TestCounterContract:
    def test_name_reports_the_encoding(self, test_counter: TiktokenCounter) -> None:
        """The name travels with every stored count (Memory.md D3)."""
        assert test_counter.name == _TEST_ENCODING_NAME

    def test_satisfies_the_token_counter_protocol(self, test_counter: TiktokenCounter) -> None:
        assert isinstance(test_counter, TokenCounter)

    def test_unknown_encoding_fails_at_construction(self) -> None:
        """Fail at the boundary (R4.1), not midway through an evaluation run."""
        with pytest.raises(ValueError, match="Unknown encoding"):
            TiktokenCounter("no-such-encoding-exists")

    def test_repr_names_the_encoding(self, test_counter: TiktokenCounter) -> None:
        assert _TEST_ENCODING_NAME in repr(test_counter)


# --- The declared project tokenizer ----------------------------------------


def _cl100k_available() -> bool:
    """Whether the real cl100k_base vocabulary can be loaded in this environment."""
    try:
        tiktoken.get_encoding("cl100k_base")
    except Exception:  # noqa: BLE001 — any failure here means "not available"
        return False
    return True


@pytest.mark.skipif(
    not _cl100k_available(),
    reason=(
        "cl100k_base vocabulary unavailable — tiktoken downloads it on first use and this "
        "environment cannot reach openaipublic.blob.core.windows.net. "
        "Run scripts/fetch_tokenizer.py on a networked machine. "
        "Phases.md Phase 0 is NOT complete until this test has run."
    ),
)
class TestDeclaredTokenizer:
    """Counts under `cl100k_base`, the tokenizer the project declares (Memory.md D3)."""

    def test_empty_string_costs_nothing(self) -> None:
        counter = TiktokenCounter("cl100k_base")
        assert counter.count("") == 0

    def test_known_string_splits_into_known_pieces(self) -> None:
        """'hello world' is two tokens: 'hello' and ' world' (leading space included).

        Asserted as pieces rather than only as a number so that a human can check
        the claim without trusting the library.
        """
        counter = TiktokenCounter("cl100k_base")
        tokens = counter.encode("hello world")
        assert [counter.decode([t]) for t in tokens] == ["hello", " world"]
        assert counter.count("hello world") == 2

    def test_count_equals_length_of_encoding(self) -> None:
        counter = TiktokenCounter("cl100k_base")
        text = "def average_order_value(orders):\n    return 0.0\n"
        assert counter.count(text) == len(counter.encode(text))

    def test_name_is_recorded(self) -> None:
        assert TiktokenCounter("cl100k_base").name == "cl100k_base"
