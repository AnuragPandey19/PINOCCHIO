"""v4.1: runs stranded by a server crash or restart are marked failed when the server starts,
while runs owned by a live program (another server, `pinocchio verify` in a terminal) stay."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from pinocchio.core import storage as storage_module
from pinocchio.core.storage import RESTART_MESSAGE, StorageEngine


def _engine(tmp_path: Path) -> StorageEngine:
    return StorageEngine(db_path=str(tmp_path / "runs.db"))


def _new(s: StorageEngine, run_id: str) -> None:
    s.create_assessment(run_id, "title", "diff --git a/x b/x", "hash-" + run_id)


def _owner(s: StorageEngine, run_id: str) -> tuple[int, float] | None:
    with s.connection() as conn:
        row = conn.execute("SELECT pid, started FROM run_owners WHERE assessment_id = ?", (run_id,)).fetchone()
    return (row["pid"], row["started"]) if row else None


def test_stranded_runs_fail_live_and_finished_ones_stay(tmp_path: Path) -> None:
    s = _engine(tmp_path)
    for run in ("queued_live", "running_live", "dead_owner", "no_owner", "done"):
        _new(s, run)
    s.update_assessment_status("running_live", "RUNNING")
    s.update_assessment_status("dead_owner", "RUNNING")
    s.update_assessment_status("done", "COMPLETED", verdict="ACCEPT")
    with s.connection() as conn:
        conn.execute("UPDATE run_owners SET pid = 999999, started = 1 WHERE assessment_id = 'dead_owner'")
        conn.execute("DELETE FROM run_owners WHERE assessment_id = 'no_owner'")  # a run saved before v4.1

    assert s.fail_orphaned_runs() == 2
    status = {r: s.get_assessment(r)["status"] for r in ("queued_live", "running_live", "dead_owner", "no_owner", "done")}
    assert status == {"queued_live": "PENDING", "running_live": "RUNNING", "dead_owner": "FAILED",
                      "no_owner": "FAILED", "done": "COMPLETED"}
    assert s.get_assessment("dead_owner")["error_message"] == RESTART_MESSAGE
    assert s.get_assessment("done")["verdict"] == "ACCEPT"
    assert s.fail_orphaned_runs() == 0, "nothing left to clean up"


def test_a_reused_pid_is_not_mistaken_for_the_owner(tmp_path: Path) -> None:
    s = _engine(tmp_path)
    _new(s, "after_reboot")
    pid, started = _owner(s, "after_reboot")
    with s.connection() as conn:  # same pid, but that process started at another time: a different program
        conn.execute("UPDATE run_owners SET started = ? WHERE assessment_id = 'after_reboot'", (started - 3600,))
    assert s.fail_orphaned_runs() == 1 and s.get_assessment("after_reboot")["status"] == "FAILED"


def test_finished_runs_release_their_owner(tmp_path: Path) -> None:
    s = _engine(tmp_path)
    _new(s, "r1")
    assert _owner(s, "r1") is not None
    s.update_assessment_status("r1", "RUNNING")
    s.update_assessment_status("r1", "FAILED", error_message="boom")
    assert _owner(s, "r1") is None


def test_server_start_cleans_up(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    s = _engine(tmp_path)
    _new(s, "stranded")
    with s.connection() as conn:
        conn.execute("DELETE FROM run_owners")
    monkeypatch.setattr(StorageEngine, "_instance", s)
    from pinocchio.web.app import create_app

    with TestClient(create_app(legacy_api=False)):  # entering runs the app's startup
        pass
    assert s.get_assessment("stranded")["status"] == "FAILED"
    assert storage_module.RESTART_MESSAGE in s.get_assessment("stranded")["error_message"]
