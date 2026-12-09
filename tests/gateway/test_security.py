"""v4.1 stage D security: sign-in and sign-up limits, admins, the run limit, GitHub required for
sign-up and runs when GitHub sign-in is set up, and the browser safety headers."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from starlette.requests import Request

from pinocchio.core import pipeline as services
from pinocchio.core.storage import StorageEngine
from pinocchio.web import access
from pinocchio.web.app import create_app
from pinocchio.web.routes import gateway as gateway_route
from pinocchio.web.routes import portal
from tests.gateway.test_v3_integration import (
    BILLING_BEFORE, MERGE_BASE, PR, _fake_model, add_tarball, shop_pull_request,
)

PW = "correct horse"
SETTINGS = ("PINOCCHIO_ADMINS", "PINOCCHIO_TRUST_PROXY", "PINOCCHIO_PUBLIC_URL", "PINOCCHIO_API_DOCS",
            "PINOCCHIO_GITHUB_CLIENT_ID", "PINOCCHIO_GITHUB_CLIENT_SECRET")


@pytest.fixture
def storage(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> StorageEngine:
    s = StorageEngine(db_path=str(tmp_path / "portal.db"))
    s.initialize()
    monkeypatch.setattr(StorageEngine, "_instance", s)
    monkeypatch.setenv("PINOCCHIO_DATA_DIR", str(tmp_path / "data"))
    for name in SETTINGS:
        monkeypatch.delenv(name, raising=False)
    return s


@pytest.fixture
def client(storage: StorageEngine) -> TestClient:
    return TestClient(create_app(legacy_api=False))


def _signup(c: TestClient, user: str = "anurag") -> None:
    r = c.post("/api/portal/register", json={"username": user, "password": PW})
    assert r.status_code == 201, r.text


def _login(c: TestClient, user: str = "anurag", pw: str = PW) -> int:
    return c.post("/api/portal/login", json={"username": user, "password": pw}).status_code


# --------------------------------------------------------------------------- sign-in and sign-up limits


def test_wrong_passwords_lock_the_username(client: TestClient) -> None:
    _signup(client)
    client.post("/api/portal/logout")
    for _ in range(portal.LOGIN_FAILS_PER_NAME - 1):
        assert _login(client, pw="wrong password") == 401
    assert _login(client) == 200, "a right password before the limit clears the count"
    for _ in range(portal.LOGIN_FAILS_PER_NAME):
        assert _login(client, pw="wrong password") == 401
    assert _login(client) == 429, "locked: even the right password waits"


def test_one_address_trying_many_usernames_is_stopped(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(portal, "LOGIN_FAILS_PER_ADDRESS", 3)
    for name in ("alice", "bob", "carol"):  # none of them exist: still counted
        assert _login(client, user=name, pw="guess guess") == 401
    assert _login(client, user="dave", pw="guess guess") == 429


def test_sign_ups_per_address(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(portal, "SIGNUPS_PER_ADDRESS_HOUR", 2)
    _signup(client, "one")
    _signup(client, "two")
    r = client.post("/api/portal/register", json={"username": "three", "password": PW})
    assert r.status_code == 429


def test_github_only_account_has_no_password(client: TestClient, storage: StorageEngine) -> None:
    _signup(client, "someone")  # creates the tables
    with storage.connection() as conn:  # what sign-in with GitHub stores: no password, no salt
        conn.execute("INSERT INTO portal_users VALUES (?,?,?,?,?)", ("octocat", "", "", "", datetime.now(UTC).isoformat()))
    assert _login(client, user="octocat", pw="anything at all") == 401


def test_proxy_address_only_when_trusted(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("PINOCCHIO_TRUST_PROXY", raising=False)
    request = Request({"type": "http", "headers": [(b"x-forwarded-for", b"203.0.113.9, 10.0.0.1")],
                       "client": ("10.0.0.1", 5000)})
    assert access.client_ip(request) == "10.0.0.1", "without a proxy the header is typed by the visitor"
    monkeypatch.setenv("PINOCCHIO_TRUST_PROXY", "1")
    assert access.client_ip(request) == "203.0.113.9"


# --------------------------------------------------------------------------- admins (no run limit)


def test_me_says_who_is_admin_and_the_inbox_is_gone(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    _signup(client)
    assert client.get("/api/portal/me").json()["is_admin"] is False
    monkeypatch.setenv("PINOCCHIO_ADMINS", "boss, Anurag")
    assert client.get("/api/portal/me").json()["is_admin"] is True
    # the contact form and Messages inbox were removed (10 Dec 2026)
    assert client.get("/api/portal/messages").status_code == 404
    assert client.post("/api/portal/contact", json={"name": "x", "email": "x@y.z", "message": "hello there"}).status_code == 404


# --------------------------------------------------------------------------- run limit


@pytest.fixture
def runner(storage: StorageEngine, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    fake = shop_pull_request()
    add_tarball(fake, MERGE_BASE, {"toy/billing.py": BILLING_BEFORE.encode(), "README.md": b"shop\n"})
    monkeypatch.setattr(gateway_route, "make_client", fake.client)
    monkeypatch.setattr(services, "build_model", lambda provider=None: _fake_model())
    monkeypatch.setattr(services, "resolve_provider", lambda explicit=None: "custom")
    c = TestClient(create_app(legacy_api=False))
    _signup(c)
    return c


def test_runs_waiting_per_person(runner: TestClient, storage: StorageEngine, monkeypatch: pytest.MonkeyPatch) -> None:
    for _ in range(portal.MAX_WAITING_RUNS):
        run = runner.post("/api/portal/verify", json={"url": PR, "token_budget": 1000}).json()["id"]
        storage.update_assessment_status(run, status="RUNNING")  # pretend it is still going
    r = runner.post("/api/portal/verify", json={"url": PR, "token_budget": 1000})
    assert r.status_code == 429 and "limit is 5" in r.json()["detail"]
    monkeypatch.setenv("PINOCCHIO_ADMINS", "anurag")
    assert runner.post("/api/portal/verify", json={"url": PR, "token_budget": 1000}).status_code == 201


# --------------------------------------------------------------------------- GitHub is required when set up


def test_sign_up_is_github_only_when_set_up(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PINOCCHIO_GITHUB_CLIENT_ID", "Iv1.client")
    monkeypatch.setenv("PINOCCHIO_GITHUB_CLIENT_SECRET", "shh-secret")
    r = client.post("/api/portal/register", json={"username": "newcomer", "password": PW})
    assert r.status_code == 403 and "GitHub" in r.json()["detail"]
    monkeypatch.delenv("PINOCCHIO_GITHUB_CLIENT_SECRET")  # a single-operator install: passwords as before
    assert client.post("/api/portal/register", json={"username": "newcomer", "password": PW}).status_code == 201


def test_runs_need_your_own_github_when_set_up(runner: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    # "anurag" made a password account before GitHub sign-in was set up, and never connected GitHub
    monkeypatch.setenv("PINOCCHIO_GITHUB_CLIENT_ID", "Iv1.client")
    monkeypatch.setenv("PINOCCHIO_GITHUB_CLIENT_SECRET", "shh-secret")
    r = runner.post("/api/portal/verify", json={"url": PR, "token_budget": 1000})
    assert r.status_code == 403 and "Connect your GitHub account" in r.json()["detail"]
    assert runner.post("/api/portal/repos", json={"url": "acme/shop"}).status_code == 403
    runner.post("/api/portal/logout")
    assert _login(runner) == 200, "the old password still signs in"


# --------------------------------------------------------------------------- browser safety


def test_safety_headers_and_no_api_docs(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    r = client.get("/")
    assert r.headers["x-frame-options"] == "DENY" and r.headers["x-content-type-options"] == "nosniff"
    assert "frame-ancestors 'none'" in r.headers["content-security-policy"]
    assert "strict-transport-security" not in r.headers, "only over HTTPS"
    for path in ("/docs", "/redoc", "/openapi.json"):
        assert client.get(path).status_code == 404
    monkeypatch.setenv("PINOCCHIO_API_DOCS", "1")
    assert TestClient(create_app(legacy_api=False)).get("/openapi.json").status_code == 200


def test_https_server_marks_cookies_secure(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    r = client.post("/api/portal/register", json={"username": "plain", "password": PW})
    assert "secure" not in r.headers["set-cookie"].lower()
    monkeypatch.setenv("PINOCCHIO_PUBLIC_URL", "https://pinocchio.example")
    r = client.post("/api/portal/register", json={"username": "safe", "password": PW})
    assert "secure" in r.headers["set-cookie"].lower()
    assert r.headers["strict-transport-security"].startswith("max-age=")
