"""PINOCCHIO portal (v3): sign-in, "paste a PR link", live progress and the verdict page.

    GET  /portal                         the single-page portal (static/portal.html)
    POST /api/portal/register            {"username", "password", "name"} -> signed in
    POST /api/portal/login               {"username", "password"}          -> signed in
    POST /api/portal/logout
    GET  /api/portal/me
    GET  /api/portal/status              GitHub / model / tokenizer readiness
    POST /api/portal/verify              {"url", "token_budget"} -> runs the gateway + pipeline
    GET  /api/portal/assessments         the signed-in user's runs
    GET  /api/portal/assessments/{id}    everything the verdict page shows
    POST /api/portal/repos               {"url"} connect a GitHub repository
    GET  /api/portal/repos               the user's connected repositories
    GET  /api/portal/repos/{id}/pulls    its pull requests (?state=open|closed|all)
    DELETE /api/portal/repos/{id}        disconnect (past runs are kept)

Accounts are LOCAL to this installation: users live in the app's SQLite database,
passwords are stored as PBKDF2-SHA256 hashes (200,000 iterations, per-user salt),
and a session is a random 256-bit token in an HttpOnly cookie that expires after
7 days. There is no e-mail, no password reset and no "Sign in with GitHub" - the
GitHub token used to fetch pull requests is the server's, not the user's.
Each user sees only the runs they started. The older /api/* routes are unchanged and
still unauthenticated; the server is meant to listen on 127.0.0.1 only.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Cookie, Depends, HTTPException, Response, status
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from pinocchio.api.routes import gateway as gateway_route
from pinocchio.storage.database import StorageEngine

router = APIRouter(prefix="/portal", tags=["Portal"])
page_router = APIRouter(tags=["Portal"])

PAGE = Path(__file__).resolve().parents[1] / "static" / "portal.html"
COOKIE = "pinocchio_session"
SESSION_DAYS = 7
PBKDF2_ROUNDS = 200_000
USERNAME = re.compile(r"^[a-z0-9_.+@-]{3,64}$")  # a plain name or an e-mail address


def get_storage() -> StorageEngine:
    return StorageEngine.get_instance()


def _ensure_tables(storage: StorageEngine) -> None:
    with storage.connection() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS portal_users (
                username TEXT PRIMARY KEY, name TEXT NOT NULL DEFAULT '',
                pw_hash TEXT NOT NULL, salt TEXT NOT NULL, created_at TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS portal_sessions (
                token_hash TEXT PRIMARY KEY, username TEXT NOT NULL,
                created_at TEXT NOT NULL, expires_at TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS portal_repos (
                id TEXT PRIMARY KEY, username TEXT NOT NULL, full_name TEXT NOT NULL,
                info_json TEXT NOT NULL DEFAULT '{}', connected_at TEXT NOT NULL,
                UNIQUE (username, full_name));
            CREATE TABLE IF NOT EXISTS portal_runs (
                assessment_id TEXT PRIMARY KEY, username TEXT NOT NULL, url TEXT NOT NULL,
                context_json TEXT NOT NULL DEFAULT '{}', created_at TEXT NOT NULL);
            """
        )


def _hash_password(password: str, salt: str) -> str:
    return hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), PBKDF2_ROUNDS).hex()


def _token_hash(token: str) -> str:
    # Only a hash of the session token is stored, so a copied database cannot be used to sign in.
    return hashlib.sha256(token.encode()).hexdigest()


def _now() -> datetime:
    return datetime.now(UTC)


def _start_session(storage: StorageEngine, username: str, response: Response) -> None:
    token = secrets.token_urlsafe(32)
    with storage.connection() as conn:
        conn.execute(
            "INSERT INTO portal_sessions VALUES (?,?,?,?)",
            (_token_hash(token), username, _now().isoformat(), (_now() + timedelta(days=SESSION_DAYS)).isoformat()),
        )
    response.set_cookie(COOKIE, token, httponly=True, samesite="lax", max_age=SESSION_DAYS * 86400, path="/")


def current_user(
    pinocchio_session: str | None = Cookie(default=None),
    storage: StorageEngine = Depends(get_storage),
) -> dict[str, Any]:
    _ensure_tables(storage)
    if not pinocchio_session:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Sign in first.")
    with storage.connection() as conn:
        row = conn.execute(
            "SELECT u.username, u.name, s.expires_at FROM portal_sessions s "
            "JOIN portal_users u ON u.username = s.username WHERE s.token_hash = ?",
            (_token_hash(pinocchio_session),),
        ).fetchone()
    if not row or datetime.fromisoformat(row["expires_at"]) < _now():
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Your session has ended. Sign in again.")
    return {"username": row["username"], "name": row["name"] or row["username"]}


