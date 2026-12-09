"""One model call at a time, first come first served, and a failure never blocks the line."""

from __future__ import annotations

import threading
import time

import pytest

from pinocchio.core import model_gate
from pinocchio.core.model_gate import model_turn, queue_state


def test_never_two_inside_and_in_arrival_order() -> None:
    inside, most, order, waits = [0], [0], [], {}
    lock = threading.Lock()
    first_in = threading.Event()

    def run(i: int) -> None:
        with model_turn(f"r{i}", on_wait=lambda ahead: waits.__setitem__(i, ahead)):
            with lock:
                inside[0] += 1
                most[0] = max(most[0], inside[0])
                order.append(i)
            first_in.set()
            time.sleep(0.05)
            with lock:
                inside[0] -= 1

    threads = [threading.Thread(target=run, args=(0,))]
    threads[0].start()
    first_in.wait(2)
    for i in range(1, 6):  # arrive one by one while r0 holds the model
        t = threading.Thread(target=run, args=(i,))
        t.start()
        threads.append(t)
        deadline = time.time() + 2
        while f"r{i}" not in queue_state() and time.time() < deadline:
            time.sleep(0.005)
    for t in threads:
        t.join(5)
    assert most[0] == 1, "two runs talked to the model at the same time"
    assert order == [0, 1, 2, 3, 4, 5], "first come, first served"
    assert waits == {1: 1, 2: 2, 3: 3, 4: 4, 5: 5}, "each run was told how many are ahead"
    assert queue_state() == []


def test_a_failure_releases_the_model() -> None:
    with pytest.raises(RuntimeError):
        with model_turn("boom"):
            raise RuntimeError("model call failed")
    assert queue_state() == []
    with model_turn("next") as waited:
        assert waited < 1.0 and queue_state() == ["next"]


def test_free_model_means_no_wait_message() -> None:
    told = []
    with model_turn("alone", on_wait=told.append):
        pass
    assert told == [] and model_gate.queue_state() == []


def test_another_program_holding_the_model_makes_runs_wait(tmp_path, monkeypatch) -> None:  # noqa: ANN001
    """The website and the `pinocchio` command are two programs: they share .model.lock."""
    monkeypatch.setenv("PINOCCHIO_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(model_gate, "POLL_S", 0.02)
    other_program = model_gate._take_file_lock(lambda: None)
    told, entered = [], []

    def run() -> None:
        with model_turn("cli-run", on_wait=told.append):
            entered.append(True)

    t = threading.Thread(target=run)
    t.start()
    time.sleep(0.3)
    assert entered == [] and told == [0], "waits, and is told another program has the model"
    model_gate._release_file_lock(other_program)
    t.join(2)
    assert entered == [True] and queue_state() == []
