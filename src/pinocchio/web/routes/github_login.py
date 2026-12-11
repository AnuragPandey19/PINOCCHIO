"""Sign in with GitHub (and link GitHub to an existing account). v4.1 stage C.

    GET    /api/portal/auth/github/config     public: is GitHub sign-in set up on this server?
    GET    /api/portal/auth/github/start      ?mode=login (signed out) or ?mode=link (signed in) -> GitHub
    GET    /api/portal/auth/github/callback   GitHub sends the browser back here
    GET    /api/portal/auth/github/me         signed in: which GitHub account is linked (never the token)
    DELETE /api/portal/auth/github            signed in: unlink and forget the token

How it works, in plain words:
1. "Continue with GitHub" sends the browser to GitHub with a random `state` value. The value is
   kept twice: hashed in the database (10 minutes, used once) and in a short-lived cookie.
2. The person agrees on GitHub; GitHub sends the browser back with a one-time `code` and the state.
3. Both copies of the state must match, so nobody can slip their own GitHub account into someone
   else's browser. The code is exchanged (server to GitHub, with the client secret) for a token.
4. The token is stored encrypted (web/vault.py), never sent to the browser. Runs, repositories and
   pull-request lists then use the person's own GitHub access (gateway.github_as).

The app is a GitHub App with expiring user tokens (8 hours; refreshed with a refresh token).
Settings, in .env: PINOCCHIO_GITHUB_CLIENT_ID, PINOCCHIO_GITHUB_CLIENT_SECRET, PINOCCHIO_SECRET_KEY,
and PINOCCHIO_PUBLIC_URL (default http://127.0.0.1:8000; GitHub's callback URL must match it).
"""

from __future__ import annotations

import hashlib
import os
import re
import secrets
from contextlib import contextmanager
from datetime import datetime, timedelta
from typing import Any, Callable, Iterator
from urllib.parse import urlencode

from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, status
from fastapi.responses import RedirectResponse

from pinocchio.core.storage import StorageEngine
from pinocchio.web import access, vault
from pinocchio.web.routes import gateway as gateway_route
from pinocchio.web.routes.portal import (
    USERNAME, _ensure_tables, _now, _start_session, current_user, get_storage,
)

router = APIRouter(prefix="/portal/auth/github", tags=["GitHub sign-in"])

AUTHORIZE_URL = "https://github.com/login/oauth/authorize"
TOKEN_URL = "https://github.com/login/oauth/access_token"
API = "https://api.github.com"
STATE_COOKIE = "pinocchio_oauth_state"
STATE_MINUTES = 10
CALLBACK_PATH = "/api/portal/auth/github/callback"

PostFn = Callable[[str, dict[str, str]], dict[str, Any]]
GetFn = Callable[[str, str], dict[str, Any]]


def _post(url: str, data: dict[str, str]) -> dict[str, Any]:
    import httpx

    r = httpx.post(url, data=data, headers={"Accept": "application/json"}, timeout=15)
    return r.json() if r.headers.get("content-type", "").startswith("application/json") else {"error": f"HTTP {r.status_code}"}


def _get(path: str, token: str) -> dict[str, Any]:
    import httpx

    r = httpx.get(API + path, headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"},
                  timeout=15)
    r.raise_for_status()
    return r.json()


# These two are module-level so tests can replace them with fakes.
http_post: PostFn = _post
http_get: GetFn = _get


def settings() -> dict[str, str]:
    from pinocchio.core.pipeline import _load_env_file

    _load_env_file()
    return {
        "client_id": os.environ.get("PINOCCHIO_GITHUB_CLIENT_ID", "").strip(),
        "client_secret": os.environ.get("PINOCCHIO_GITHUB_CLIENT_SECRET", "").strip(),
        "public_url": (os.environ.get("PINOCCHIO_PUBLIC_URL", "").strip() or "http://127.0.0.1:8000").rstrip("/"),
    }


def configured() -> bool:
    s = settings()
    return bool(s["client_id"] and s["client_secret"])


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def _done(result: str) -> RedirectResponse:
    """Back to the website, which shows a message for `result` (see site.html, viewGithubResult)."""
    resp = RedirectResponse(f"/#/github/{result}", status_code=status.HTTP_303_SEE_OTHER)
    resp.delete_cookie(STATE_COOKIE, path="/")
    return resp


@router.get("/config")
def github_config() -> dict[str, Any]:
    return {"configured": configured()}


