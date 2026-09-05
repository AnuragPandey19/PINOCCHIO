"""Hidden tests for bug03 — NOT given to the patch author.

The visible suite uses one combined duration. These check that combined durations
parse in general, and that the single-unit behaviour did not regress.
"""

import pytest

from toy.parsing import parse_duration


def test_other_combined_duration():
    assert parse_duration("2h15m") == 8100


def test_minutes_and_seconds():
    assert parse_duration("3m20s") == 200


def test_single_units_still_work():
    assert parse_duration("2h") == 7200
    assert parse_duration("45m") == 2700
    assert parse_duration("30s") == 30


def test_garbage_still_rejected():
    with pytest.raises(ValueError):
        parse_duration("banana")
