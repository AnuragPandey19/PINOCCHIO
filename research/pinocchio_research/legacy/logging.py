"""Structured logging.

Owner: Anurag (`common/`).

Why this module exists: `Rules.md` R4.2 bans swallowing exceptions, which means
every recoverable failure has to go somewhere a human will actually see it — and
R3.6 requires that failures are counted rather than hidden. Free-form log strings
make that counting a grep exercise. So log records carry structured fields, and
the message is for humans while the fields are for machines.

Standard library only (R2.4). No third-party logging framework is needed to
attach a dict to a record.
"""

from __future__ import annotations

import json
import logging
import sys
from typing import Any

_RESERVED = frozenset(logging.LogRecord("", 0, "", 0, "", None, None).__dict__) | {
    "message",
    "asctime",
    "taskName",
}


class KeyValueFormatter(logging.Formatter):
    """Render a record as `level logger message key=value ...`.

    Chosen over JSON lines for the console because the CLI is read by humans
    hundreds of times a day (`Design.md` §0) and JSON is hostile to scanning.
    Values are JSON-encoded individually so a value containing a space or a quote
    cannot break the field boundaries.
    """

    def format(self, record: logging.LogRecord) -> str:
        base = f"{record.levelname:<8} {record.name} {record.getMessage()}"
        extras = {k: v for k, v in record.__dict__.items() if k not in _RESERVED}
        if extras:
            rendered = " ".join(
                f"{k}={json.dumps(v, default=str)}" for k, v in sorted(extras.items())
            )
            base = f"{base} {rendered}"
        if record.exc_info:
            base = f"{base}\n{self.formatException(record.exc_info)}"
        return base


def configure_logging(level: str = "INFO") -> None:
    """Install the project's handler on the root logger.

    Called once, by the CLI, at the boundary. Library modules never configure
    logging — they only ask for a logger — because a library that reconfigures
    global handlers on import makes the caller's output unpredictable.

    Writes to stderr so that logging never contaminates piped CLI output.
    """
    handler = logging.StreamHandler(stream=sys.stderr)
    handler.setFormatter(KeyValueFormatter())
    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(level.upper())


def get_logger(name: str) -> logging.Logger:
    """Return the logger a module should use.

    Wrapped rather than calling `logging.getLogger` directly so that the project
    has one place to change if logging ever needs to become richer.
    """
    return logging.getLogger(name)


def log_event(logger: logging.Logger, level: int, message: str, **fields: Any) -> None:
    """Log `message` with structured `fields` attached.

    Exists because `logger.info(msg, extra={...})` is easy to get wrong — `extra`
    keys that collide with `LogRecord` attributes raise at runtime — and this
    project logs from many modules written by four people.
    """
    safe = {k: v for k, v in fields.items() if k not in _RESERVED}
    logger.log(level, message, extra=safe)