@router.get("/start")
def github_start(mode: str = "login", pinocchio_session: str | None = Cookie(default=None),
                 storage: StorageEngine = Depends(get_storage)) -> RedirectResponse:
    if mode not in ("login", "link"):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "mode must be login or link")
    if not configured():
        return _done("not-configured")
    username = None
    if mode == "link":
        username = current_user(pinocchio_session, storage)["username"]  # 401 if signed out
    _ensure_tables(storage)
    state = secrets.token_urlsafe(24)
    with storage.connection() as conn:
        old = (_now() - timedelta(minutes=STATE_MINUTES)).isoformat()
        conn.execute("DELETE FROM portal_oauth_states WHERE created_at < ?", (old,))
        conn.execute("INSERT INTO portal_oauth_states VALUES (?, ?, ?, ?)", (_hash(state), mode, username, _now().isoformat()))
    s = settings()
    url = AUTHORIZE_URL + "?" + urlencode({"client_id": s["client_id"], "redirect_uri": s["public_url"] + CALLBACK_PATH,
                                            "state": state, "allow_signup": "true"})
    resp = RedirectResponse(url, status_code=status.HTTP_303_SEE_OTHER)
    resp.set_cookie(STATE_COOKIE, state, httponly=True, samesite="lax", max_age=STATE_MINUTES * 60, path="/",
                    secure=access.cookie_secure())
    return resp


def _expires(seconds: Any) -> str | None:
    return (_now() + timedelta(seconds=int(seconds))).isoformat() if seconds else None


def _store_tokens(conn: Any, username: str, gh: dict[str, Any], tok: dict[str, Any]) -> None:
    conn.execute(
        "INSERT INTO portal_github VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT(username) DO UPDATE SET "
        "github_id = excluded.github_id, login = excluded.login, name = excluded.name, avatar_url = excluded.avatar_url, "
        "token_enc = excluded.token_enc, token_expires_at = excluded.token_expires_at, refresh_enc = excluded.refresh_enc, "
        "refresh_expires_at = excluded.refresh_expires_at",
        (username, int(gh["id"]), gh["login"], gh.get("name") or "", gh.get("avatar_url") or "",
         vault.seal(tok["access_token"]), _expires(tok.get("expires_in")),
         vault.seal(tok["refresh_token"]) if tok.get("refresh_token") else None,
         _expires(tok.get("refresh_token_expires_in")), _now().isoformat()))


def _new_username(conn: Any, login: str) -> str:
    """A free username based on the GitHub login: "octo-cat" -> "octo-cat", or "octo-cat-2" if taken."""
    base = re.sub(r"[^a-z0-9_.-]", "", login.lower())[:56] or "github-user"
    base = base if len(base) >= 3 else base + "-gh"
    name, n = base, 1
    while conn.execute("SELECT 1 FROM portal_users WHERE username = ?", (name,)).fetchone():
        n += 1
        name = f"{base}-{n}"
    assert USERNAME.match(name)
    return name


@router.get("/callback")
def github_callback(request: Request, code: str = "", state: str = "", error: str = "",
                    pinocchio_oauth_state: str | None = Cookie(default=None),
                    storage: StorageEngine = Depends(get_storage)) -> RedirectResponse:
    if error:
        return _done("denied")
    if not state or not pinocchio_oauth_state or not secrets.compare_digest(state, pinocchio_oauth_state):
        return _done("bad-state")
    _ensure_tables(storage)
    with storage.connection() as conn:
        row = conn.execute("SELECT * FROM portal_oauth_states WHERE state_hash = ?", (_hash(state),)).fetchone()
        conn.execute("DELETE FROM portal_oauth_states WHERE state_hash = ?", (_hash(state),))  # used once
    if row is None or datetime.fromisoformat(row["created_at"]) < _now() - timedelta(minutes=STATE_MINUTES):
        return _done("bad-state")
    if not code:
        return _done("denied")
    ok, _msg = vault.key_ready()
    if not ok:
        return _done("no-key")
    s = settings()
    tok = http_post(TOKEN_URL, {"client_id": s["client_id"], "client_secret": s["client_secret"], "code": code,
                                "redirect_uri": s["public_url"] + CALLBACK_PATH})
    if not tok.get("access_token"):
        return _done("exchange-failed")
    try:
        gh = http_get("/user", tok["access_token"])
    except Exception:
        return _done("exchange-failed")

    with storage.connection() as conn:
        linked = conn.execute("SELECT username FROM portal_github WHERE github_id = ?", (int(gh["id"]),)).fetchone()
        if row["mode"] == "link":
            username = row["username"]
            if linked and linked["username"] != username:
                return _done("taken")
            _store_tokens(conn, username, gh, tok)
            return _done("linked")
        if linked:  # sign in to the account this GitHub account is linked to
            username = linked["username"]
        else:  # first time: a new account, no password (it can only sign in with GitHub)
            username = _new_username(conn, gh["login"])
            conn.execute("INSERT INTO portal_users VALUES (?, ?, '', '', ?)",
                         (username, gh.get("name") or gh["login"], _now().isoformat()))
            access.record(conn, username, "signed_up", request)
        _store_tokens(conn, username, gh, tok)
        access.record(conn, username, "signed_in_github", request)
    resp = _done("signed-in")
    _start_session(storage, username, resp)
    return resp


