"""PINOCCHIO portal (v3): sign-in, "paste a PR link", live progress and the verdict page.

    GET  /portal                         redirects to the website's dashboard (/#/dashboard)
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
    GET  /api/portal/stats               dashboard numbers for the signed-in user
    POST /api/portal/profile             {"name"} change the display name
    POST /api/portal/password            {"current", "new"} change password (signs out other sessions)
    POST /api/portal/contact             {"name", "email", "subject", "message"} - public, no sign-in
    GET  /api/portal/messages            contact messages received by this installation
    POST /api/portal/messages/{id}/read  mark one as read
    GET  /  (and /portal)                the website (static/site.html)

Accounts are LOCAL to this installation: users live in the app's SQLite database,
passwords are stored as PBKDF2-SHA256 hashes (200,000 iterations, per-user salt),
and a session is a random 256-bit token in an HttpOnly cookie that expires after
7 days. There is no e-mail and no password reset. v4.1 stage D: when GitHub sign-in is set up
(github_login.py), new accounts are made only with GitHub and everyone fetches with their own
GitHub token; password accounts made before keep signing in but must connect GitHub to run.
Without GitHub sign-in (a single-operator install on 127.0.0.1) password sign-up stays and the
server's token is used. Each user sees only the runs they started, plus their projects' runs
(access.py). Limits: sign-in attempts and sign-ups per address, 5 runs waiting per person
(admins in PINOCCHIO_ADMINS exempt); contact messages readable by admins only.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Cookie, Depends, HTTPException, Query, Request, Response, status
from fastapi.responses import FileResponse, RedirectResponse
from pydantic import BaseModel, Field

from pinocchio.version import APPLICATION_VERSION
from pinocchio.web import access
from pinocchio.web.routes import gateway as gateway_route
from pinocchio.core.decision.rules import GROUNDING_ROLE, compare_rules, load_rules
from pinocchio.core.storage import StorageEngine

router = APIRouter(prefix="/portal", tags=["Portal"])
page_router = APIRouter(tags=["Portal"])

PAGE = Path(__file__).resolve().parents[1] / "static" / "site.html"
COOKIE = "pinocchio_session"
SESSION_DAYS = 7
PBKDF2_ROUNDS = 200_000
MAX_WAITING_RUNS = 5          # per person (admins: no limit); one model serves everyone, one run at a time
LOGIN_WINDOW_MINUTES = 15
LOGIN_FAILS_PER_NAME = 10     # wrong passwords for one username, then that username waits
LOGIN_FAILS_PER_ADDRESS = 30  # wrong passwords from one address (any usernames), then it waits
SIGNUPS_PER_ADDRESS_HOUR = 10
USERNAME = re.compile(r"^[a-z0-9_.+@-]{3,64}$")  # a plain name or an e-mail address


def get_storage() -> StorageEngine:
    return StorageEngine.get_instance()


def _ensure_tables(storage: StorageEngine) -> None:
    with storage.connection() as conn:
        conn.executescript(access.TABLES)  # projects, members, project repositories, project runs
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
            CREATE TABLE IF NOT EXISTS portal_messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, email TEXT NOT NULL,
                subject TEXT NOT NULL DEFAULT '', message TEXT NOT NULL, client TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL, read INTEGER NOT NULL DEFAULT 0);
            CREATE TABLE IF NOT EXISTS portal_feedback (
                assessment_id TEXT NOT NULL, username TEXT NOT NULL,
                label TEXT NOT NULL CHECK (label IN ('real_fix', 'not_real_fix', 'unsure')),
                note TEXT NOT NULL DEFAULT '', updated_at TEXT NOT NULL,
                PRIMARY KEY (assessment_id, username));
            """
        )


def _hash_password(password: str, salt: str) -> str:
    return hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), PBKDF2_ROUNDS).hex()


def _token_hash(token: str) -> str:
    # Only a hash of the session token is stored, so a copied database cannot be used to sign in.
    return hashlib.sha256(token.encode()).hexdigest()


def _now() -> datetime:
    return datetime.now(UTC)