class Credentials(BaseModel):
    username: str = Field(..., min_length=3, max_length=64)
    password: str = Field(..., min_length=8, max_length=200)
    name: str = Field(default="", max_length=80)


@router.post("/register", status_code=status.HTTP_201_CREATED)
def register(creds: Credentials, response: Response, storage: StorageEngine = Depends(get_storage)) -> dict[str, Any]:
    _ensure_tables(storage)
    username = creds.username.strip().lower()
    if not USERNAME.match(username):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Use 3-64 characters: letters, digits, an e-mail address, or . _ - + @ (no spaces).")
    salt = secrets.token_hex(16)
    with storage.connection() as conn:
        if conn.execute("SELECT 1 FROM portal_users WHERE username = ?", (username,)).fetchone():
            raise HTTPException(status.HTTP_409_CONFLICT, "That username is taken.")
        conn.execute(
            "INSERT INTO portal_users VALUES (?,?,?,?,?)",
            (username, creds.name.strip(), _hash_password(creds.password, salt), salt, _now().isoformat()),
        )
    _start_session(storage, username, response)
    return {"username": username, "name": creds.name.strip() or username}


@router.post("/login")
def login(creds: Credentials, response: Response, storage: StorageEngine = Depends(get_storage)) -> dict[str, Any]:
    _ensure_tables(storage)
    username = creds.username.strip().lower()
    with storage.connection() as conn:
        row = conn.execute("SELECT * FROM portal_users WHERE username = ?", (username,)).fetchone()
    # Same message for "no such user" and "wrong password", so usernames cannot be probed.
    if not row or not hmac.compare_digest(row["pw_hash"], _hash_password(creds.password, row["salt"])):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Wrong username or password.")
    _start_session(storage, username, response)
    return {"username": username, "name": row["name"] or username}


@router.post("/logout")
def logout(
    response: Response,
    pinocchio_session: str | None = Cookie(default=None),
    storage: StorageEngine = Depends(get_storage),
) -> dict[str, bool]:
    _ensure_tables(storage)
    if pinocchio_session:
        with storage.connection() as conn:
            conn.execute("DELETE FROM portal_sessions WHERE token_hash = ?", (_token_hash(pinocchio_session),))
    response.delete_cookie(COOKIE, path="/")
    return {"ok": True}


