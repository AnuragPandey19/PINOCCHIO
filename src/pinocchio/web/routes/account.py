"""Your own account: sign-in activity, and deleting your account and data (v4.1 stage D).

    GET    /api/portal/activity   your sign-in activity, newest first (last 90 days, at most 200 lines)
    DELETE /api/portal/account    {"confirm": "<your username>", "password": "..."} delete your account

What deleting removes, all from this server's database: your account, sessions, linked GitHub
account (its stored token), sign-in activity, connected repositories, labels, project memberships,
projects you own alone, and the runs you started outside projects, with everything they stored.

What it keeps: runs you started inside a project that other people are still in. The project keeps
them (and their verdicts); the starter is shown as a deleted user.

What it refuses (409): while you own a project that has other people in it (make one of them the
owner, or delete the project, first), and while one of your runs is still waiting or running.

Not covered: copies of repository code that runs downloaded to the server's cache folders
(data/repos, data/gateway). They are code, not account data, and other runs may share them.
"""

from __future__ import annotations

import hmac
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, Field

from pinocchio.core.storage import StorageEngine
from pinocchio.web import access
from pinocchio.web.routes.portal import (
    COOKIE, LOGIN_FAILS_PER_NAME, LOGIN_WINDOW_MINUTES, _hash_password, _note, _recent, current_user, get_storage,
)

router = APIRouter(prefix="/portal", tags=["Account"])

DELETED_USER = "(deleted)"
"""Shown as the starter of kept project runs. Cannot be a real username (parentheses are not allowed)."""

RUN_TABLES = ("execution_traces", "evidence_items", "token_metrics", "jury_opinions", "run_owners",
              "portal_feedback", "portal_project_runs", "portal_runs")
"""Everything stored per run, besides the assessments row itself (fixed names, never user input)."""


@router.get("/activity")
def my_activity(user: dict[str, Any] = Depends(current_user),
                storage: StorageEngine = Depends(get_storage)) -> dict[str, Any]:
    with storage.connection() as conn:
        rows = conn.execute("SELECT event, address, browser, at FROM portal_activity WHERE username = ? "
                            "ORDER BY id DESC LIMIT 200", (user["username"],)).fetchall()
    return {"days_kept": access.ACTIVITY_DAYS, "events": [dict(r) for r in rows]}


class DeleteRequest(BaseModel):
    confirm: str = Field(..., min_length=1, max_length=64)
    password: str = Field(default="", max_length=200)


def _delete_run(conn: Any, run_id: str) -> None:
    for table in RUN_TABLES:
        conn.execute(f"DELETE FROM {table} WHERE assessment_id = ?", (run_id,))
    conn.execute("DELETE FROM assessments WHERE id = ?", (run_id,))


@router.delete("/account")
def delete_account(req: DeleteRequest, request: Request, response: Response,
                   user: dict[str, Any] = Depends(current_user),
                   storage: StorageEngine = Depends(get_storage)) -> dict[str, Any]:
    username = user["username"]
    if req.confirm.strip().lower() != username:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Type your username exactly to confirm.")
    name_key = "login:" + username
    with storage.connection() as conn:
        row = conn.execute("SELECT pw_hash, salt FROM portal_users WHERE username = ?", (username,)).fetchone()
        if row["pw_hash"]:  # a password account proves it is really them; GitHub-only accounts have none
            if _recent(conn, name_key, LOGIN_WINDOW_MINUTES) >= LOGIN_FAILS_PER_NAME:
                raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS,
                                    f"Too many wrong passwords. Try again in {LOGIN_WINDOW_MINUTES} minutes.")
            if not hmac.compare_digest(row["pw_hash"], _hash_password(req.password, row["salt"])):
                _note(conn, name_key)
                raise HTTPException(status.HTTP_400_BAD_REQUEST, "Your password is wrong.")

        owned = conn.execute(
            "SELECT p.id, p.name, (SELECT COUNT(*) FROM portal_project_members m WHERE m.project_id = p.id) AS people "
            "FROM portal_projects p WHERE p.owner = ?", (username,)).fetchall()
        shared = [r["name"] for r in owned if r["people"] > 1]
        if shared:
            raise HTTPException(status.HTTP_409_CONFLICT,
                                "You own projects that other people are in: " + ", ".join(shared) + ". Make one of "
                                "them the owner (project page, People tab) or delete the project, then try again.")
        waiting = conn.execute(
            "SELECT COUNT(*) AS n FROM portal_runs r JOIN assessments a ON a.id = r.assessment_id "
            "WHERE r.username = ? AND a.status IN ('PENDING', 'RUNNING')", (username,)).fetchone()["n"]
        if waiting:
            raise HTTPException(status.HTTP_409_CONFLICT,
                                f"{waiting} of your runs are still waiting or running. Delete your account once they finish.")

        for p in owned:  # projects you own alone go with you
            for table, column in (("portal_project_runs", "project_id"), ("portal_project_repos", "project_id"),
                                  ("portal_project_members", "project_id"), ("portal_projects", "id")):
                conn.execute(f"DELETE FROM {table} WHERE {column} = ?", (p["id"],))

        runs = conn.execute(
            "SELECT r.assessment_id, p.id AS project_id FROM portal_runs r "
            "LEFT JOIN portal_project_runs l ON l.assessment_id = r.assessment_id "
            "LEFT JOIN portal_projects p ON p.id = l.project_id "
            "WHERE r.username = ?", (username,)).fetchall()
        kept = 0
        for run in runs:
            if run["project_id"]:  # still in a project with other people: the project keeps it
                conn.execute("UPDATE portal_runs SET username = ? WHERE assessment_id = ?",
                             (DELETED_USER, run["assessment_id"]))
                kept += 1
            else:
                _delete_run(conn, run["assessment_id"])

        for table in ("portal_feedback", "portal_project_members", "portal_repos", "portal_github",
                      "portal_oauth_states", "portal_activity", "portal_sessions", "portal_users"):
            conn.execute(f"DELETE FROM {table} WHERE username = ?", (username,))
        conn.execute("DELETE FROM portal_throttle WHERE key = ?", (name_key,))

    response.delete_cookie(COOKIE, path="/")
    return {"deleted": True, "runs_deleted": len(runs) - kept, "runs_kept_in_projects": kept}
