"""One model call at a time: runs wait their turn for the model, first come, first served.

Why: every verification runs on its own worker thread, so three Verify clicks used to send
three requests to the model server at once. A laptop GPU then serves them side by side, each
slows down, and on 5 Dec 2026 the copies filled the shared context until all of them failed.

Everything before the jury (fetching, parsing, ranking code) still runs in parallel; only the
step that talks to the model waits here:

    with model_turn("asm_1", on_wait=lambda ahead: log(f"waiting, {ahead} ahead")):
        call the model

    queue_state() -> ["asm_1", "asm_2"]   # asm_1 is using the model, asm_2 waits

This works inside one server process (how start_pinocchio.bat runs it). Several server
processes would each have their own line.
"""

from __future__ import annotations

import threading
import time
from collections import deque
from contextlib import contextmanager
from typing import Callable, Iterator

_cv = threading.Condition()
_line: deque[str] = deque()


@contextmanager
def model_turn(run_id: str, on_wait: Callable[[int], None] | None = None) -> Iterator[float]:
    """Wait until it is this run's turn, then hold the model until the block ends.

    Yields the seconds spent waiting (0.0 when the model was free).
    """
    started = time.perf_counter()
    with _cv:
        _line.append(run_id)
        ahead = list(_line).index(run_id)
        if ahead and on_wait is not None:
            on_wait(ahead)
        _cv.wait_for(lambda: _line[0] == run_id)
    try:
        yield round(time.perf_counter() - started, 2)
    finally:
        with _cv:
            _line.remove(run_id)
            _cv.notify_all()


def queue_state() -> list[str]:
    """Run ids in line: the first is using the model, the rest wait in this order."""
    with _cv:
        return list(_line)