@router.get("/me")
def me(user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    return user


@router.get("/status")
def portal_status(user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    return gateway_route.gateway_status()


class VerifyRequest(BaseModel):
    url: str = Field(..., min_length=10, max_length=300)
    token_budget: int = Field(default=1500, ge=250, le=2000)
    """Capped at 2,000: with an 8,192-token model context, patch + 2,000 tokens of
    context + instructions already reach ~6,300 prompt tokens (measured 6 Dec 2026)."""


@router.post("/verify", status_code=status.HTTP_201_CREATED)
def verify(
    req: VerifyRequest,
    background_tasks: BackgroundTasks,
    user: dict[str, Any] = Depends(current_user),
    storage: StorageEngine = Depends(get_storage),
) -> dict[str, Any]:
    result = gateway_route.fetch_from_github(
        gateway_route.GatewayFetchRequest(url=req.url.strip(), token_budget=req.token_budget),
        background_tasks,
        storage,
    )
    asm_id = result["assessment"]["id"]
    context = {k: result.get(k) for k in ("context_files", "context_source", "context_truncated", "ci_status",
                                           "ci_checks", "warnings", "github_api_calls", "base_commit")}
    with storage.connection() as conn:
        conn.execute(
            "INSERT INTO portal_runs VALUES (?,?,?,?,?)",
            (asm_id, user["username"], req.url.strip(), json.dumps(context), _now().isoformat()),
        )
    return {"id": asm_id}


@router.get("/assessments")
def my_assessments(user: dict[str, Any] = Depends(current_user), storage: StorageEngine = Depends(get_storage)) -> list[dict[str, Any]]:
    with storage.connection() as conn:
        rows = conn.execute(
            "SELECT a.id, a.title, a.status, a.verdict, a.confidence, a.created_at, a.duration_ms, r.url "
            "FROM portal_runs r JOIN assessments a ON a.id = r.assessment_id "
            "WHERE r.username = ? ORDER BY a.created_at DESC LIMIT 200",
            (user["username"],),
        ).fetchall()
    return [dict(r) for r in rows]


@router.get("/assessments/{assessment_id}")
def assessment_detail(
    assessment_id: str,
    user: dict[str, Any] = Depends(current_user),
    storage: StorageEngine = Depends(get_storage),
) -> dict[str, Any]:
    with storage.connection() as conn:
        run = conn.execute(
            "SELECT * FROM portal_runs WHERE assessment_id = ? AND username = ?", (assessment_id, user["username"])
        ).fetchone()
        if not run:  # someone else's run looks exactly like a missing one
            raise HTTPException(status.HTTP_404_NOT_FOUND, "No such run.")
        a = dict(conn.execute("SELECT * FROM assessments WHERE id = ?", (assessment_id,)).fetchone())
        trace = conn.execute("SELECT * FROM execution_traces WHERE assessment_id = ?", (assessment_id,)).fetchone()
        jury = [dict(r) for r in conn.execute(
            "SELECT role, verdict_signal, confidence, reasoning_summary FROM jury_opinions WHERE assessment_id = ? ORDER BY id",
            (assessment_id,))]
        tm = conn.execute("SELECT * FROM token_metrics WHERE assessment_id = ?", (assessment_id,)).fetchone()
        files = [dict(r) for r in conn.execute(
            "SELECT file_path, COUNT(*) AS chunks, SUM(tokens) AS tokens, MAX(is_protected) AS protected "
            "FROM evidence_items WHERE assessment_id = ? GROUP BY file_path ORDER BY tokens DESC",
            (assessment_id,))]
        repo = conn.execute("SELECT name FROM repositories WHERE id = ?", (a.get("repository_id"),)).fetchone()

    stages = json.loads(trace["stages_json"]) if trace else []
    logs = json.loads(trace["logs_json"]) if trace else []
    llm: dict[str, Any] = {}
    for s in stages:
        if s.get("name") == "Evidence Jury Deliberation":
            llm = {k: v for k, v in (s.get("metrics", {}).get("llm") or {}).items() if k != "call_log"}
    diff = a.get("patch_diff") or ""
    return {
        "id": a["id"], "title": a["title"], "url": run["url"], "repository": repo["name"] if repo else "",
        "status": a["status"], "verdict": a["verdict"], "confidence": a["confidence"],
        "explanation": a["explanation"], "error_message": a["error_message"], "ci_status": a.get("ci_status"),
        "token_budget": a["token_budget"], "created_at": a["created_at"], "duration_ms": a["duration_ms"],
        "issue_text": (a.get("issue_text") or "")[:4000],
        "patch_diff": diff[:60000], "patch_truncated": len(diff) > 60000,
        "stages": [{"name": s.get("name"), "status": s.get("status"), "duration_ms": s.get("duration_ms", 0)} for s in stages],
        "logs": logs[-40:],
        "jury": jury,
        "tokens": dict(tm) if tm else None,
        "evidence_files": files,
        "llm": llm,
        "context": json.loads(run["context_json"] or "{}"),
    }


# --------------------------------------------------------------------------- repositories
#
# "Connecting" a repository means remembering it for this user and reading its pull
# requests through the server's GitHub token: two GitHub requests per listing, no
# clone. Verifying one of its pull requests goes through /verify like a pasted link.


def _github_call(fn):  # map gateway errors to HTTP answers, as /api/gateway/fetch does
    from pinocchio.common.errors import (
        GatewayError, GitHubAuthError, GitHubNotFound, GitHubRateLimited, InvalidGitHubLink,
    )
    try:
        return fn()
    except InvalidGitHubLink as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    except GitHubNotFound as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Repository not found, or private and not visible to the server's GitHub token.") from exc
    except GitHubAuthError as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, str(exc)) from exc
    except GitHubRateLimited as exc:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, str(exc)) from exc
    except GatewayError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from exc


def _repo_info(full_name: str) -> dict[str, Any]:
    gateway_route._load_env_file()
    client = gateway_route.make_client()
    try:
        r = client.get_json(f"/repos/{full_name}")
    finally:
        client.close()
    return {
        "full_name": r.get("full_name", full_name), "description": r.get("description") or "",
        "html_url": r.get("html_url", f"https://github.com/{full_name}"), "language": r.get("language") or "",
        "stars": r.get("stargazers_count", 0), "default_branch": r.get("default_branch", ""),
        "private": bool(r.get("private")), "open_issues": r.get("open_issues_count", 0),
        "pushed_at": r.get("pushed_at") or "",
    }


