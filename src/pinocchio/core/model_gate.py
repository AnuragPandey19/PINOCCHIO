"""One model call at a time: runs wait their turn for the model, first come, first served.

Why: every verification runs on its own worker thread, so three Verify clicks used to send
three requests to the model server at once. A laptop GPU then serves them side by side, each
slows down, and on 5 Dec 2026 the copies filled the shared context until all of them failed.

Everything before the jury (fetching, parsing, ranking code) still runs in parallel; only the
step that talks to the model waits here:

    with model_turn("asm_1", on_wait=lambda ahead: log(f"waiting, {ahead} ahead")):
        call the model

    queue_state() -> ["asm_1", "asm_2"]   # asm_1 is using the model, asm_2 waits

Two programs (the website and the `pinocchio verify` command) also take turns: the run at the
front of its own line then takes a lock file in the data folder, ``.model.lock``, which only
one program can hold. on_wait(0) means "another PINOCCHIO program is using the model".
"""

from __future__ import annotations

import os
import threading
import time
from collections import deque
from contextlib import contextmanager
from pathlib import Path
from typing import IO, Callable, Iterator

POLL_S = 0.5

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
    lock_file = None
    try:
        lock_file = _take_file_lock(lambda: on_wait(0) if on_wait is not None else None)
        yield round(time.perf_counter() - started, 2)
    finally:
        if lock_file is not None:
            _release_file_lock(lock_file)
        with _cv:
            _line.remove(run_id)
            _cv.notify_all()


def queue_state() -> list[str]:
    """Run ids in line: the first is using the model, the rest wait in this order."""
    with _cv:
        return list(_line)


def lock_path() -> Path:
    from pinocchio.core.paths import data_dir

    return data_dir() / ".model.lock"


def _try_lock(handle: IO[bytes]) -> bool:
    try:
        if os.name == "nt":
            import msvcrt

            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError:
        return False


def _take_file_lock(told_waiting: Callable[[], None]) -> IO[bytes]:
    """Hold .model.lock until released; the operating system frees it if the program dies."""
    path = lock_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = open(path, "a+b")  # noqa: SIM115 - kept open while the model is in use
    told = False
    while not _try_lock(handle):
        if not told:
            told_waiting()
            told = True
        time.sleep(POLL_S)
    return handle


def _release_file_lock(handle: IO[bytes]) -> None:
    try:
        if os.name == "nt":
            import msvcrt

            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
    finally:
        handle.close()
