"""Your judgement on a run ("is this a real fix?"): saved per user, never changes the verdict."""

from __future__ import annotations

import csv
import io
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from pinocchio.core import pipeline as services
from pinocchio.core.storage import StorageEngine
from pinocchio.web.routes import gateway as gateway_route
from pinocchio.web.routes.feedback import _cell, summarise
from tests.gateway.test_v3_integration import (
    BILLING_BEFORE, MERGE_BASE, PR, _fake_model, add_tarball, shop_pull_request,
)


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    storage = StorageEngine(db_path=str(tmp_path / "portal.db"))
    storage.initialize()
    monkeypatch.setattr(StorageEngine, "_instance", storage)
    monkeypatch.setenv("PINOCCHIO_DATA_DIR", str(tmp_path / "data"))
    from pinocchio.web.app import app

    return TestClient(app)


def _signup(c: TestClient, user: str = "anurag", pw: str = "correct horse") -> None:
    assert c.post("/api/portal/register", json={"username": user, "password": pw}).status_code == 201


def _one_run(c: TestClient, monkeypatch: pytest.MonkeyPatch) -> str:
    fake = shop_pull_request()
    add_tarball(fake, MERGE_BASE, {"toy/billing.py": BILLING_BEFORE.encode(), "README.md": b"shop\n"})
    monkeypatch.setattr(gateway_route, "make_client", fake.client)
    monkeypatch.setattr(services, "build_model", lambda provider=None: _fake_model())
    monkeypatch.setattr(services, "resolve_provider", lambda explicit=None: "custom")
    return c.post("/api/portal/verify", json={"url": PR, "token_budget": 1000}).json()["id"]


def test_label_update_and_clear(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    _signup(client)
    run = _one_run(client, monkeypatch)
    before = client.get(f"/api/portal/assessments/{run}").json()
    assert before["feedback"] is None
    r = client.put(f"/api/portal/assessments/{run}/feedback", json={"label": "not_real_fix", "note": "  root cause elsewhere "})
    assert r.status_code == 200 and r.json()["label"] == "not_real_fix" and r.json()["note"] == "root cause elsewhere"
    client.put(f"/api/portal/assessments/{run}/feedback", json={"label": "real_fix"})
    after = client.get(f"/api/portal/assessments/{run}").json()
    assert after["feedback"]["label"] == "real_fix"
    assert after["verdict"] == before["verdict"], "a label never changes the verdict"
    assert client.delete(f"/api/portal/assessments/{run}/feedback").status_code == 200
    assert client.get(f"/api/portal/assessments/{run}").json()["feedback"] is None


def test_bad_input_is_refused(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    _signup(client)
    run = _one_run(client, monkeypatch)
    assert client.put(f"/api/portal/assessments/{run}/feedback", json={"label": "maybe"}).status_code == 422
    assert client.put(f"/api/portal/assessments/{run}/feedback",
                      json={"label": "unsure", "note": "x" * 1001}).status_code == 422


def test_only_the_runs_owner_can_label_it(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    _signup(client)
    run = _one_run(client, monkeypatch)
    client.post("/api/portal/logout")
    _signup(client, "harshita", "another password")
    assert client.put(f"/api/portal/assessments/{run}/feedback", json={"label": "real_fix"}).status_code == 404
    assert client.get("/api/portal/feedback/summary").json()["labelled"] == 0


def test_summary_and_csv(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    _signup(client)
    run = _one_run(client, monkeypatch)
    client.put(f"/api/portal/assessments/{run}/feedback", json={"label": "real_fix", "note": "=HYPERLINK(1)"})
    s = client.get("/api/portal/feedback/summary").json()
    assert s["labelled"] == 1 and s["by_label"]["real_fix"] == 1
    r = client.get("/api/portal/feedback/export.csv")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    rows = list(csv.DictReader(io.StringIO(r.text)))
    assert rows[0]["id"] == run and rows[0]["label"] == "real_fix"
    assert rows[0]["note"] == "'=HYPERLINK(1)", "a formula in a note must not run when opened in Excel"


def test_summarise_scores_only_decided_and_sure() -> None:
    rows = [
        {"verdict": "ACCEPT", "label": "real_fix"},       # right
        {"verdict": "ACCEPT", "label": "not_real_fix"},   # wrong
        {"verdict": "REJECT", "label": "not_real_fix"},   # right
        {"verdict": "ABSTAIN", "label": "real_fix"},      # no verdict
        {"verdict": "REJECT", "label": "unsure"},         # not scored
    ]
    s = summarise(rows)
    assert (s["labelled"], s["decided"], s["right"], s["no_verdict"]) == (5, 3, 2, 1)
    assert s["by_label"] == {"real_fix": 2, "not_real_fix": 2, "unsure": 1}


def test_csv_cell_escaping() -> None:
    assert [_cell(v) for v in ("=1+1", "+x", "-2", "@a", "ok", None, 3)] == ["'=1+1", "'+x", "'-2", "'@a", "ok", "", "3"]
    assert _cell(-0.25) == "-0.25", "numbers (negative jury scores) are research data and stay unchanged"