@router.get("/me")
def github_me(user: dict[str, Any] = Depends(current_user), storage: StorageEngine = Depends(get_storage)) -> dict[str, Any]:
    with storage.connection() as conn:
        row = conn.execute("SELECT login, name, avatar_url, linked_at, token_expires_at FROM portal_github WHERE username = ?",
                           (user["username"],)).fetchone()
        has_password = bool(conn.execute("SELECT pw_hash FROM portal_users WHERE username = ?",
                                         (user["username"],)).fetchone()["pw_hash"])
    return {"configured": configured(), "linked": dict(row) if row else None, "has_password": has_password}


@router.delete("")
def github_unlink(user: dict[str, Any] = Depends(current_user), storage: StorageEngine = Depends(get_storage)) -> dict[str, Any]:
    with storage.connection() as conn:
        has_password = bool(conn.execute("SELECT pw_hash FROM portal_users WHERE username = ?",
                                         (user["username"],)).fetchone()["pw_hash"])
        if not has_password:
            raise HTTPException(status.HTTP_400_BAD_REQUEST,
                                "This account signs in only with GitHub, so GitHub cannot be unlinked from it.")
        conn.execute("DELETE FROM portal_github WHERE username = ?", (user["username"],))
    return {"unlinked": True}


def user_token(storage: StorageEngine, username: str) -> str | None:
    """This person's GitHub token, refreshed if it has expired. None if not linked or unusable."""
    with storage.connection() as conn:
        row = conn.execute("SELECT * FROM portal_github WHERE username = ?", (username,)).fetchone()
    if row is None:
        return None
    try:
        if row["token_expires_at"] is None or datetime.fromisoformat(row["token_expires_at"]) > _now() + timedelta(minutes=2):
            return vault.open_sealed(row["token_enc"])
        if not row["refresh_enc"] or (row["refresh_expires_at"] and datetime.fromisoformat(row["refresh_expires_at"]) < _now()):
            return None  # the person has to sign in with GitHub again
        s = settings()
        tok = http_post(TOKEN_URL, {"client_id": s["client_id"], "client_secret": s["client_secret"],
                                    "grant_type": "refresh_token", "refresh_token": vault.open_sealed(row["refresh_enc"])})
        if not tok.get("access_token"):
            return None
        with storage.connection() as conn:
            conn.execute("UPDATE portal_github SET token_enc = ?, token_expires_at = ?, refresh_enc = ?, refresh_expires_at = ? "
                         "WHERE username = ?",
                         (vault.seal(tok["access_token"]), _expires(tok.get("expires_in")),
                          vault.seal(tok["refresh_token"]) if tok.get("refresh_token") else row["refresh_enc"],
                          _expires(tok.get("refresh_token_expires_in")) or row["refresh_expires_at"], username))
        return tok["access_token"]
    except vault.VaultError:
        return None


@contextmanager
def as_user(storage: StorageEngine, username: str) -> Iterator[None]:
    """GitHub calls inside use this person's own GitHub access.

    v4.1 stage D: when this server has GitHub sign-in set up, everyone works with their own GitHub
    account and the server's token is never lent to anybody (it may read the operator's private
    repositories). Without a linked, working token the request is refused. A server without GitHub
    sign-in set up is a single-operator install on 127.0.0.1: there the server's token is used.
    """
    token = user_token(storage, username)
    if token is None and configured():
        raise HTTPException(status.HTTP_403_FORBIDDEN,
                            "Connect your GitHub account first (Settings, GitHub account). PINOCCHIO reads pull "
                            "requests with your own GitHub access.")
    with gateway_route.github_as(token):
        yield
