"""Sign in with GitHub: the happy paths, and every way the flow must refuse. GitHub itself is faked."""

from __future__ import annotations

import base64
import json
import os
from datetime import timedelta
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient

from pinocchio.core import pipeline as services
from pinocchio.core.storage import StorageEngine
from pinocchio.web import vault
from pinocchio.web.routes import gateway as gateway_route
from pinocchio.web.routes import github_login as gl
from tests.gateway.test_v3_integration import (
    BILLING_BEFORE, MERGE_BASE, PR, _fake_model, add_tarball, shop_pull_request,
)

OCTO = {"id": 583231, "login": "Octocat", "name": "The Octocat", "avatar_url": "https://avatars.example/o.png"}


def _key() -> str:
    return base64.urlsafe_b64encode(os.urandom(32)).decode()


@pytest.fixture
def env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict:
    storage = StorageEngine(db_path=str(tmp_path / "portal.db"))
    storage.initialize()
    monkeypatch.setattr(StorageEngine, "_instance", storage)
    monkeypatch.setenv("PINOCCHIO_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("PINOCCHIO_GITHUB_CLIENT_ID", "Iv1.client")
    monkeypatch.setenv("PINOCCHIO_GITHUB_CLIENT_SECRET", "shh-secret")
    monkeypatch.setenv("PINOCCHIO_SECRET_KEY", _key())
    calls: list[dict] = []
    who = {"user": OCTO}

    def fake_post(url: str, data: dict) -> dict:
        calls.append(data)
        if data.get("grant_type") == "refresh_token":
            return {"access_token": "ghu_refreshed", "expires_in": 28800, "refresh_token": "ghr_new",
                    "refresh_token_expires_in": 15811200}
        return {"access_token": "ghu_token_" + data["code"], "expires_in": 28800, "refresh_token": "ghr_one",
                "refresh_token_expires_in": 15811200}

    monkeypatch.setattr(gl, "http_post", fake_post)
    monkeypatch.setattr(gl, "http_get", lambda path, token: who["user"])
    from pinocchio.web.app import app

    return {"app": app, "storage": storage, "calls": calls, "who": who}


def _start(c: TestClient, mode: str = "login") -> str:
    r = c.get(f"/api/portal/auth/github/start?mode={mode}", follow_redirects=False)
    assert r.status_code == 303
    q = parse_qs(urlparse(r.headers["location"]).query)
    assert r.headers["location"].startswith(gl.AUTHORIZE_URL) and q["client_id"] == ["Iv1.client"]
    assert q["redirect_uri"] == ["http://127.0.0.1:8000" + gl.CALLBACK_PATH]
    return q["state"][0]


def _back(c: TestClient, state: str, code: str = "abc") -> str:
    r = c.get(f"/api/portal/auth/github/callback?code={code}&state={state}", follow_redirects=False)
    assert r.status_code == 303
    return r.headers["location"]


def test_first_sign_in_creates_an_account(env: dict) -> None:
    c = TestClient(env["app"])
    assert c.get("/api/portal/auth/github/config").json() == {"configured": True}
    assert _back(c, _start(c)) == "/#/github/signed-in"
    me = c.get("/api/portal/me").json()
    assert me["username"] == "octocat" and me["name"] == "The Octocat"
    with env["storage"].connection() as conn:
        row = conn.execute("SELECT * FROM portal_github WHERE username = 'octocat'").fetchone()
        assert conn.execute("SELECT pw_hash FROM portal_users WHERE username = 'octocat'").fetchone()[0] == ""
    assert "ghu_token_abc" not in row["token_enc"] and vault.open_sealed(row["token_enc"]) == "ghu_token_abc"
    assert env["calls"][0]["client_secret"] == "shh-secret"
    linked = c.get("/api/portal/auth/github/me").json()
    assert linked["linked"]["login"] == "Octocat" and linked["has_password"] is False
    assert "ghu_" not in json.dumps(linked) and "ghr_" not in json.dumps(linked), "tokens never reach the browser"
    assert c.post("/api/portal/login", json={"username": "octocat", "password": "anything!"}).status_code == 401, \
        "a GitHub-only account has no password"
    events = [e["event"] for e in c.get("/api/portal/activity").json()["events"]]
    assert events == ["sign_in_failed", "signed_in_github", "signed_up"], "stage D #21: sign-ins are recorded"


def test_second_sign_in_reuses_the_account_and_names_do_not_clash(env: dict) -> None:
    c = TestClient(env["app"])
    _back(c, _start(c))
    c2 = TestClient(env["app"])
    _back(c2, _start(c2), code="again")
    assert c2.get("/api/portal/me").json()["username"] == "octocat"
    env["who"]["user"] = {"id": 999, "login": "octocat", "name": None, "avatar_url": ""}  # another person, same name
    c3 = TestClient(env["app"])
    _back(c3, _start(c3))
    assert c3.get("/api/portal/me").json()["username"] == "octocat-2"


def test_state_must_match_and_is_used_once(env: dict) -> None:
    c = TestClient(env["app"])
    state = _start(c)
    assert _back(c, "forged-state") == "/#/github/bad-state"
    other = TestClient(env["app"])  # someone else's browser has no matching cookie
    assert _back(other, state) == "/#/github/bad-state"
    assert other.get("/api/portal/me").status_code == 401
    state = _start(c)
    assert _back(c, state) == "/#/github/signed-in"
    c.cookies.set(gl.STATE_COOKIE, state)
    assert _back(c, state) == "/#/github/bad-state", "a state works only once"


def test_expired_state_is_refused(env: dict) -> None:
    c = TestClient(env["app"])
    state = _start(c)
    old = (gl._now() - timedelta(minutes=gl.STATE_MINUTES + 1)).isoformat()
    with env["storage"].connection() as conn:
        conn.execute("UPDATE portal_oauth_states SET created_at = ?", (old,))
    assert _back(c, state) == "/#/github/bad-state"


def test_refusal_on_github_and_missing_key(env: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    c = TestClient(env["app"])
    state = _start(c)
    r = c.get(f"/api/portal/auth/github/callback?error=access_denied&state={state}", follow_redirects=False)
    assert r.headers["location"] == "/#/github/denied"
    monkeypatch.delenv("PINOCCHIO_SECRET_KEY")
    assert _back(c, _start(c)) == "/#/github/no-key"
    with env["storage"].connection() as conn:
        assert conn.execute("SELECT COUNT(*) FROM portal_github").fetchone()[0] == 0, "nothing stored without a key"


def test_link_to_an_existing_account(env: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    c = TestClient(env["app"])
    assert c.get("/api/portal/auth/github/start?mode=link", follow_redirects=False).status_code == 401
    other = TestClient(env["app"])
    # password accounts from before GitHub sign-in was set up (v4.1 stage D: since then, GitHub only)
    monkeypatch.delenv("PINOCCHIO_GITHUB_CLIENT_SECRET")
    assert c.post("/api/portal/register", json={"username": "anurag", "password": "long enough pw"}).status_code == 201
    assert other.post("/api/portal/register", json={"username": "pankaj", "password": "long enough pw"}).status_code == 201
    monkeypatch.setenv("PINOCCHIO_GITHUB_CLIENT_SECRET", "shh-secret")
    assert _back(c, _start(c, "link")) == "/#/github/linked"
    assert c.get("/api/portal/auth/github/me").json()["linked"]["login"] == "Octocat"
    assert _back(other, _start(other, "link")) == "/#/github/taken", "one GitHub account, one PINOCCHIO account"
    fresh = TestClient(env["app"])
    _back(fresh, _start(fresh))
    assert fresh.get("/api/portal/me").json()["username"] == "anurag", "GitHub sign-in reaches the linked account"
    assert c.delete("/api/portal/auth/github").json() == {"unlinked": True}
    assert c.get("/api/portal/auth/github/me").json()["linked"] is None


def test_github_only_account_cannot_unlink(env: dict) -> None:
    c = TestClient(env["app"])
    _back(c, _start(c))
    assert c.delete("/api/portal/auth/github").status_code == 400


def test_not_configured(env: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("PINOCCHIO_GITHUB_CLIENT_SECRET")
    c = TestClient(env["app"])
    assert c.get("/api/portal/auth/github/config").json() == {"configured": False}
    r = c.get("/api/portal/auth/github/start", follow_redirects=False)
    assert r.headers["location"] == "/#/github/not-configured"


def test_expired_token_is_refreshed(env: dict) -> None:
    c = TestClient(env["app"])
    _back(c, _start(c))
    past = (gl._now() - timedelta(minutes=5)).isoformat()
    with env["storage"].connection() as conn:
        conn.execute("UPDATE portal_github SET token_expires_at = ?", (past,))
    assert gl.user_token(env["storage"], "octocat") == "ghu_refreshed"
    assert gl.user_token(env["storage"], "octocat") == "ghu_refreshed", "stored, so no second refresh"
    assert sum(1 for x in env["calls"] if x.get("grant_type") == "refresh_token") == 1


def test_runs_use_the_persons_own_github_access(env: dict, monkeypatch: pytest.MonkeyPatch) -> None:
    fake = shop_pull_request()
    add_tarball(fake, MERGE_BASE, {"toy/billing.py": BILLING_BEFORE.encode(), "README.md": b"shop\n"})
    seen: list[str | None] = []

    def client():  # noqa: ANN202
        seen.append(gateway_route._AS_USER.get())
        return fake.client()

    monkeypatch.setattr(gateway_route, "make_client", client)
    monkeypatch.setattr(services, "build_model", lambda provider=None: _fake_model())
    monkeypatch.setattr(services, "resolve_provider", lambda explicit=None: "custom")
    c = TestClient(env["app"])
    _back(c, _start(c))
    assert c.post("/api/portal/verify", json={"url": PR, "token_budget": 1000}).status_code == 201
    assert seen and set(seen) == {"ghu_token_abc"}
    assert gateway_route._AS_USER.get() is None, "outside the request, the server token is back"


def test_vault() -> None:
    os.environ["PINOCCHIO_SECRET_KEY"] = _key()
    try:
        sealed = vault.seal("gho_secret")
        assert "gho_secret" not in sealed and vault.open_sealed(sealed) == "gho_secret"
        os.environ["PINOCCHIO_SECRET_KEY"] = _key()
        with pytest.raises(vault.VaultError):
            vault.open_sealed(sealed)
        os.environ["PINOCCHIO_SECRET_KEY"] = "not-a-key"
        assert vault.key_ready()[0] is False
    finally:
        del os.environ["PINOCCHIO_SECRET_KEY"]
