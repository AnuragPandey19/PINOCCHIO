"""The queue page's data: your runs in progress and their place in the line for the model."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from pinocchio.core import pipeline as services
from pinocchio.core.storage import StorageEngine
from pinocchio.web.routes import gateway as gateway_route
from pinocchio.web.routes import queue as queue_route
from tests.gateway.test_v3_integration import (
    BILLING_BEFORE, MERGE_BASE, PR, _fake_model, add_tarball, shop_pull_request,
)


@pytest.fixture
def setup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[TestClient, StorageEngine]:
    storage = StorageEngine(db_path=str(tmp_path / "portal.db"))
    storage.initialize()
    monkeypatch.setattr(StorageEngine, "_instance", storage)
    monkeypatch.setenv("PINOCCHIO_DATA_DIR", str(tmp_path / "data"))
    fake = shop_pull_request()
    add_tarball(fake, MERGE_BASE, {"toy/billing.py": BILLING_BEFORE.encode(), "README.md": b"shop\n"})
    monkeypatch.setattr(gateway_route, "make_client", fake.client)
    monkeypatch.setattr(services, "build_model", lambda provider=None: _fake_model())
    monkeypatch.setattr(services, "resolve_provider", lambda explicit=None: "custom")
    from pinocchio.web.app import app

    c = TestClient(app)
    assert c.post("/api/portal/register", json={"username": "anurag", "password": "correct horse"}).status_code == 201
    return c, storage


def test_nothing_in_progress(setup: tuple[TestClient, StorageEngine]) -> None:
    c, _ = setup
    assert c.get("/api/portal/queue").json() == {"runs": [], "others_in_line": 0}


def test_places_in_line(setup: tuple[TestClient, StorageEngine], monkeypatch: pytest.MonkeyPatch) -> None:
    c, storage = setup
    a = c.post("/api/portal/verify", json={"url": PR, "token_budget": 1000}).json()["id"]
    b = c.post("/api/portal/verify", json={"url": PR, "token_budget": 1000}).json()["id"]
    for run in (a, b):  # pretend both are still going
        storage.update_assessment_status(run, status="RUNNING")
    monkeypatch.setattr(queue_route, "queue_state", lambda: ["asm_someone_else", a, b])
    q = c.get("/api/portal/queue").json()
    by = {r["id"]: r for r in q["runs"]}
    assert (by[a]["state"], by[a]["ahead"]) == ("waiting", 1)
    assert (by[b]["state"], by[b]["ahead"]) == ("waiting", 2)
    assert q["others_in_line"] == 1 and "asm_someone_else" not in by, "other people's runs are counted, never shown"
    monkeypatch.setattr(queue_route, "queue_state", lambda: [a])
    by = {r["id"]: r for r in c.get("/api/portal/queue").json()["runs"]}
    assert by[a]["state"] == "model" and by[b]["state"] == "preparing"


def test_queue_needs_sign_in(setup: tuple[TestClient, StorageEngine]) -> None:
    c, _ = setup
    c.post("/api/portal/logout")
    assert c.get("/api/portal/queue").status_code == 401
