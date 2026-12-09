"""GitHub gateway in the web app (v3): paste a PR or commit link, get an assessment.

    POST /api/gateway/fetch   {"url": "https://github.com/OWNER/REPO/pull/12", ...}
    GET  /api/gateway/status  GitHub token and model server: configured or not

The gateway does the fetching (`pinocchio.ingest.github`), `gateway/bridge.py` turns the
result into a repository + assessment, and the normal 8-stage pipeline runs on it.
Every fetch is also saved as JSON under data/gateway/ so it can be replayed offline.
"""

from __future__ import annotations

import hashlib
import uuid
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
from typing import Any, Iterator, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, status
from pydantic import BaseModel, Field

from pinocchio.core.pipeline import AssessmentExecutionService, _load_env_file, build_jury_llm
from pinocchio.core.errors import (
    GatewayError,
    GitHubAuthError,
    GitHubNotFound,
    GitHubRateLimited,
    InvalidGitHubLink,
)
from pinocchio.web import auth
from pinocchio.ingest.github.bridge import (
    ci_status_from_checks,
    language_counts,
    select_context_files,
    write_bundle_files,
)
from pinocchio.ingest.github.client import GitHubClient
from pinocchio.ingest.github.fetch import Gateway
from pinocchio.ingest.github.snapshot import list_files
from pinocchio.ingest.github.store import save_result
from pinocchio.core.paths import data_dir
from pinocchio.core.storage import StorageEngine
from pinocchio.budget.tokenizer import tokenizer_status

router = APIRouter(prefix="/gateway", tags=["GitHub Gateway"])


def get_storage() -> StorageEngine:
    return StorageEngine.get_instance()


_AS_USER: ContextVar[str | None] = ContextVar("pinocchio_github_user_token", default=None)


@contextmanager
def github_as(token: str | None) -> Iterator[None]:
    """GitHub calls inside this block use this person's token (v4.1 sign-in with GitHub).

    None keeps the server's own token (.env or `pinocchio login`), as before.
    """
    mark = _AS_USER.set(token)
    try:
        yield
    finally:
        _AS_USER.reset(mark)


def make_client() -> GitHubClient:
    """A GitHub client: the signed-in person's token if set by github_as, else the saved/env token.
    A function so tests can swap in a fake."""
    user_token = _AS_USER.get()
    if user_token:
        return GitHubClient(user_token)
    source = auth.resolve_token()
    return GitHubClient(source.token if source else None)


class GatewayFetchRequest(BaseModel):
    url: str = Field(..., min_length=10, description="GitHub pull-request or commit link")
    token_budget: int = Field(default=2000, ge=100, le=16000)
    config_name: Optional[str] = None
    project_id: Optional[str] = None
    snapshot: bool = Field(default=True, description="download the whole project at the base commit")
    execute: bool = Field(default=True, description="run the pipeline right away")
    max_context_files: int = Field(default=40, ge=1, le=400)


@router.post("/fetch", status_code=status.HTTP_201_CREATED)
def fetch_from_github(
    req: GatewayFetchRequest,
    background_tasks: BackgroundTasks,
    storage: StorageEngine = Depends(get_storage),
) -> dict[str, Any]:
    _load_env_file()
    try:
        gateway = Gateway(make_client())
        result = gateway.fetch(req.url)
        if req.snapshot:
            result = gateway.attach_snapshot(result, data_dir() / "repos")
    except InvalidGitHubLink as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    except GitHubNotFound as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except GitHubAuthError as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, str(exc)) from exc
    except GitHubRateLimited as exc:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, str(exc)) from exc
    except GatewayError as exc:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(exc)) from exc

    saved = save_result(result, data_dir() / "gateway")
    instance, bundle = result.instance, result.bundle
    repo_id = f"repo_{uuid.uuid4().hex[:12]}"

    if result.snapshot_dir:
        storage_path = Path(result.snapshot_dir)
        selection = select_context_files(result, list_files(storage_path), req.max_context_files)
        manifest, reasons, truncated = selection.files, selection.reasons, selection.truncated
        context_source = "snapshot"
    else:
        storage_path = data_dir() / "repositories" / repo_id
        manifest = write_bundle_files(result, storage_path)
        reasons = {p: "file from the gateway bundle (no snapshot)" for p in manifest}
        truncated, context_source = False, "bundle_only"

    total_bytes = sum((storage_path / p).stat().st_size for p in manifest if (storage_path / p).is_file())
    storage.create_repository(
        repo_id=repo_id,
        name=instance.repo_url.rstrip("/").split("github.com/")[-1],
        source_type="git",
        storage_path=str(storage_path),
        file_count=len(manifest),
        total_bytes=total_bytes,
        languages=language_counts(manifest),
        files_manifest=manifest,
    )

    ci_status = ci_status_from_checks(bundle.ci_checks)
    title = str(instance.metadata.get("pr_title") or instance.instance_id)
    assessment_id = f"asm_{uuid.uuid4().hex[:12]}"
    created = storage.create_assessment(
        assessment_id=assessment_id,
        title=f"[GitHub] {title}"[:200],
        patch_diff=instance.patch_diff,
        patch_hash=hashlib.sha256(instance.patch_diff.encode("utf-8")).hexdigest(),
        project_id=req.project_id,
        repository_id=repo_id,
        issue_text=instance.issue_text,
        token_budget=req.token_budget,
        config_name=req.config_name or "C_semantic_knapsack_lossless",
        ci_status=ci_status,
    )
    if req.project_id:
        storage.update_project(req.project_id, repo_id=repo_id)
    if req.execute:
        background_tasks.add_task(AssessmentExecutionService(storage).run_assessment_async, assessment_id)

    return {
        "assessment": created,
        "repository_id": repo_id,
        "instance_id": instance.instance_id,
        "base_commit": instance.base_commit,
        "ci_status": ci_status,
        "ci_checks": len(bundle.ci_checks),
        "context_source": context_source,
        "context_files": [{"path": p, "reason": reasons.get(p, "")} for p in manifest],
        "context_truncated": truncated,
        "warnings": list(bundle.warnings),
        "github_api_calls": result.api_calls,
        "authenticated": result.authenticated,
        "saved_fetch": saved.name,
    }


@router.get("/status")
def gateway_status() -> dict[str, Any]:
    _load_env_file()
    try:
        source = auth.resolve_token()
        github = {"token": bool(source), "origin": source.origin if source else None}
    except GatewayError as exc:
        github = {"token": False, "error": str(exc)}
    _llm, llm_status = build_jury_llm()
    return {"github": github, "llm": llm_status, "tokenizer": tokenizer_status()}
