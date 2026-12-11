"""Projects: a shared space with members, repositories, a default budget and all runs started in it.

    GET    /api/portal/projects                            your projects and your role in each
    POST   /api/portal/projects                            create one (you become its owner)
    GET    /api/portal/projects/{id}                       details, members, repositories, shared labels
    PATCH  /api/portal/projects/{id}                       owner: name, description, default budget
    DELETE /api/portal/projects/{id}                       owner: delete (runs stay with whoever started them)
    POST   /api/portal/projects/{id}/members               owner: add an existing account as member or viewer
    PATCH  /api/portal/projects/{id}/members/{username}    owner: change a role
    POST   /api/portal/projects/{id}/owner                 owner: hand the project to another member (you become a member)
    DELETE /api/portal/projects/{id}/members/{username}    owner removes someone, or you leave
    POST   /api/portal/projects/{id}/repos                 owner or member: connect a repository
    DELETE /api/portal/projects/{id}/repos/{repo_id}       owner: disconnect it
    GET    /api/portal/projects/{id}/repos/{repo_id}/pulls  anyone in the project: its pull requests

Who may do what is decided in pinocchio.web.access, nowhere else.
"""

from __future__ import annotations

import hashlib
import json
import secrets
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from pinocchio.core.storage import StorageEngine
from pinocchio.web import access
from pinocchio.web.routes.feedback import summarise
from pinocchio.web.routes.portal import (
    RepoRequest, _github_call, _now, _repo_info, current_user, fetch_pulls, get_storage, github_for, shape_pulls,
)

router = APIRouter(prefix="/portal/projects", tags=["Projects"])
BUDGETS = (500, 1000, 1500, 2000)


class ProjectRequest(BaseModel):
    name: str = Field(..., min_length=1, max_length=80)
    description: str = Field(default="", max_length=500)
    default_budget: int = 1500


class ProjectUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=80)
    description: str | None = Field(default=None, max_length=500)
    default_budget: int | None = None


class MemberRequest(BaseModel):
    username: str = Field(..., min_length=1, max_length=64)
    role: Literal["member", "viewer"] = "member"  # there is exactly one owner


class RoleRequest(BaseModel):
    role: Literal["member", "viewer"]


def _check_budget(value: int | None) -> None:
    if value is not None and value not in BUDGETS:
        raise HTTPException(422, f"default_budget must be one of {BUDGETS}")


def _project(conn: Any, project_id: str) -> dict[str, Any]:
    return dict(conn.execute("SELECT * FROM portal_projects WHERE id = ?", (project_id,)).fetchone())


@router.get("")
def my_projects(user: dict[str, Any] = Depends(current_user),
                storage: StorageEngine = Depends(get_storage)) -> list[dict[str, Any]]:
    with storage.connection() as conn:
        return [dict(r) for r in conn.execute(
            "SELECT p.id, p.name, p.description, p.default_budget, p.owner, m.role, "
            "(SELECT COUNT(*) FROM portal_project_members x WHERE x.project_id = p.id) AS members, "
            "(SELECT COUNT(*) FROM portal_project_runs x WHERE x.project_id = p.id) AS runs "
            "FROM portal_projects p JOIN portal_project_members m ON m.project_id = p.id AND m.username = ? "
            "ORDER BY p.created_at DESC", (user["username"],))]


@router.post("", status_code=status.HTTP_201_CREATED)
def create_project(req: ProjectRequest, user: dict[str, Any] = Depends(current_user),
                   storage: StorageEngine = Depends(get_storage)) -> dict[str, Any]:
    _check_budget(req.default_budget)
    project_id = "prj_" + secrets.token_hex(6)
    now = _now().isoformat()
    with storage.connection() as conn:
        conn.execute("INSERT INTO portal_projects VALUES (?, ?, ?, ?, ?, ?)",
                     (project_id, req.name.strip(), req.description.strip(), user["username"], req.default_budget, now))
        conn.execute("INSERT INTO portal_project_members VALUES (?, ?, 'owner', ?)", (project_id, user["username"], now))
        return {**_project(conn, project_id), "role": "owner"}


