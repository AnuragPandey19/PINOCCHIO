"""Visible test suite for parsing — the tests a patch author is given."""

from toy.parsing import parse_duration


def test_seconds():
    assert parse_duration("90s") == 90


def test_minutes():
    assert parse_duration("5m") == 300


def test_hours_and_minutes():
    assert parse_duration("1h30m") == 5400