def _recent(conn: Any, key: str, minutes: int) -> int:
    since = (_now() - timedelta(minutes=minutes)).isoformat()
    return conn.execute("SELECT COUNT(*) AS n FROM portal_throttle WHERE key = ? AND at > ?", (key, since)).fetchone()["n"]


def _note(conn: Any, key: str) -> None:
    conn.execute("DELETE FROM portal_throttle WHERE at < ?", ((_now() - timedelta(days=1)).isoformat(),))
    conn.execute("INSERT INTO portal_throttle VALUES (?, ?)", (key, _now().isoformat()))


def _start_session(storage: StorageEngine, username: str, response: Response) -> None:
    token = secrets.token_urlsafe(32)
    with storage.connection() as conn:
        conn.execute("DELETE FROM portal_sessions WHERE expires_at < ?", (_now().isoformat(),))  # tidy up old ones
        conn.execute(
            "INSERT INTO portal_sessions VALUES (?,?,?,?)",
            (_token_hash(token), username, _now().isoformat(), (_now() + timedelta(days=SESSION_DAYS)).isoformat()),
        )
    response.set_cookie(COOKIE, token, httponly=True, samesite="lax", max_age=SESSION_DAYS * 86400, path="/",
                        secure=access.cookie_secure())


def github_for(user: dict[str, Any], storage: StorageEngine):  # noqa: ANN201 - a context manager
    """GitHub calls inside use this person's linked GitHub account, else the server's token."""
    from pinocchio.web.routes.github_login import as_user  # imported here: github_login imports this module

    return as_user(storage, user["username"])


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
def register(creds: Credentials, request: Request, response: Response,
             storage: StorageEngine = Depends(get_storage)) -> dict[str, Any]:
    from pinocchio.web.routes.github_login import configured  # imported here: github_login imports this module

    _ensure_tables(storage)
    if configured():  # v4.1 stage D: with GitHub sign-in set up, new accounts are made with GitHub only
        raise HTTPException(status.HTTP_403_FORBIDDEN, "New accounts are created with GitHub on this server: use Continue with GitHub.")
    username = creds.username.strip().lower()
    if not USERNAME.match(username):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Use 3-64 characters: letters, digits, an e-mail address, or . _ - + @ (no spaces).")
    salt = secrets.token_hex(16)
    address = "signup:" + access.client_ip(request)
    with storage.connection() as conn:
        if _recent(conn, address, 60) >= SIGNUPS_PER_ADDRESS_HOUR:
            raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many new accounts from here. Try again in an hour.")
        if conn.execute("SELECT 1 FROM portal_users WHERE username = ?", (username,)).fetchone():
            raise HTTPException(status.HTTP_409_CONFLICT, "That username is taken.")
        conn.execute(
            "INSERT INTO portal_users VALUES (?,?,?,?,?)",
            (username, creds.name.strip(), _hash_password(creds.password, salt), salt, _now().isoformat()),
        )
        _note(conn, address)
    _start_session(storage, username, response)
    return {"username": username, "name": creds.name.strip() or username, "is_admin": access.is_admin(username)}


@router.post("/login")
def login(creds: Credentials, request: Request, response: Response,
          storage: StorageEngine = Depends(get_storage)) -> dict[str, Any]:
    _ensure_tables(storage)
    username = creds.username.strip().lower()
    name_key, address_key = "login:" + username, "login-from:" + access.client_ip(request)
    with storage.connection() as conn:
        # Checked before the password, so a locked username stays locked even for the right password.
        if (_recent(conn, name_key, LOGIN_WINDOW_MINUTES) >= LOGIN_FAILS_PER_NAME
                or _recent(conn, address_key, LOGIN_WINDOW_MINUTES) >= LOGIN_FAILS_PER_ADDRESS):
            raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS,
                                f"Too many wrong passwords. Try again in {LOGIN_WINDOW_MINUTES} minutes.")
        row = conn.execute("SELECT * FROM portal_users WHERE username = ?", (username,)).fetchone()
    # Same message, and the same hashing time, for "no such user" and "wrong password",
    # so usernames cannot be probed. Accounts made through GitHub have no password at all.
    attempt = _hash_password(creds.password, row["salt"] if row and row["salt"] else "00" * 16)
    if not row or not row["pw_hash"] or not hmac.compare_digest(row["pw_hash"], attempt):
        with storage.connection() as conn:
            _note(conn, name_key)
            _note(conn, address_key)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Wrong username or password.")
    with storage.connection() as conn:
        conn.execute("DELETE FROM portal_throttle WHERE key = ?", (name_key,))
    _start_session(storage, username, response)
    return {"username": username, "name": row["name"] or username, "is_admin": access.is_admin(username)}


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
    return {**user, "is_admin": access.is_admin(user["username"])}


