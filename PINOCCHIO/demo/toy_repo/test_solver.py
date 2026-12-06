"""Tests for the solver module."""

from solver import evaluate_expression, solve_quadratic


def test_real_roots():
    """x^2 - 5x + 6 = 0 => x=2, x=3"""
    roots = solve_quadratic(1, -5, 6)
    assert roots is not None
    assert set(roots) == {2.0, 3.0}


def test_no_real_roots():
    """x^2 + 1 = 0 => no real roots"""
    assert solve_quadratic(1, 0, 1) is None


def test_evaluate_expression():
    assert evaluate_expression("2 + 3") == 5.0
    assert evaluate_expression("10 / 2") == 5.0
