"""v4.1 stage D #21: sign-in activity, handing a project over, and deleting your account and data."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from pinocchio.core import pipeline as services
from pinocchio.core.storage import StorageEngine
from pinocchio.web.app import create_app
from pinocchio.web.routes import gateway as gateway_route
from tests.gateway.test_v3_integration import (
    BILLING_BEFORE, MERGE_BASE, PR, _fake_model, add_tarball, shop_pull_request,
)

PW = "long enough pw"


@pytest.fixture
def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict:
    storage = StorageEngine(db_path=str(tmp_path / "portal.db"))
    storage.initialize()
    monkeypatch.setattr(StorageEngine, "_instance", storage)
    monkeypatch.setenv("PINOCCHIO_DATA_DIR", str(tmp_path / "data"))
    for name in ("PINOCCHIO_GITHUB_CLIENT_ID", "PINOCCHIO_GITHUB_CLIENT_SECRET", "PINOCCHIO_ADMINS"):
        monkeypatch.delenv(name, raising=False)
    fake = shop_pull_request()
    add_tarball(fake, MERGE_BASE, {"toy/billing.py": BILLING_BEFORE.encode(), "README.md": b"shop\n"})
    monkeypatch.setattr(gateway_route, "make_client", fake.client)
    monkeypatch.setattr(services, "build_model", lambda provider=None: _fake_model())
    monkeypatch.setattr(services, "resolve_provider", lambda explicit=None: "custom")
    app = create_app(legacy_api=False)
    people = {}
    for name in ("anurag", "pankaj"):
        c = TestClient(app)
        assert c.post("/api/portal/register", json={"username": name, "password": PW}).status_code == 201
        people[name] = c
    return {"storage": storage, "app": app, **people}


def _events(c: TestClient) -> list[str]:
    return [e["event"] for e in c.get("/api/portal/activity").json()["events"]]


def _run(c: TestClient, project: str | None = None) -> str:
    r = c.post("/api/portal/verify", json={"url": PR, "token_budget": 1000, "project_id": project})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def _delete(c: TestClient, user: str = "anurag", pw: str = PW) -> object:
    return c.request("DELETE", "/api/portal/account", json={"confirm": user, "password": pw})


# --------------------------------------------------------------------------- activity


def test_sign_in_activity_is_recorded_and_private(env: dict) -> None:
    a = env["anurag"]
    a.post("/api/portal/logout")
    assert a.post("/api/portal/login", json={"username": "anurag", "password": "wrong password"}).status_code == 401
    assert a.post("/api/portal/login", json={"username": "anurag", "password": PW}).status_code == 200
    assert a.post("/api/portal/password", json={"current": PW, "new": "a brand new pw"}).status_code == 200
    assert _events(a) == ["password_changed", "signed_in", "sign_in_failed", "signed_out", "signed_up"]
    first = a.get("/api/portal/activity").json()["events"][0]
    assert first["address"] == "testclient" and "testclient" in first["browser"].lower()
    assert _events(env["pankaj"]) == ["signed_up"], "each person sees only their own"


def test_unknown_names_are_not_logged_and_old_entries_expire(env: dict) -> None:
    a, storage = env["anurag"], env["storage"]
    assert a.post("/api/portal/login", json={"username": "nobody-here", "password": "guess guess"}).status_code == 401
    old = (datetime.now(UTC) - timedelta(days=91)).isoformat()
    with storage.connection() as conn:
        assert conn.execute("SELECT COUNT(*) FROM portal_activity WHERE username = 'nobody-here'").fetchone()[0] == 0
        conn.execute("INSERT INTO portal_activity (username, event, at) VALUES ('anurag', 'signed_in', ?)", (old,))
    a.post("/api/portal/logout")  # writing a new line drops the 91-day-old one
    with storage.connection() as conn:
        assert conn.execute("SELECT COUNT(*) FROM portal_activity WHERE at = ?", (old,)).fetchone()[0] == 0


# --------------------------------------------------------------------------- handing a project over


def test_hand_over_a_project(env: dict) -> None:
    a, p = env["anurag"], env["pankaj"]
    pid = a.post("/api/portal/projects", json={"name": "Shop"}).json()["id"]
    url = f"/api/portal/projects/{pid}/owner"
    assert a.post(url, json={"username": "pankaj"}).status_code == 404, "not in the project yet"
    assert a.post(f"/api/portal/projects/{pid}/members", json={"username": "pankaj"}).status_code == 201
    assert p.post(url, json={"username": "pankaj"}).status_code == 403, "only the owner hands over"
    assert a.post(url, json={"username": "anurag"}).status_code == 400
    assert a.post(url, json={"username": "Pankaj"}).json() == {"owner": "pankaj"}
    roles = {m["username"]: m["role"] for m in p.get(f"/api/portal/projects/{pid}").json()["members"]}
    assert roles == {"pankaj": "owner", "anurag": "member"}


# --------------------------------------------------------------------------- deleting your account


def test_delete_needs_your_username_and_password(env: dict) -> None:
    a = env["anurag"]
    assert _delete(a, user="pankaj").status_code == 400
    assert _delete(a, pw="not my password").status_code == 400
    assert a.get("/api/portal/me").status_code == 200, "nothing was deleted"


def test_delete_waits_while_you_own_a_shared_project_or_a_run_is_going(env: dict) -> None:
    a, storage = env["anurag"], env["storage"]
    pid = a.post("/api/portal/projects", json={"name": "Shop"}).json()["id"]
    a.post(f"/api/portal/projects/{pid}/members", json={"username": "pankaj"})
    r = _delete(a)
    assert r.status_code == 409 and "Shop" in r.json()["detail"]
    a.post(f"/api/portal/projects/{pid}/owner", json={"username": "pankaj"})
    run = _run(a)
    storage.update_assessment_status(run, "RUNNING")
    assert _delete(a).status_code == 409, "a run is still going"
    storage.update_assessment_status(run, "COMPLETED", verdict="ACCEPT")
    assert _delete(a).status_code == 200


def test_delete_removes_your_data_and_keeps_shared_project_runs(env: dict) -> None:
    a, p, storage = env["anurag"], env["pankaj"], env["storage"]
    team = p.post("/api/portal/projects", json={"name": "Team"}).json()["id"]      # pankaj's project
    p.post(f"/api/portal/projects/{team}/members", json={"username": "anurag"})
    solo = a.post("/api/portal/projects", json={"name": "Mine"}).json()["id"]       # anurag's, alone
    personal, shared, in_solo = _run(a), _run(a, team), _run(a, solo)
    assert a.put(f"/api/portal/assessments/{shared}/feedback", json={"label": "real_fix"}).status_code == 200

    r = _delete(a)
    assert r.status_code == 200 and r.json() == {"deleted": True, "runs_deleted": 2, "runs_kept_in_projects": 1}
    assert a.get("/api/portal/me").status_code == 401, "signed out everywhere"
    assert a.post("/api/portal/login", json={"username": "anurag", "password": PW}).status_code == 401

    assert storage.get_assessment(personal) is None and storage.get_assessment(in_solo) is None
    kept = p.get(f"/api/portal/assessments/{shared}")
    assert kept.status_code == 200 and kept.json()["started_by"] == "(deleted)", "the team keeps its run"
    assert p.get(f"/api/portal/projects/{solo}").status_code == 404
    with storage.connection() as conn:
        for table in ("portal_users", "portal_sessions", "portal_activity", "portal_feedback", "portal_project_members"):
            assert conn.execute(f"SELECT COUNT(*) FROM {table} WHERE username = 'anurag'").fetchone()[0] == 0, table
        assert conn.execute("SELECT COUNT(*) FROM portal_projects WHERE id = ?", (solo,)).fetchone()[0] == 0