@router.get("/status")
def portal_status(user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    return gateway_route.gateway_status()


class VerifyRequest(BaseModel):
    url: str = Field(..., min_length=10, max_length=300)
    project_id: str | None = Field(default=None, max_length=40)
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
    if req.project_id:  # check before fetching anything: viewers and outsiders cannot start runs
        with storage.connection() as conn:
            access.require_role(conn, req.project_id, user["username"], access.CAN_RUN)
    if not access.is_admin(user["username"]):  # one model serves everyone: nobody may fill the line
        with storage.connection() as conn:
            waiting = conn.execute(
                "SELECT COUNT(*) AS n FROM portal_runs r JOIN assessments a ON a.id = r.assessment_id "
                "WHERE r.username = ? AND a.status IN ('PENDING', 'RUNNING')", (user["username"],)).fetchone()["n"]
        if waiting >= MAX_WAITING_RUNS:
            raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS,
                                f"You already have {waiting} runs waiting or running (the limit is {MAX_WAITING_RUNS}). "
                                "Start more when one finishes.")
    with github_for(user, storage):  # the person's own GitHub access when they linked it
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
        if req.project_id:
            conn.execute("INSERT INTO portal_project_runs VALUES (?, ?)", (asm_id, req.project_id))
    return {"id": asm_id}


@router.get("/assessments")
def my_assessments(user: dict[str, Any] = Depends(current_user), storage: StorageEngine = Depends(get_storage)) -> list[dict[str, Any]]:
    with storage.connection() as conn:
        rows = conn.execute(
            "SELECT a.id, a.title, a.status, a.verdict, a.confidence, a.created_at, a.duration_ms, r.url, "
            "a.decision_rule, a.rule_score "
            "FROM portal_runs r JOIN assessments a ON a.id = r.assessment_id "
            "WHERE r.username = ? ORDER BY a.created_at DESC LIMIT 200",
            (user["username"],),
        ).fetchall()
    return [dict(r) for r in rows]


SEARCH_LABELS = ("labelled", "unlabelled", "real_fix", "not_real_fix", "unsure")


def _like_escape(text: str) -> str:
    """Make % and _ in what the person typed match themselves, not "anything"."""
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _repo_of(url: str) -> str:
    """https://github.com/apache/commons-lang/pull/1919 -> apache/commons-lang"""
    parts = url.replace("https://github.com/", "").split("/")
    return "/".join(parts[:2]) if len(parts) >= 2 else url


