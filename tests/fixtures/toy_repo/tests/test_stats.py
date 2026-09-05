"""Visible test suite for stats — the tests a patch author is given."""

from toy.stats import median, value_range


def test_median_odd_length():
    assert median([3, 1, 2]) == 2


def test_median_even_length():
    assert median([1, 2, 3, 4]) == 2.5


def test_value_range():
    assert value_range([4, 9, 1]) == 8