class RepoRequest(BaseModel):
    url: str = Field(..., min_length=3, max_length=300)


@router.post("/repos", status_code=status.HTTP_201_CREATED)
def connect_repo(req: RepoRequest, user: dict[str, Any] = Depends(current_user),
                 storage: StorageEngine = Depends(get_storage)) -> dict[str, Any]:
    from pinocchio.gateway.links import parse_repo_link

    ref = _github_call(lambda: parse_repo_link(req.url))
    info = _github_call(lambda: _repo_info(f"{ref.owner}/{ref.repo}"))
    repo_id = "gh_" + hashlib.sha256(f"{user['username']}:{info['full_name'].lower()}".encode()).hexdigest()[:12]
    with storage.connection() as conn:
        conn.execute(
            "INSERT INTO portal_repos VALUES (?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET info_json = excluded.info_json",
            (repo_id, user["username"], info["full_name"], json.dumps(info), _now().isoformat()),
        )
    return {"id": repo_id, **info}


@router.get("/repos")
def list_repos(user: dict[str, Any] = Depends(current_user), storage: StorageEngine = Depends(get_storage)) -> list[dict[str, Any]]:
    with storage.connection() as conn:
        rows = conn.execute(
            "SELECT id, info_json, connected_at FROM portal_repos WHERE username = ? ORDER BY connected_at DESC",
            (user["username"],),
        ).fetchall()
    return [{"id": r["id"], "connected_at": r["connected_at"], **json.loads(r["info_json"])} for r in rows]


def _own_repo(storage: StorageEngine, repo_id: str, username: str) -> dict[str, Any]:
    with storage.connection() as conn:
        row = conn.execute("SELECT * FROM portal_repos WHERE id = ? AND username = ?", (repo_id, username)).fetchone()
    if not row:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such connected repository.")
    return dict(row)


@router.get("/repos/{repo_id}/pulls")
def repo_pulls(repo_id: str, state: str = "open", user: dict[str, Any] = Depends(current_user),
               storage: StorageEngine = Depends(get_storage)) -> dict[str, Any]:
    if state not in ("open", "closed", "all"):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "state must be open, closed or all")
    repo = _own_repo(storage, repo_id, user["username"])

    def fetch() -> list[dict[str, Any]]:
        gateway_route._load_env_file()
        client = gateway_route.make_client()
        try:
            return client.get_json(f"/repos/{repo['full_name']}/pulls",
                                   {"state": state, "sort": "updated", "direction": "desc", "per_page": 30})
        finally:
            client.close()

    pulls = _github_call(fetch)
    with storage.connection() as conn:  # which of these this user has already verified
        runs = {r["url"]: dict(r) for r in conn.execute(
            "SELECT r.url, a.id, a.status, a.verdict FROM portal_runs r JOIN assessments a ON a.id = r.assessment_id "
            "WHERE r.username = ? ORDER BY a.created_at", (user["username"],))}
    out = []
    for p in pulls:
        url = p.get("html_url", "")
        last = runs.get(url)
        out.append({
            "number": p.get("number"), "title": p.get("title", ""), "url": url,
            "author": (p.get("user") or {}).get("login", ""), "draft": bool(p.get("draft")),
            "state": "merged" if p.get("merged_at") else p.get("state", ""),
            "updated_at": p.get("updated_at", ""), "base": (p.get("base") or {}).get("ref", ""),
            "head": (p.get("head") or {}).get("ref", ""),
            "last_run": {"id": last["id"], "status": last["status"], "verdict": last["verdict"]} if last else None,
        })
    return {"repo": json.loads(repo["info_json"]), "state": state, "pulls": out}


@router.delete("/repos/{repo_id}")
def disconnect_repo(repo_id: str, user: dict[str, Any] = Depends(current_user),
                    storage: StorageEngine = Depends(get_storage)) -> dict[str, bool]:
    _own_repo(storage, repo_id, user["username"])
    with storage.connection() as conn:
        conn.execute("DELETE FROM portal_repos WHERE id = ? AND username = ?", (repo_id, user["username"]))
    return {"ok": True}


@page_router.get("/portal", include_in_schema=False)
@page_router.get("/portal/{_rest:path}", include_in_schema=False)
def portal_page(_rest: str = "") -> FileResponse:
    return FileResponse(str(PAGE), headers={"Cache-Control": "no-store"})