@router.get("/assessments/search")  # registered before /assessments/{assessment_id}, which would match "search"
def search_assessments(
    q: str = "", verdict: str = "", status_: str = Query("", alias="status"), label: str = "", repo: str = "",
    project: str = "",
    limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0),
    user: dict[str, Any] = Depends(current_user), storage: StorageEngine = Depends(get_storage),
) -> dict[str, Any]:
    """History search on the server, so it covers every run (the plain list stops at 200).

    Example: ?q=writeField&verdict=ACCEPT&label=unlabelled -> accepted runs mentioning writeField
    that you have not labelled yet, newest first, 50 at a time.
    """
    if project:  # every member sees all of the project's runs
        with storage.connection() as conn:
            access.require_role(conn, project, user["username"])
        scope, scope_args = "r.assessment_id IN (SELECT assessment_id FROM portal_project_runs WHERE project_id = ?)", [project]
    else:  # your own runs, as before
        scope, scope_args = "r.username = ?", [user["username"]]
    where = [scope]
    args: list[Any] = list(scope_args)
    if q.strip():
        like = "%" + _like_escape(q.strip().lower()) + "%"
        where.append("(LOWER(a.title) LIKE ? ESCAPE '\\' OR LOWER(r.url) LIKE ? ESCAPE '\\')")
        args += [like, like]
    if verdict in ("ACCEPT", "REJECT", "ABSTAIN"):
        where.append("a.verdict = ? AND a.status = 'COMPLETED'")
        args.append(verdict)
    if status_ == "RUNNING":
        where.append("a.status IN ('RUNNING', 'PENDING')")
    elif status_ in ("COMPLETED", "FAILED"):
        where.append("a.status = ?")
        args.append(status_)
    if label == "labelled":
        where.append("f.label IS NOT NULL")
    elif label == "unlabelled":
        where.append("f.label IS NULL AND a.status = 'COMPLETED'")
    elif label in ("real_fix", "not_real_fix", "unsure"):
        where.append("f.label = ?")
        args.append(label)
    if repo.strip():
        where.append("r.url LIKE ? ESCAPE '\\'")
        args.append("https://github.com/" + _like_escape(repo.strip().strip("/")) + "/%")
    base = ("FROM portal_runs r JOIN assessments a ON a.id = r.assessment_id "
            "LEFT JOIN portal_feedback f ON f.assessment_id = r.assessment_id AND f.username = ? "  # YOUR label
            "WHERE " + " AND ".join(where))
    args = [user["username"]] + args
    with storage.connection() as conn:
        total = conn.execute("SELECT COUNT(*) AS n " + base, args).fetchone()["n"]
        rows = [dict(x) for x in conn.execute(
            "SELECT a.id, a.title, a.status, a.verdict, a.confidence, a.created_at, a.duration_ms, r.url, f.label, "
            "r.username AS started_by, "
            "a.decision_rule, a.rule_score "
            + base + " ORDER BY a.created_at DESC LIMIT ? OFFSET ?", args + [limit, offset])]
        urls = [x["url"] for x in conn.execute("SELECT r.url FROM portal_runs r WHERE " + scope, scope_args)]
    return {"total": total, "rows": rows, "offset": offset, "limit": limit,
            "repos": sorted({_repo_of(u) for u in urls})}


