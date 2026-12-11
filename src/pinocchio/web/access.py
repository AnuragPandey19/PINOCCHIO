"""Who may see and do what: one place for every project and run permission.

A run started outside a project belongs to the person who started it, and only they see it.
A run started in a project is seen by every member of that project:

    role      view project runs   start runs, label   add repositories   manage members, settings
    owner           yes                 yes                 yes                  yes
    member          yes                 yes                 yes                  no (may leave)
    viewer          yes                 no                  no                   no (may leave)

Anyone else gets "No such run" / "No such project", exactly as if it did not exist, so
the answer never reveals that something is there.
"""

from __future__ import annotations

import os
from typing import Any

from fastapi import HTTPException, Request, status

ROLES = ("owner", "member", "viewer")
CAN_RUN = ("owner", "member")

TABLES = """
CREATE TABLE IF NOT EXISTS portal_projects (
    id TEXT PRIMARY KEY, name TEXT NOT NULL, description TEXT NOT NULL DEFAULT '',
    owner TEXT NOT NULL, default_budget INTEGER NOT NULL DEFAULT 1500, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS portal_project_members (
    project_id TEXT NOT NULL, username TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('owner', 'member', 'viewer')),
    added_at TEXT NOT NULL, PRIMARY KEY (project_id, username));
CREATE TABLE IF NOT EXISTS portal_project_repos (
    id TEXT PRIMARY KEY, project_id TEXT NOT NULL, full_name TEXT NOT NULL, info_json TEXT NOT NULL DEFAULT '{}',
    added_by TEXT NOT NULL, added_at TEXT NOT NULL, UNIQUE (project_id, full_name));
CREATE TABLE IF NOT EXISTS portal_project_runs (
    assessment_id TEXT PRIMARY KEY, project_id TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS portal_github (
    username TEXT PRIMARY KEY, github_id INTEGER NOT NULL UNIQUE, login TEXT NOT NULL, name TEXT NOT NULL DEFAULT '',
    avatar_url TEXT NOT NULL DEFAULT '', token_enc TEXT NOT NULL, token_expires_at TEXT,
    refresh_enc TEXT, refresh_expires_at TEXT, linked_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS portal_oauth_states (
    state_hash TEXT PRIMARY KEY, mode TEXT NOT NULL, username TEXT, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS portal_throttle (key TEXT NOT NULL, at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS portal_throttle_key ON portal_throttle (key, at);
CREATE TABLE IF NOT EXISTS portal_activity (
    id INTEGER PRIMARY KEY AUTOINCREMENT, username TEXT NOT NULL, event TEXT NOT NULL,
    address TEXT NOT NULL DEFAULT '', browser TEXT NOT NULL DEFAULT '', at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS portal_activity_user ON portal_activity (username, at);
"""


# --------------------------------------------------------------------------- sign-in activity (v4.1 stage D)

ACTIVITY_DAYS = 90
ACTIVITY_EVENTS = ("signed_up", "signed_in", "signed_in_github", "sign_in_failed", "signed_out", "password_changed")


def record(conn: Any, username: str, event: str, request: Request | None) -> None:
    """One line in this person's sign-in activity (they see only their own). Older than 90 days is dropped."""
    from datetime import UTC, datetime, timedelta

    assert event in ACTIVITY_EVENTS, event
    now = datetime.now(UTC)
    address = client_ip(request) if request is not None else ""
    browser = (request.headers.get("user-agent", "") if request is not None else "")[:200]
    conn.execute("DELETE FROM portal_activity WHERE at < ?", ((now - timedelta(days=ACTIVITY_DAYS)).isoformat(),))
    conn.execute("INSERT INTO portal_activity (username, event, address, browser, at) VALUES (?,?,?,?,?)",
                 (username, event, address, browser, now.isoformat()))


# --------------------------------------------------------------------------- server-wide settings (v4.1 stage D)

ADMINS_ENV = "PINOCCHIO_ADMINS"
"""Comma-separated usernames of this server's admins (whoever runs it). Admins have no run limit.
Nobody is an admin by default."""
TRUST_PROXY_ENV = "PINOCCHIO_TRUST_PROXY"
"""1 only when a reverse proxy (Docker, nginx, Cloudflare) sits in front: then the visitor's address
is read from X-Forwarded-For. Without a proxy that header is typed by the visitor, so it is ignored."""


def env(name: str) -> str:
    """A setting from the environment or PINOCCHIO/.env (loaded on first use; never in tests)."""
    from pinocchio.core.pipeline import _load_env_file  # imported here: pipeline is heavy

    _load_env_file()
    return os.environ.get(name, "").strip()


def _on(name: str) -> bool:
    return env(name).lower() in {"1", "true", "yes"}


def admins() -> set[str]:
    return {u.strip().lower() for u in env(ADMINS_ENV).split(",") if u.strip()}


def is_admin(username: str) -> bool:
    return username.lower() in admins()


def client_ip(request: Request) -> str:
    """The visitor's address, for per-address limits (sign-in attempts, sign-ups)."""
    if _on(TRUST_PROXY_ENV):
        forwarded = request.headers.get("x-forwarded-for", "")
        if forwarded:
            return forwarded.split(",")[0].strip()[:64]
    return request.client.host if request.client else ""


def cookie_secure() -> bool:
    """Cookies are marked Secure (sent over HTTPS only) when the server's public address is https."""
    return env("PINOCCHIO_PUBLIC_URL").lower().startswith("https://")


def project_role(conn: Any, project_id: str, username: str) -> str | None:
    row = conn.execute("SELECT role FROM portal_project_members WHERE project_id = ? AND username = ?",
                       (project_id, username)).fetchone()
    return row["role"] if row else None


def require_role(conn: Any, project_id: str, username: str, allowed: tuple[str, ...] = ROLES) -> str:
    """The person's role in the project, or 404 if they are not in it, or 403 if the role is too low."""
    role = project_role(conn, project_id, username)
    if role is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such project.")
    if role not in allowed:
        raise HTTPException(status.HTTP_403_FORBIDDEN,
                            f"Your role in this project is {role}; this needs {' or '.join(allowed)}.")
    return role


def run_access(conn: Any, assessment_id: str, username: str) -> dict[str, Any]:
    """Who the run belongs to and what this person may do with it. 404 if they may not see it.

    Returns {"run": portal_runs row, "project_id": str|None, "role": "starter"|owner|member|viewer,
             "can_label": bool}.
    """
    run = conn.execute("SELECT * FROM portal_runs WHERE assessment_id = ?", (assessment_id,)).fetchone()
    if run is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such run.")
    link = conn.execute("SELECT project_id FROM portal_project_runs WHERE assessment_id = ?", (assessment_id,)).fetchone()
    project_id = link["project_id"] if link else None
    role = project_role(conn, project_id, username) if project_id else None
    if run["username"] == username:
        return {"run": dict(run), "project_id": project_id, "role": role or "starter",
                "can_label": role != "viewer"}
    if role is None:  # someone else's private run, or a project this person is not in
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such run.")
    return {"run": dict(run), "project_id": project_id, "role": role, "can_label": role in CAN_RUN}