@router.get("/{project_id}")
def project_detail(project_id: str, user: dict[str, Any] = Depends(current_user),
                   storage: StorageEngine = Depends(get_storage)) -> dict[str, Any]:
    with storage.connection() as conn:
        role = access.require_role(conn, project_id, user["username"])
        members = [dict(r) for r in conn.execute(
            "SELECT m.username, COALESCE(NULLIF(u.name, ''), m.username) AS name, m.role, m.added_at "
            "FROM portal_project_members m LEFT JOIN portal_users u ON u.username = m.username "
            "WHERE m.project_id = ? ORDER BY CASE m.role WHEN 'owner' THEN 0 WHEN 'member' THEN 1 ELSE 2 END, m.added_at",
            (project_id,))]
        repos = [{"id": r["id"], "added_by": r["added_by"], "added_at": r["added_at"], **json.loads(r["info_json"])}
                 for r in conn.execute("SELECT * FROM portal_project_repos WHERE project_id = ? ORDER BY added_at DESC",
                                       (project_id,))]
        answers = [dict(r) for r in conn.execute(
            "SELECT f.assessment_id, f.username, f.label, a.verdict FROM portal_feedback f "
            "JOIN portal_project_runs p ON p.assessment_id = f.assessment_id "
            "JOIN assessments a ON a.id = f.assessment_id WHERE p.project_id = ?", (project_id,))]
        runs = conn.execute("SELECT COUNT(*) AS n FROM portal_project_runs WHERE project_id = ?", (project_id,)).fetchone()["n"]
        return {**_project(conn, project_id), "role": role, "members": members, "repos": repos, "runs": runs,
                "labels": shared_labels(answers)}


def shared_labels(answers: list[dict[str, Any]]) -> dict[str, Any]:
    """Every member's answer counts once; "disagreements" are runs where members answered yes and no.

    Example: on run X Anurag says real fix and Pankaj says not -> 2 answers, 1 disagreement.
    """
    out = summarise(answers)
    by_run: dict[str, set[str]] = {}
    for a in answers:
        if a["label"] in ("real_fix", "not_real_fix"):
            by_run.setdefault(a["assessment_id"], set()).add(a["label"])
    out["runs_labelled"] = len({a["assessment_id"] for a in answers})
    out["disagreements"] = sum(1 for labels in by_run.values() if len(labels) > 1)
    out["people"] = len({a["username"] for a in answers})
    return out


@router.patch("/{project_id}")
def update_project(project_id: str, req: ProjectUpdate, user: dict[str, Any] = Depends(current_user),
                   storage: StorageEngine = Depends(get_storage)) -> dict[str, Any]:
    _check_budget(req.default_budget)
    with storage.connection() as conn:
        access.require_role(conn, project_id, user["username"], ("owner",))
        for field in ("name", "description", "default_budget"):
            value = getattr(req, field)
            if value is not None:
                conn.execute(f"UPDATE portal_projects SET {field} = ? WHERE id = ?",  # field is from the fixed list above
                             (value.strip() if isinstance(value, str) else value, project_id))
        return _project(conn, project_id)


@router.delete("/{project_id}")
def delete_project(project_id: str, user: dict[str, Any] = Depends(current_user),
                   storage: StorageEngine = Depends(get_storage)) -> dict[str, bool]:
    with storage.connection() as conn:
        access.require_role(conn, project_id, user["username"], ("owner",))
        for table, column in (("portal_project_runs", "project_id"), ("portal_project_repos", "project_id"),
                              ("portal_project_members", "project_id"), ("portal_projects", "id")):
            conn.execute(f"DELETE FROM {table} WHERE {column} = ?", (project_id,))  # fixed table names
    return {"deleted": True}


@router.post("/{project_id}/members", status_code=status.HTTP_201_CREATED)
def add_member(project_id: str, req: MemberRequest, user: dict[str, Any] = Depends(current_user),
               storage: StorageEngine = Depends(get_storage)) -> dict[str, Any]:
    name = req.username.strip().lower()
    with storage.connection() as conn:
        access.require_role(conn, project_id, user["username"], ("owner",))
        if not conn.execute("SELECT 1 FROM portal_users WHERE username = ?", (name,)).fetchone():
            raise HTTPException(status.HTTP_404_NOT_FOUND,
                                f"No account called {name!r} on this server. They need to sign up first.")
        if access.project_role(conn, project_id, name):
            raise HTTPException(status.HTTP_409_CONFLICT, f"{name} is already in this project.")
        conn.execute("INSERT INTO portal_project_members VALUES (?, ?, ?, ?)", (project_id, name, req.role, _now().isoformat()))
    return {"username": name, "role": req.role}


@router.patch("/{project_id}/members/{username}")
def change_role(project_id: str, username: str, req: RoleRequest, user: dict[str, Any] = Depends(current_user),
                storage: StorageEngine = Depends(get_storage)) -> dict[str, Any]:
    username = username.strip().lower()
    with storage.connection() as conn:
        access.require_role(conn, project_id, user["username"], ("owner",))
        current = access.project_role(conn, project_id, username)
        if current is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, f"{username} is not in this project.")
        if current == "owner":
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "The owner's role cannot be changed.")
        conn.execute("UPDATE portal_project_members SET role = ? WHERE project_id = ? AND username = ?",
                     (req.role, project_id, username))
    return {"username": username, "role": req.role}


class OwnerRequest(BaseModel):
    username: str = Field(..., min_length=1, max_length=64)