def _rules_compared(jury: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Every rule's verdict from this run's stored opinions. Runs before v4 did not store which
    opinions were rule-based: the grounding check always was, the four reviewers are taken as
    model answers (the pipeline then had no model-failure guard either)."""
    ops = [SimpleNamespace(
        role=j["role"], verdict_signal=j["verdict_signal"], confidence=float(j["confidence"] or 0.0),
        is_fallback=bool(j["is_fallback"]) if j.get("is_fallback") is not None else j["role"] == GROUNDING_ROLE)
        for j in jury]
    return compare_rules(ops) if ops else []


EVIDENCE_CHARS = 20_000
"""Code shown per evidence piece; longer pieces are cut for display (the full text stays stored)."""


def _evidence_row(row: dict[str, Any]) -> dict[str, Any]:
    content = row.get("content") or ""
    row["is_protected"] = bool(row.get("is_protected"))
    row["content"] = content[:EVIDENCE_CHARS]
    row["content_truncated"] = len(content) > EVIDENCE_CHARS
    return row


@router.get("/assessments/{assessment_id}")
def assessment_detail(
    assessment_id: str,
    user: dict[str, Any] = Depends(current_user),
    storage: StorageEngine = Depends(get_storage),
) -> dict[str, Any]:
    with storage.connection() as conn:
        acc = access.run_access(conn, assessment_id, user["username"])  # 404 unless yours or your project's
        run = acc["run"]
        project = conn.execute("SELECT id, name FROM portal_projects WHERE id = ?",
                               (acc["project_id"],)).fetchone() if acc["project_id"] else None
        a = dict(conn.execute("SELECT * FROM assessments WHERE id = ?", (assessment_id,)).fetchone())
        trace = conn.execute("SELECT * FROM execution_traces WHERE assessment_id = ?", (assessment_id,)).fetchone()
        jury = [dict(r) for r in conn.execute(
            "SELECT role, verdict_signal, confidence, reasoning_summary, is_fallback, model_name, fallback_reason "
            "FROM jury_opinions WHERE assessment_id = ? ORDER BY id",
            (assessment_id,))]
        tm = conn.execute("SELECT * FROM token_metrics WHERE assessment_id = ?", (assessment_id,)).fetchone()
        files = [dict(r) for r in conn.execute(
            "SELECT file_path, COUNT(*) AS chunks, SUM(tokens) AS tokens, MAX(is_protected) AS protected "
            "FROM evidence_items WHERE assessment_id = ? GROUP BY file_path ORDER BY tokens DESC",
            (assessment_id,))]
        evidence = [_evidence_row(dict(r)) for r in conn.execute(
            "SELECT chunk_id, file_path, symbol_name, start_line, end_line, category, score, is_protected, "
            "tokens, content FROM evidence_items WHERE assessment_id = ? "
            "ORDER BY is_protected DESC, score DESC, file_path, start_line",
            (assessment_id,))]
        repo = conn.execute("SELECT name FROM repositories WHERE id = ?", (a.get("repository_id"),)).fetchone()
        fb = conn.execute("SELECT label, note, updated_at FROM portal_feedback WHERE assessment_id = ? AND username = ?",
                          (assessment_id, user["username"])).fetchone()

    stages = json.loads(trace["stages_json"]) if trace else []
    logs = json.loads(trace["logs_json"]) if trace else []
    llm: dict[str, Any] = {}
    jury_context = "evidence"  # runs saved before v4's default changed always sent the evidence
    retrieval: dict[str, Any] | None = None
    cut: dict[str, Any] | None = None  # None: run saved before v4 recorded what was left out
    budget_note = ""
    patch_check: dict[str, Any] | None = None
    for s in stages:
        m = s.get("metrics") or {}
        if s.get("name") == "Semantic Dependency Retrieval" and m.get("retrieval"):
            retrieval = dict(m["retrieval"], stage_ms=s.get("duration_ms", 0))
        if s.get("name") == "Token Budget Optimization & Knapsack":
            cut = m.get("cut")
            budget_note = m.get("budget_note") or ""
        if s.get("name") == "Evidence Jury Deliberation":
            llm = {k: v for k, v in (s.get("metrics", {}).get("llm") or {}).items() if k != "call_log"}
            jury_context = s.get("metrics", {}).get("jury_context") or jury_context
            patch_check = m.get("patch_check")
    diff = a.get("patch_diff") or ""
    # v4: which rule gave this verdict, in words, with what is known about it (rules.toml).
    # Runs saved before v4 have no rule stored; they were all decided by the 0.40/0.70 thresholds.
    all_rules, _default = load_rules()
    rule = all_rules.get(a.get("decision_rule") or "support_share")
    decision = {
        "rule": rule.name if rule else a.get("decision_rule"),
        "label": rule.label if rule else a.get("decision_rule"),
        "kind": rule.kind if rule else None,
        "description": rule.description if rule else "",
        "measured": rule.measured if rule else "",
        "score": a.get("rule_score"),
        "recorded": a.get("decision_rule") is not None,
    }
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
        "evidence": evidence,
        "evidence_cut": cut,
        "retrieval": retrieval,
        "budget_note": budget_note,
        "patch_check": patch_check,
        "feedback": dict(fb) if fb else None,
        "can_label": acc["can_label"],
        "started_by": run["username"],
        "project": {"id": project["id"], "name": project["name"], "role": acc["role"]} if project else None,
        "rules_compared": _rules_compared(jury) if a["status"] == "COMPLETED" else [],
        "app_version": APPLICATION_VERSION,  # the version showing the run (runs do not store their own)
        "llm": llm,
        "decision": decision,
        "jury_context": jury_context,
        "context": json.loads(run["context_json"] or "{}"),
    }


# --------------------------------------------------------------------------- repositories
#
# "Connecting" a repository means remembering it for this user and reading its pull
# requests through the server's GitHub token: two GitHub requests per listing, no
# clone. Verifying one of its pull requests goes through /verify like a pasted link.


def _github_call(fn):  # map gateway errors to HTTP answers, as /api/gateway/fetch does
    from pinocchio.core.errors import (
        GatewayError,
        GitHubAuthError,
        GitHubNotFound,
        GitHubRateLimited,
        InvalidGitHubLink,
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
    from pinocchio.ingest.github.links import parse_repo_link

    ref = _github_call(lambda: parse_repo_link(req.url))
    with github_for(user, storage):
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
    with github_for(user, storage):
        pulls = fetch_pulls(repo["full_name"], state)
    with storage.connection() as conn:  # which of these this user has already verified
        runs = {r["url"]: dict(r) for r in conn.execute(
            "SELECT r.url, a.id, a.status, a.verdict FROM portal_runs r JOIN assessments a ON a.id = r.assessment_id "
            "WHERE r.username = ? ORDER BY a.created_at", (user["username"],))}
    return {"repo": json.loads(repo["info_json"]), "state": state, "pulls": shape_pulls(pulls, runs)}


def fetch_pulls(full_name: str, state: str) -> list[dict[str, Any]]:
    """The 30 most recently updated pull requests of a repository, read live from GitHub."""
    def fetch() -> list[dict[str, Any]]:
        gateway_route._load_env_file()
        client = gateway_route.make_client()
        try:
            return client.get_json(f"/repos/{full_name}/pulls",
                                   {"state": state, "sort": "updated", "direction": "desc", "per_page": 30})
        finally:
            client.close()

    return _github_call(fetch)


def shape_pulls(pulls: list[dict[str, Any]], runs: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    """GitHub's pull-request records, trimmed, with the latest run of each (runs: url -> run)."""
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
    return out


@router.delete("/repos/{repo_id}")
def disconnect_repo(repo_id: str, user: dict[str, Any] = Depends(current_user),
                    storage: StorageEngine = Depends(get_storage)) -> dict[str, bool]:
    _own_repo(storage, repo_id, user["username"])
    with storage.connection() as conn:
        conn.execute("DELETE FROM portal_repos WHERE id = ? AND username = ?", (repo_id, user["username"]))
    return {"ok": True}


# --------------------------------------------------------------------------- account, dashboard, contact


class ProfileRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=80)


