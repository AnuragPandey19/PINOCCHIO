"""History search runs on the server: no 200-run cap, filters by verdict, status, label and repository."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from pinocchio.core import pipeline as services
from pinocchio.core.storage import StorageEngine
from pinocchio.web.routes import gateway as gateway_route
from pinocchio.web.routes.portal import _repo_of
from tests.gateway.test_v3_integration import (
    BILLING_BEFORE, MERGE_BASE, PR, _fake_model, add_tarball, shop_pull_request,
)


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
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
    return c


def _run(c: TestClient) -> str:
    return c.post("/api/portal/verify", json={"url": PR, "token_budget": 1000}).json()["id"]


def _search(c: TestClient, **params: str) -> dict:
    r = c.get("/api/portal/assessments/search", params=params)
    assert r.status_code == 200, r.text  # not taken for a run whose id is "search"
    return r.json()


def test_filters_and_paging(client: TestClient) -> None:
    first, second = _run(client), _run(client)
    client.put(f"/api/portal/assessments/{first}/feedback", json={"label": "real_fix"})
    everything = _search(client)
    assert everything["total"] == 2 and [r["id"] for r in everything["rows"]] == [second, first]  # newest first
    assert everything["repos"] == [_repo_of(PR)]
    assert {"decision_rule", "rule_score"} <= set(everything["rows"][0]), "lists show the score the rule used"
    assert {"decision_rule", "rule_score"} <= set(client.get("/api/portal/assessments").json()[0])
    assert [r["id"] for r in _search(client, label="unlabelled")["rows"]] == [second]
    assert [r["id"] for r in _search(client, label="real_fix")["rows"]] == [first]
    assert _search(client, label="labelled")["rows"][0]["label"] == "real_fix"
    page2 = _search(client, limit="1", offset="1")
    assert page2["total"] == 2 and [r["id"] for r in page2["rows"]] == [first]
    assert _search(client, status="COMPLETED")["total"] == 2 and _search(client, status="FAILED")["total"] == 0
    verdict = everything["rows"][0]["verdict"]
    assert _search(client, verdict=verdict)["total"] == 2
    assert _search(client, repo=_repo_of(PR))["total"] == 2 and _search(client, repo="someone/else")["total"] == 0


def test_text_search_matches_literally(client: TestClient) -> None:
    _run(client)
    part = _repo_of(PR).split("/")[1]
    assert _search(client, q=part.upper())["total"] == 1, "case does not matter"
    row = _search(client)["rows"][0]
    has = lambda ch: int(ch in (row["title"] + row["url"]))  # noqa: E731
    assert _search(client, q="%")["total"] == has("%"), "a typed % matches a percent sign, not everything"
    assert _search(client, q="_")["total"] == has("_"), "a typed _ matches an underscore, not any character"
    assert _search(client, q="zz%zz")["total"] == 0


def test_other_users_see_nothing(client: TestClient) -> None:
    _run(client)
    client.post("/api/portal/logout")
    assert client.post("/api/portal/register", json={"username": "pankaj", "password": "yet another one"}).status_code == 201
    assert _search(client) == {"total": 0, "rows": [], "offset": 0, "limit": 50, "repos": []}


def test_limits_are_enforced(client: TestClient) -> None:
    assert client.get("/api/portal/assessments/search", params={"limit": "500"}).status_code == 422


def test_repo_of() -> None:
    assert _repo_of("https://github.com/apache/commons-lang/pull/1919") == "apache/commons-lang"
    assert _repo_of("https://github.com/a/b/commit/abc") == "a/b"
