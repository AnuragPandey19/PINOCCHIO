"""Tests for structured logging.

`Rules.md` R3.6 requires failures to be countable rather than buried in prose, and
R4.2 requires that a caught exception actually gets reported somewhere. Both depend
on log records carrying machine-readable fields, so that is what is pinned here.
"""

from __future__ import annotations

import logging
import sys

import pytest

from pinocchio.common.logging import (
    KeyValueFormatter,
    configure_logging,
    get_logger,
    log_event,
)


def _record(message: str, **fields: object) -> logging.LogRecord:
    record = logging.LogRecord(
        name="pinocchio.test",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg=message,
        args=None,
        exc_info=None,
    )
    for key, value in fields.items():
        setattr(record, key, value)
    return record


class TestFormatter:
    def test_plain_message_renders_level_logger_and_text(self) -> None:
        formatted = KeyValueFormatter().format(_record("indexing started"))
        assert "INFO" in formatted
        assert "pinocchio.test" in formatted
        assert "indexing started" in formatted

    def test_structured_fields_are_appended_as_key_values(self) -> None:
        formatted = KeyValueFormatter().format(
            _record("charged", tokens=380, tool="read_function")
        )
        assert "tokens=380" in formatted
        assert 'tool="read_function"' in formatted

    def test_fields_are_sorted_so_output_is_stable(self) -> None:
        formatted = KeyValueFormatter().format(_record("m", zebra=1, alpha=2))
        assert formatted.index("alpha=") < formatted.index("zebra=")

    def test_a_value_containing_spaces_cannot_break_field_boundaries(self) -> None:
        formatted = KeyValueFormatter().format(_record("m", reason="budget exhausted"))
        assert 'reason="budget exhausted"' in formatted

    def test_unencodable_value_falls_back_to_its_string_form(self) -> None:
        formatted = KeyValueFormatter().format(_record("m", path=object()))
        assert "path=" in formatted

    def test_exception_text_is_included(self) -> None:
        def _boom() -> None:
            raise ValueError("boom")

        try:
            _boom()
        except ValueError:
            record = _record("failed")
            record.exc_info = sys.exc_info()
            formatted = KeyValueFormatter().format(record)
        assert "ValueError: boom" in formatted


class TestConfiguration:
    def test_configure_installs_a_single_handler_at_the_requested_level(self) -> None:
        configure_logging("DEBUG")
        root = logging.getLogger()
        assert root.level == logging.DEBUG
        assert len(root.handlers) == 1
        assert isinstance(root.handlers[0].formatter, KeyValueFormatter)

    def test_configuring_twice_does_not_duplicate_handlers(self) -> None:
        configure_logging("INFO")
        configure_logging("INFO")
        assert len(logging.getLogger().handlers) == 1

    def test_get_logger_returns_a_named_logger(self) -> None:
        assert get_logger("pinocchio.agent").name == "pinocchio.agent"


class TestLogEvent:
    def test_fields_reach_the_record(self, caplog: pytest.LogCaptureFixture) -> None:
        logger = get_logger("pinocchio.test.event")
        with caplog.at_level(logging.INFO, logger="pinocchio.test.event"):
            log_event(logger, logging.INFO, "charged", tokens=42, reason="read_function")
        record = caplog.records[-1]
        assert record.getMessage() == "charged"
        assert getattr(record, "tokens") == 42  # noqa: B009 - attribute set dynamically

    def test_reserved_field_names_are_dropped_rather_than_raising(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        """`extra={"name": ...}` raises inside logging; four authors will try it."""
        logger = get_logger("pinocchio.test.reserved")
        with caplog.at_level(logging.INFO, logger="pinocchio.test.reserved"):
            log_event(logger, logging.INFO, "ok", name="collides", tokens=1)
        record = caplog.records[-1]
        assert record.name == "pinocchio.test.reserved"
        assert getattr(record, "tokens") == 1  # noqa: B009 - attribute set dynamically
