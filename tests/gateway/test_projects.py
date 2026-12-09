"""Projects: owner / member / viewer, and that nobody outside a project can see into it."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from pinocchio.core import pipeline as services
from pinocchio.core.storage import StorageEngine
from pinocchio.web.routes import gateway as gateway_route
from pinocchio.web.routes.team import shared_labels
from tests.gateway.test_portal import FakeGitHub
from tests.gateway.test_v3_integration import (
    BILLING_BEFORE, MERGE_BASE, PR, _fake_model, add_tarball, shop_pull_request,
)

PEOPLE = ("anurag", "pankaj", "harshita", "outsider")


@pytest.fixture
def people(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, TestClient]:
    """One browser session per person, all on the same server."""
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

    out = {}
    for name in PEOPLE:
        c = TestClient(app)
        assert c.post("/api/portal/register", json={"username": name, "password": "long enough pw"}).status_code == 201
        out[name] = c
    return out


def _team(p: dict[str, TestClient]) -> str:
    """anurag owns it, pankaj is a member, harshita a viewer; outsider is not in it."""
    pid = p["anurag"].post("/api/portal/projects", json={"name": "Shop", "default_budget": 1000}).json()["id"]
    assert p["anurag"].post(f"/api/portal/projects/{pid}/members", json={"username": "Pankaj"}).status_code == 201
    assert p["anurag"].post(f"/api/portal/projects/{pid}/members",
                            json={"username": "harshita", "role": "viewer"}).status_code == 201
    return pid


def _run(c: TestClient, project: str | None = None) -> str:
    r = c.post("/api/portal/verify", json={"url": PR, "token_budget": 1000, "project_id": project})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_create_and_list(people: dict[str, TestClient]) -> None:
    pid = _team(people)
    mine = people["anurag"].get("/api/portal/projects").json()
    assert [(x["id"], x["role"], x["members"]) for x in mine] == [(pid, "owner", 3)]
    assert people["harshita"].get("/api/portal/projects").json()[0]["role"] == "viewer"
    assert people["outsider"].get("/api/portal/projects").json() == []
    assert people["outsider"].get(f"/api/portal/projects/{pid}").status_code == 404, "outsiders cannot tell it exists"
    d = people["pankaj"].get(f"/api/portal/projects/{pid}").json()
    assert [m["role"] for m in d["members"]] == ["owner", "member", "viewer"] and d["default_budget"] == 1000


def test_membership_rules(people: dict[str, TestClient]) -> None:
    pid = _team(people)
    add = f"/api/portal/projects/{pid}/members"
    assert people["anurag"].post(add, json={"username": "nobody"}).status_code == 404
    assert people["anurag"].post(add, json={"username": "pankaj"}).status_code == 409
    assert people["anurag"].post(add, json={"username": "outsider", "role": "owner"}).status_code == 422, "one owner"
    assert people["pankaj"].post(add, json={"username": "outsider"}).status_code == 403, "members cannot add"
    assert people["outsider"].post(add, json={"username": "outsider"}).status_code == 404
    assert people["harshita"].delete(f"{add}/pankaj").status_code == 403, "only the owner removes others"
    assert people["anurag"].patch(f"{add}/anurag", json={"role": "viewer"}).status_code == 400
    assert people["anurag"].delete(f"{add}/anurag").status_code == 400, "the owner cannot leave"
    assert people["pankaj"].delete(f"{add}/pankaj").status_code == 200, "a member can leave"
    assert people["pankaj"].get(f"/api/portal/projects/{pid}").status_code == 404


def test_who_sees_and_labels_a_project_run(people: dict[str, TestClient]) -> None:
    pid = _team(people)
    run = _run(people["anurag"], pid)
    seen = {n: people[n].get(f"/api/portal/assessments/{run}") for n in PEOPLE}
    assert {n: r.status_code for n, r in seen.items()} == {"anurag": 200, "pankaj": 200, "harshita": 200, "outsider": 404}
    assert seen["pankaj"].json()["project"] == {"id": pid, "name": "Shop", "role": "member"}
    assert seen["pankaj"].json()["started_by"] == "anurag"
    assert (seen["pankaj"].json()["can_label"], seen["harshita"].json()["can_label"]) == (True, False)
    fb = f"/api/portal/assessments/{run}/feedback"
    assert people["pankaj"].put(fb, json={"label": "not_real_fix"}).status_code == 200
    assert people["harshita"].put(fb, json={"label": "real_fix"}).status_code == 403, "viewers only read"
    assert people["outsider"].put(fb, json={"label": "real_fix"}).status_code == 404
    people["anurag"].put(fb, json={"label": "real_fix"})
    labels = people["harshita"].get(f"/api/portal/projects/{pid}").json()["labels"]
    assert (labels["labelled"], labels["people"], labels["disagreements"]) == (2, 2, 1)
    assert people["pankaj"].get("/api/portal/feedback/summary").json()["labelled"] == 1, \
        "your labels on a teammate's run count in your own summary"


def test_who_can_start_a_run_in_a_project(people: dict[str, TestClient]) -> None:
    pid = _team(people)
    _run(people["pankaj"], pid)
    body = {"url": PR, "token_budget": 1000, "project_id": pid}
    assert people["harshita"].post("/api/portal/verify", json=body).status_code == 403
    assert people["outsider"].post("/api/portal/verify", json=body).status_code == 404
    people["anurag"].patch(f"/api/portal/projects/{pid}/members/harshita", json={"role": "member"})
    assert people["harshita"].post("/api/portal/verify", json=body).status_code == 201, "promoted to member"


def test_private_runs_stay_private(people: dict[str, TestClient]) -> None:
    pid = _team(people)
    private = _run(people["anurag"])
    shared = _run(people["anurag"], pid)
    assert people["pankaj"].get(f"/api/portal/assessments/{private}").status_code == 404
    mine = people["pankaj"].get("/api/portal/assessments/search").json()
    assert mine["total"] == 0, "History shows only runs you started"
    proj = people["pankaj"].get("/api/portal/assessments/search", params={"project": pid}).json()
    assert [r["id"] for r in proj["rows"]] == [shared] and proj["rows"][0]["started_by"] == "anurag"
    assert people["outsider"].get("/api/portal/assessments/search", params={"project": pid}).status_code == 404


def test_deleting_a_project(people: dict[str, TestClient]) -> None:
    pid = _team(people)
    run = _run(people["anurag"], pid)
    assert people["pankaj"].delete(f"/api/portal/projects/{pid}").status_code == 403
    assert people["anurag"].delete(f"/api/portal/projects/{pid}").status_code == 200
    assert people["pankaj"].get(f"/api/portal/assessments/{run}").status_code == 404, "no longer shared"
    assert people["anurag"].get(f"/api/portal/assessments/{run}").status_code == 200, "stays with whoever started it"
    assert people["anurag"].get("/api/portal/projects").json() == []


def test_settings_are_owner_only(people: dict[str, TestClient]) -> None:
    pid = _team(people)
    url = f"/api/portal/projects/{pid}"
    assert people["pankaj"].patch(url, json={"name": "Mine now"}).status_code == 403
    assert people["anurag"].patch(url, json={"default_budget": 1234}).status_code == 422
    r = people["anurag"].patch(url, json={"name": "Shop team", "default_budget": 2000})
    assert r.status_code == 200 and (r.json()["name"], r.json()["default_budget"]) == ("Shop team", 2000)
    assert people["anurag"].post("/api/portal/projects", json={"name": "x", "default_budget": 7}).status_code == 422


def test_project_repositories(people: dict[str, TestClient], monkeypatch: pytest.MonkeyPatch) -> None:
    pid = _team(people)
    monkeypatch.setattr(gateway_route, "make_client", lambda: FakeGitHub())
    repos = f"/api/portal/projects/{pid}/repos"
    assert people["harshita"].post(repos, json={"url": "shop/toy"}).status_code == 403
    r = people["pankaj"].post(repos, json={"url": "shop/toy"})
    assert r.status_code == 201
    repo_id = r.json()["id"]
    assert people["anurag"].get(f"/api/portal/projects/{pid}").json()["repos"][0]["full_name"] == "shop/toy"
    pulls = people["harshita"].get(f"{repos}/{repo_id}/pulls?state=all").json()
    assert pulls["pulls"][0]["number"] == 7 and pulls["role"] == "viewer"
    assert (pulls["project_name"], pulls["default_budget"]) == ("Shop", 1000), "the repository page shows both"
    assert people["outsider"].get(f"{repos}/{repo_id}/pulls").status_code == 404
    assert people["pankaj"].delete(f"{repos}/{repo_id}").status_code == 403
    assert people["anurag"].delete(f"{repos}/{repo_id}").status_code == 200


def test_shared_labels_counting() -> None:
    answers = [
        {"assessment_id": "a", "username": "x", "label": "real_fix", "verdict": "ACCEPT"},
        {"assessment_id": "a", "username": "y", "label": "not_real_fix", "verdict": "ACCEPT"},
        {"assessment_id": "b", "username": "x", "label": "unsure", "verdict": "REJECT"},
    ]
    s = shared_labels(answers)
    assert (s["labelled"], s["runs_labelled"], s["people"], s["disagreements"], s["decided"], s["right"]) == (3, 2, 2, 1, 2, 1)
