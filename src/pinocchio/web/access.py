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

from typing import Any

from fastapi import HTTPException, status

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
"""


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