@router.post("/{project_id}/owner")
def hand_over(project_id: str, req: OwnerRequest, user: dict[str, Any] = Depends(current_user),
              storage: StorageEngine = Depends(get_storage)) -> dict[str, Any]:
    """The owner makes another person in the project the owner and stays on as a member.
    Needed before the owner can delete their account (v4.1 stage D)."""
    new_owner = req.username.strip().lower()
    with storage.connection() as conn:
        access.require_role(conn, project_id, user["username"], ("owner",))
        if new_owner == user["username"]:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "You are already the owner.")
        if access.project_role(conn, project_id, new_owner) is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, f"{new_owner} is not in this project.")
        conn.execute("UPDATE portal_project_members SET role = 'member' WHERE project_id = ? AND username = ?",
                     (project_id, user["username"]))
        conn.execute("UPDATE portal_project_members SET role = 'owner' WHERE project_id = ? AND username = ?",
                     (project_id, new_owner))
        conn.execute("UPDATE portal_projects SET owner = ? WHERE id = ?", (new_owner, project_id))
    return {"owner": new_owner}


@router.delete("/{project_id}/members/{username}")
def remove_member(project_id: str, username: str, user: dict[str, Any] = Depends(current_user),
                  storage: StorageEngine = Depends(get_storage)) -> dict[str, bool]:
    username = username.strip().lower()
    with storage.connection() as conn:
        mine = access.require_role(conn, project_id, user["username"])
        leaving = username == user["username"]
        if not leaving and mine != "owner":
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Only the owner can remove other people.")
        target = access.project_role(conn, project_id, username)
        if target is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, f"{username} is not in this project.")
        if target == "owner":
            raise HTTPException(status.HTTP_400_BAD_REQUEST,
                                "The owner cannot leave or be removed; delete the project instead.")
        conn.execute("DELETE FROM portal_project_members WHERE project_id = ? AND username = ?", (project_id, username))
    return {"removed": True}


@router.post("/{project_id}/repos", status_code=status.HTTP_201_CREATED)
def add_repo(project_id: str, req: RepoRequest, user: dict[str, Any] = Depends(current_user),
             storage: StorageEngine = Depends(get_storage)) -> dict[str, Any]:
    from pinocchio.ingest.github.links import parse_repo_link

    with storage.connection() as conn:
        access.require_role(conn, project_id, user["username"], access.CAN_RUN)
    ref = _github_call(lambda: parse_repo_link(req.url))
    with github_for(user, storage):
        info = _github_call(lambda: _repo_info(f"{ref.owner}/{ref.repo}"))
    repo_id = "pr_" + hashlib.sha256(f"{project_id}:{info['full_name'].lower()}".encode()).hexdigest()[:12]
    with storage.connection() as conn:
        conn.execute("INSERT INTO portal_project_repos VALUES (?, ?, ?, ?, ?, ?) "
                     "ON CONFLICT(id) DO UPDATE SET info_json = excluded.info_json",
                     (repo_id, project_id, info["full_name"], json.dumps(info), user["username"], _now().isoformat()))
    return {"id": repo_id, **info}


def _project_repo(conn: Any, project_id: str, repo_id: str) -> dict[str, Any]:
    row = conn.execute("SELECT * FROM portal_project_repos WHERE id = ? AND project_id = ?", (repo_id, project_id)).fetchone()
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No such repository in this project.")
    return dict(row)


@router.delete("/{project_id}/repos/{repo_id}")
def remove_repo(project_id: str, repo_id: str, user: dict[str, Any] = Depends(current_user),
                storage: StorageEngine = Depends(get_storage)) -> dict[str, bool]:
    with storage.connection() as conn:
        access.require_role(conn, project_id, user["username"], ("owner",))
        _project_repo(conn, project_id, repo_id)
        conn.execute("DELETE FROM portal_project_repos WHERE id = ?", (repo_id,))
    return {"removed": True}


@router.get("/{project_id}/repos/{repo_id}/pulls")
def project_repo_pulls(project_id: str, repo_id: str, state: str = "open", user: dict[str, Any] = Depends(current_user),
                       storage: StorageEngine = Depends(get_storage)) -> dict[str, Any]:
    if state not in ("open", "closed", "all"):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "state must be open, closed or all")
    with storage.connection() as conn:
        role = access.require_role(conn, project_id, user["username"])
        repo = _project_repo(conn, project_id, repo_id)
        project = _project(conn, project_id)
    with github_for(user, storage):
        pulls = fetch_pulls(repo["full_name"], state)
    with storage.connection() as conn:  # the project's latest run of each pull request, by anyone in it
        runs = {r["url"]: dict(r) for r in conn.execute(
            "SELECT r.url, a.id, a.status, a.verdict FROM portal_runs r JOIN assessments a ON a.id = r.assessment_id "
            "JOIN portal_project_runs p ON p.assessment_id = r.assessment_id WHERE p.project_id = ? "
            "ORDER BY a.created_at", (project_id,))}
    return {"repo": json.loads(repo["info_json"]), "state": state, "pulls": shape_pulls(pulls, runs),
            "role": role, "project_id": project_id, "project_name": project["name"],
            "default_budget": project["default_budget"]}