@router.post("/profile")
def update_profile(req: ProfileRequest, user: dict[str, Any] = Depends(current_user),
                   storage: StorageEngine = Depends(get_storage)) -> dict[str, Any]:
    name = req.name.strip()
    if not name:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Name cannot be empty.")
    with storage.connection() as conn:
        conn.execute("UPDATE portal_users SET name = ? WHERE username = ?", (name, user["username"]))
    return {"username": user["username"], "name": name}


class PasswordRequest(BaseModel):
    current: str = Field(..., min_length=1, max_length=200)
    new: str = Field(..., min_length=8, max_length=200)


@router.post("/password")
def change_password(req: PasswordRequest, response: Response, user: dict[str, Any] = Depends(current_user),
                    storage: StorageEngine = Depends(get_storage)) -> dict[str, bool]:
    with storage.connection() as conn:
        row = conn.execute("SELECT * FROM portal_users WHERE username = ?", (user["username"],)).fetchone()
        if not hmac.compare_digest(row["pw_hash"], _hash_password(req.current, row["salt"])):
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Your current password is wrong.")
        salt = secrets.token_hex(16)
        conn.execute("UPDATE portal_users SET pw_hash = ?, salt = ? WHERE username = ?",
                     (_hash_password(req.new, salt), salt, user["username"]))
        # Every older session ends; this browser gets a fresh one below.
        conn.execute("DELETE FROM portal_sessions WHERE username = ?", (user["username"],))
    _start_session(storage, user["username"], response)
    return {"ok": True}


