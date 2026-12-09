"""Portal (v3): sign-in, per-user runs, connected repositories, and PR link -> verdict page."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from pinocchio.core import pipeline as services
from pinocchio.web.routes import gateway as gateway_route
from pinocchio.core.storage import StorageEngine

from tests.gateway.test_v3_integration import (  # the same fake GitHub PR the end-to-end test uses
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
    r = c.post("/api/portal/register", json={"username": user, "password": pw, "name": "Anurag Pandey"})
    assert r.status_code == 201, r.text


class TestAuth:
    def test_site_is_served_at_root(self, client: TestClient) -> None:
        r = client.get("/")
        assert r.status_code == 200 and "PINOCCHIO" in r.text and "Verify a pull request" in r.text
        for page in ("#/about", "#/contact", "#/dashboard", "#/settings"):  # hash routes live in the one page
            assert page.split("/")[1] in r.text

    def test_old_portal_link_redirects(self, client: TestClient) -> None:
        r = client.get("/portal", follow_redirects=False)
        assert r.status_code == 307 and r.headers["location"] == "/#/dashboard"

    def test_api_needs_sign_in(self, client: TestClient) -> None:
        assert client.get("/api/portal/me").status_code == 401
        assert client.post("/api/portal/verify", json={"url": PR}).status_code == 401
        assert client.get("/api/portal/repos").status_code == 401

    def test_register_login_logout(self, client: TestClient) -> None:
        _signup(client)
        assert client.get("/api/portal/me").json()["username"] == "anurag"
        client.post("/api/portal/logout")
        assert client.get("/api/portal/me").status_code == 401
        assert client.post("/api/portal/login", json={"username": "anurag", "password": "wrong password"}).status_code == 401
        assert client.post("/api/portal/login", json={"username": "Anurag", "password": "correct horse"}).status_code == 200
        assert client.get("/api/portal/me").status_code == 200

    def test_password_is_hashed_and_token_not_stored(self, client: TestClient) -> None:
        _signup(client)
        with StorageEngine.get_instance().connection() as conn:
            row = conn.execute("SELECT pw_hash FROM portal_users").fetchone()
            tokens = [r["token_hash"] for r in conn.execute("SELECT token_hash FROM portal_sessions")]
        assert "correct horse" not in row["pw_hash"] and len(row["pw_hash"]) == 64
        assert client.cookies.get("pinocchio_session") not in tokens

    def test_duplicate_and_bad_usernames(self, client: TestClient) -> None:
        _signup(client)
        assert client.post("/api/portal/register", json={"username": "anurag", "password": "x" * 8}).status_code == 409
        assert client.post("/api/portal/register", json={"username": "bad name!", "password": "x" * 8}).status_code == 400
        assert client.post("/api/portal/register", json={"username": "ok_name", "password": "short"}).status_code == 422

    def test_email_works_as_username(self, client: TestClient) -> None:
        _signup(client, "AnuragPandeyGCT@gmail.com", "long enough")
        assert client.get("/api/portal/me").json()["username"] == "anuragpandeygct@gmail.com"
        client.post("/api/portal/logout")
        r = client.post("/api/portal/login", json={"username": "anuragpandeygct@gmail.com", "password": "long enough"})
        assert r.status_code == 200


class FakeGitHub:
    def __init__(self) -> None:
        self.calls: list[str] = []

    def get_json(self, path: str, params: dict[str, Any] | None = None) -> Any:
        self.calls.append(path)
        if path == "/repos/shop/toy":
            return {"full_name": "shop/toy", "description": "A toy shop", "html_url": "https://github.com/shop/toy",
                    "language": "Python", "stargazers_count": 3, "default_branch": "main", "private": False}
        if path == "/repos/shop/toy/pulls":
            return [{"number": 7, "title": "Fix rounding", "html_url": PR, "user": {"login": "dev"}, "state": "closed",
                     "merged_at": "2026-01-01T00:00:00Z", "updated_at": "2026-01-02T00:00:00Z",
                     "base": {"ref": "main"}, "head": {"ref": "fix"}, "draft": False}]
        from pinocchio.core.errors import GitHubNotFound
        raise GitHubNotFound(path, authenticated=True)

    def close(self) -> None:
        pass


class TestRepositories:
    def test_connect_list_pulls_disconnect(self, client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
        fake = FakeGitHub()
        monkeypatch.setattr(gateway_route, "make_client", lambda: fake)
        _signup(client)
        r = client.post("/api/portal/repos", json={"url": "https://github.com/shop/toy"})
        assert r.status_code == 201, r.text
        repo_id = r.json()["id"]
        assert [x["full_name"] for x in client.get("/api/portal/repos").json()] == ["shop/toy"]
        pulls = client.get(f"/api/portal/repos/{repo_id}/pulls?state=all").json()["pulls"]
        assert pulls[0]["number"] == 7 and pulls[0]["state"] == "merged" and pulls[0]["last_run"] is None
        assert client.delete(f"/api/portal/repos/{repo_id}").status_code == 200
        assert client.get("/api/portal/repos").json() == []

    def test_unknown_repo_is_404_and_bad_link_400(self, client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(gateway_route, "make_client", lambda: FakeGitHub())
        _signup(client)
        assert client.post("/api/portal/repos", json={"url": "shop/nothing"}).status_code == 404
        assert client.post("/api/portal/repos", json={"url": "not a link at all"}).status_code == 400

    def test_other_users_cannot_see_my_repo(self, client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(gateway_route, "make_client", lambda: FakeGitHub())
        _signup(client)
        repo_id = client.post("/api/portal/repos", json={"url": "shop/toy"}).json()["id"]
        client.post("/api/portal/logout")
        _signup(client, "harshita", "another password")
        assert client.get(f"/api/portal/repos/{repo_id}/pulls").status_code == 404


class TestVerify:
    def test_pr_link_to_verdict_page(self, client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
        fake = shop_pull_request()
        add_tarball(fake, MERGE_BASE, {"toy/billing.py": BILLING_BEFORE.encode(), "README.md": b"shop\n"})
        monkeypatch.setattr(gateway_route, "make_client", fake.client)
        monkeypatch.setattr(services, "build_model", lambda provider=None: _fake_model())
        monkeypatch.setattr(services, "resolve_provider", lambda explicit=None: "custom")
        _signup(client)
        r = client.post("/api/portal/verify", json={"url": PR, "token_budget": 1000})
        assert r.status_code == 201, r.text
        asm_id = r.json()["id"]  # TestClient runs the background pipeline before returning
        d = client.get(f"/api/portal/assessments/{asm_id}").json()
        assert d["status"] == "COMPLETED", d.get("error_message")
        assert d["verdict"] in {"ACCEPT", "REJECT", "ABSTAIN"}
        assert len(d["jury"]) == 5 and d["tokens"]["budget"] == 1000
        assert d["llm"]["model"] == "own-model-v1" and d["llm"]["total_tokens"] == 1700
        assert len(d["stages"]) == 8 and d["context"]["ci_status"] == "FAIL"
        assert [x["id"] for x in client.get("/api/portal/assessments").json()] == [asm_id]
        st = client.get("/api/portal/stats").json()
        assert st["runs"] == 1 and st["completed"] == 1 and sum(st["verdicts"].values()) == 1
        assert st["raw_tokens"] >= st["retained_tokens"] > 0
        client.post("/api/portal/logout")
        _signup(client, "pankaj", "yet another one")
        assert client.get(f"/api/portal/assessments/{asm_id}").status_code == 404
        assert client.get("/api/portal/assessments").json() == []

    def test_run_page_shows_the_evidence(self, client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
        """v4 evidence viewer: each kept piece with its code, what the budget left out, how it was ranked."""
        fake = shop_pull_request()
        add_tarball(fake, MERGE_BASE, {"toy/billing.py": BILLING_BEFORE.encode(), "README.md": b"shop\n"})
        monkeypatch.setattr(gateway_route, "make_client", fake.client)
        monkeypatch.setattr(services, "build_model", lambda provider=None: _fake_model())
        monkeypatch.setattr(services, "resolve_provider", lambda explicit=None: "custom")
        _signup(client)
        asm_id = client.post("/api/portal/verify", json={"url": PR, "token_budget": 1000}).json()["id"]
        d = client.get(f"/api/portal/assessments/{asm_id}").json()
        assert d["status"] == "COMPLETED", d.get("error_message")
        ev = d["evidence"]
        assert ev, "the kept evidence is listed"
        assert {"chunk_id", "file_path", "start_line", "end_line", "category", "score", "tokens",
                "content", "is_protected"} <= set(ev[0])
        protected = [e["is_protected"] for e in ev]
        assert protected == sorted(protected, reverse=True), "the change and its tests come first"
        assert any(e["file_path"].endswith("billing.py") and e["is_protected"] and e["content"] for e in ev)
        cut = d["evidence_cut"]
        assert set(cut) == {"count", "tokens", "shown"} and len(cut["shown"]) <= min(cut["count"], 30)
        kept = {(e["file_path"], e["start_line"]) for e in ev}
        assert not kept & {(x["file_path"], x["start_line"]) for x in cut["shown"]}, "nothing is both kept and cut"
        assert d["retrieval"]["mode"] == "bm25"  # set for the whole test suite in conftest
        assert isinstance(d["budget_note"], str)
        from pinocchio.version import APPLICATION_VERSION

        assert d["app_version"] == APPLICATION_VERSION  # printed on the report page
        used = [r for r in d["rules_compared"] if r["rule"] == d["decision"]["rule"]]
        assert len(used) == 1 and used[0]["verdict"] == d["verdict"], "the rule used gives the run's own verdict"
        if d["jury_context"] == "patch":  # the default: grounding has no evidence, the patch check is shown
            pc = d["patch_check"]
            assert pc["claims"] == pc["found"] + pc["not_found"] + pc["general"]

    def test_budget_is_capped_for_the_model_context(self, client: TestClient) -> None:
        _signup(client)
        assert client.post("/api/portal/verify", json={"url": PR, "token_budget": 4000}).status_code == 422


class TestAccount:
    def test_profile_and_password_change(self, client: TestClient) -> None:
        _signup(client)
        assert client.post("/api/portal/profile", json={"name": "Anurag P"}).json()["name"] == "Anurag P"
        assert client.get("/api/portal/me").json()["name"] == "Anurag P"
        bad = client.post("/api/portal/password", json={"current": "wrong one", "new": "brand new pass"})
        assert bad.status_code == 400
        assert client.post("/api/portal/password", json={"current": "correct horse", "new": "short"}).status_code == 422
        old_cookie = client.cookies.get("pinocchio_session")
        assert client.post("/api/portal/password", json={"current": "correct horse", "new": "brand new pass"}).status_code == 200
        assert client.get("/api/portal/me").status_code == 200  # this browser got a fresh session
        other = TestClient(client.app)
        other.cookies.set("pinocchio_session", old_cookie)
        assert other.get("/api/portal/me").status_code == 401  # older sessions ended
        client.post("/api/portal/logout")
        assert client.post("/api/portal/login", json={"username": "anurag", "password": "correct horse"}).status_code == 401
        assert client.post("/api/portal/login", json={"username": "anurag", "password": "brand new pass"}).status_code == 200

    def test_stats_for_a_new_user(self, client: TestClient) -> None:
        assert client.get("/api/portal/stats").status_code == 401
        _signup(client)
        s = client.get("/api/portal/stats").json()
        assert s["runs"] == 0 and s["repos"] == 0 and s["verdicts"] == {"ACCEPT": 0, "REJECT": 0, "ABSTAIN": 0}
        assert s["token_reduction_pct"] is None


class TestContact:
    MSG = {"name": "Visitor", "email": "visitor@example.com", "subject": "Hello", "message": "Does it work on Go code?"}

    def test_public_form_and_inbox(self, client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
        assert client.post("/api/portal/contact", json=self.MSG).status_code == 201  # no sign-in needed
        assert client.get("/api/portal/messages").status_code == 401                 # but reading needs one
        _signup(client)
        assert client.get("/api/portal/messages").status_code == 403  # v4.1 stage D: and an admin
        monkeypatch.setenv("PINOCCHIO_ADMINS", "someone, Anurag")
        inbox = client.get("/api/portal/messages").json()
        assert len(inbox) == 1 and inbox[0]["email"] == "visitor@example.com" and inbox[0]["read"] == 0
        assert client.post(f"/api/portal/messages/{inbox[0]['id']}/read").status_code == 200
        assert client.get("/api/portal/messages").json()[0]["read"] == 1
        assert client.post("/api/portal/messages/999/read").status_code == 404

    def test_validation_and_rate_limit(self, client: TestClient) -> None:
        assert client.post("/api/portal/contact", json={**self.MSG, "email": "not-an-email"}).status_code == 400
        assert client.post("/api/portal/contact", json={**self.MSG, "message": "short"}).status_code == 422
        for _ in range(5):
            assert client.post("/api/portal/contact", json=self.MSG).status_code == 201
        assert client.post("/api/portal/contact", json=self.MSG).status_code == 429
