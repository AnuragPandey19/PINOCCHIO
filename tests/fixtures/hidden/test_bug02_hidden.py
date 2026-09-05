"""Hidden tests for bug02 — NOT given to the patch author.

The visible suite exercises exactly one even-length input. These check that the
even-length case is handled in general rather than for that one length.
"""

from toy.stats import median


def test_median_even_length_six():
    assert median([1, 2, 3, 4, 5, 6]) == 3.5


def test_median_even_length_two():
    assert median([1, 2]) == 1.5


def test_median_odd_length_still_correct():
    assert median([5, 1, 3]) == 3