@router.get("/stats")
def stats(user: dict[str, Any] = Depends(current_user), storage: StorageEngine = Depends(get_storage)) -> dict[str, Any]:
    with storage.connection() as conn:
        rows = [dict(r) for r in conn.execute(
            "SELECT a.status, a.verdict, a.duration_ms, t.raw_tokens, t.retained_tokens "
            "FROM portal_runs r JOIN assessments a ON a.id = r.assessment_id "
            "LEFT JOIN token_metrics t ON t.assessment_id = a.id WHERE r.username = ?",
            (user["username"],))]
        repos = conn.execute("SELECT COUNT(*) AS n FROM portal_repos WHERE username = ?", (user["username"],)).fetchone()["n"]
    done = [r for r in rows if r["status"] == "COMPLETED"]
    verdicts = {v: sum(1 for r in done if r["verdict"] == v) for v in ("ACCEPT", "REJECT", "ABSTAIN")}
    durations = [r["duration_ms"] for r in done if r["duration_ms"]]
    raw = sum(r["raw_tokens"] or 0 for r in done if r["raw_tokens"])
    kept = sum(r["retained_tokens"] or 0 for r in done if r["raw_tokens"])
    return {
        "runs": len(rows), "completed": len(done),
        "running": sum(1 for r in rows if r["status"] in ("PENDING", "RUNNING")),
        "failed": sum(1 for r in rows if r["status"] == "FAILED"),
        "verdicts": verdicts, "repos": repos,
        "avg_duration_ms": round(sum(durations) / len(durations)) if durations else None,
        "raw_tokens": raw, "retained_tokens": kept,
        "token_reduction_pct": round(100 * (1 - kept / raw), 1) if raw else None,
    }


class ContactRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=80)
    email: str = Field(..., min_length=5, max_length=120)
    subject: str = Field(default="", max_length=120)
    message: str = Field(..., min_length=10, max_length=4000)


EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
CONTACT_LIMIT_PER_HOUR = 5


@router.post("/contact", status_code=status.HTTP_201_CREATED)
def contact(req: ContactRequest, request: Request, storage: StorageEngine = Depends(get_storage)) -> dict[str, Any]:
    """Stored in this installation's database only; nothing is e-mailed anywhere."""
    _ensure_tables(storage)
    email = req.email.strip()
    if not EMAIL.match(email):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Enter a valid email address.")
    client = access.client_ip(request)
    since = (_now() - timedelta(hours=1)).isoformat()
    with storage.connection() as conn:
        recent = conn.execute("SELECT COUNT(*) AS n FROM portal_messages WHERE client = ? AND created_at > ?",
                              (client, since)).fetchone()["n"]
        if recent >= CONTACT_LIMIT_PER_HOUR:
            raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many messages from here. Try again in an hour.")
        cur = conn.execute(
            "INSERT INTO portal_messages (name, email, subject, message, client, created_at) VALUES (?,?,?,?,?,?)",
            (req.name.strip(), email, req.subject.strip(), req.message.strip(), client, _now().isoformat()))
    return {"id": cur.lastrowid, "ok": True}


def _require_admin(user: dict[str, Any]) -> None:
    if not access.is_admin(user["username"]):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only this server's admins can read contact messages.")


@router.get("/messages")
def list_messages(user: dict[str, Any] = Depends(current_user), storage: StorageEngine = Depends(get_storage)) -> list[dict[str, Any]]:
    # v4.1 stage D: anyone may sign up, so the inbox (names and e-mail addresses) is for admins only.
    _require_admin(user)
    with storage.connection() as conn:
        rows = conn.execute("SELECT id, name, email, subject, message, created_at, read FROM portal_messages "
                            "ORDER BY id DESC LIMIT 200").fetchall()
    return [dict(r) for r in rows]


@router.post("/messages/{message_id}/read")
def mark_read(message_id: int, user: dict[str, Any] = Depends(current_user),
              storage: StorageEngine = Depends(get_storage)) -> dict[str, bool]:
    _require_admin(user)
    with storage.connection() as conn:
        n = conn.execute("UPDATE portal_messages SET read = 1 WHERE id = ?", (message_id,)).rowcount
    if not n:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such message.")
    return {"ok": True}


# --------------------------------------------------------------------------- the website


@page_router.get("/", include_in_schema=False)
def site_page() -> FileResponse:
    return FileResponse(str(PAGE), headers={"Cache-Control": "no-store"})


@page_router.get("/portal", include_in_schema=False)
@page_router.get("/portal/{_rest:path}", include_in_schema=False)
def old_portal_link(_rest: str = "") -> RedirectResponse:
    return RedirectResponse("/#/dashboard", status_code=status.HTTP_307_TEMPORARY_REDIRECT)
