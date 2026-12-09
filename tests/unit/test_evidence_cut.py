"""What the budget left out is recorded for the run page: count, tokens, top pieces by relevance."""

from __future__ import annotations

from types import SimpleNamespace

from pinocchio.budget.scoring_and_knapsack import ScoredChunk
from pinocchio.core.pipeline import CUT_SHOWN, describe_cut


def _chunk(i: int, score: float, tokens: int = 10) -> ScoredChunk:
    return ScoredChunk(chunk_id=f"c{i}", content="x", tokens=tokens, category="hop2_helper",
                       is_protected=False, score=score, file_path=f"f{i}.py")


def _source(i: int) -> SimpleNamespace:
    return SimpleNamespace(chunk_id=f"c{i}", file_path=f"src/f{i}.py", symbol_name=f"fn{i}",
                           start_line=i * 10, end_line=i * 10 + 5)


def test_counts_and_orders_what_was_left_out() -> None:
    scored = [_chunk(1, 0.9), _chunk(2, 0.2, 30), _chunk(3, 0.7, 20), _chunk(4, 0.5)]
    cut = describe_cut(scored, [scored[0]], [_source(i) for i in range(1, 5)])
    assert cut["count"] == 3 and cut["tokens"] == 60
    assert [x["symbol_name"] for x in cut["shown"]] == ["fn3", "fn4", "fn2"]  # most related first
    assert cut["shown"][0] == {"file_path": "src/f3.py", "symbol_name": "fn3", "start_line": 30,
                               "end_line": 35, "category": "hop2_helper", "score": 0.7, "tokens": 20}


def test_nothing_left_out() -> None:
    scored = [_chunk(1, 0.9)]
    assert describe_cut(scored, scored, [_source(1)]) == {"count": 0, "tokens": 0, "shown": []}


def test_only_the_top_pieces_are_named() -> None:
    scored = [_chunk(i, i / 100) for i in range(1, 80)]
    cut = describe_cut(scored, [], [_source(i) for i in range(1, 80)])
    assert cut["count"] == 79 and len(cut["shown"]) == CUT_SHOWN
    assert cut["shown"][0]["symbol_name"] == "fn79"


def test_no_code_is_stored_for_cut_pieces() -> None:
    cut = describe_cut([_chunk(1, 0.5)], [], [_source(1)])
    assert "content" not in cut["shown"][0]
