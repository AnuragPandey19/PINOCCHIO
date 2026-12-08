"""Scanning a whole repository: what in it can be verified?

Owner: Anurag (`gateway/`).

A repository link is not one change, so there is nothing to verify in it directly.
Using the exam analogy: the bug is the QUESTION, a patch is the student's ANSWER,
tests and CI are the MARKING SCHEME. A scan collects the whole textbook and lists
every answer sheet that is waiting to be marked:

    pull requests     -> each one is a patch: verifiable now
    failed CI runs    -> the commit CI failed on is a patch: verifiable now
    open issues       -> a question with no answer yet: listed, NOT verifiable
                         until someone writes a fix (a PR or a patch file)

It also downloads the whole project (one request, see `snapshot.py`) and reports
what evidence the project can offer at all: does it have tests? does it run CI?

Cost: six GitHub requests, however large the repository.

Scope note: CI status here comes from GitHub Actions only, for the most recent 100
runs. That is enough for an overview; a full `fetch` of one change reads every CI
system GitHub knows about.
"""

from __future__ import annotations

import dataclasses
import json
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any

from pinocchio.core.errors import GatewayError, GitHubNotFound, GitHubRequestFailed
from pinocchio.ingest.github.client import GitHubClient, quote_path
from pinocchio.ingest.github.links import parse_repo_link
from pinocchio.ingest.github.selection import is_test_path, select_ci_files
from pinocchio.ingest.github.snapshot import download_snapshot, list_files

_FAILED = frozenset({"failure", "timed_out", "startup_failure"})
_OK = frozenset({"success", "skipped", "neutral"})


@dataclass(frozen=True)
class PullSummary:
    number: int
    title: str
    state: str
    """"open", "merged" or "closed" (closed without merging)."""
    draft: bool
    head_sha: str
    ci: str
    """"passed", "failed", "running", "cancelled", "no CI" or "not in recent runs"."""
    url: str


@dataclass(frozen=True)
class FailedRun:
    workflow: str
    branch: str
    event: str
    """What started the run: "push", "pull_request", "schedule", ..."""
    commit: str
    pull_requests: tuple[int, ...]
    url: str
    created_at: str


@dataclass(frozen=True)
class IssueSummary:
    number: int
    title: str
    labels: tuple[str, ...]
    is_bug: bool
    url: str


@dataclass(frozen=True)
class ProjectOverview:
    files: int
    test_files: int
    ci_files: tuple[str, ...]
    top_extensions: tuple[tuple[str, int], ...]


@dataclass(frozen=True)
class ScanResult:
    repo_url: str
    default_branch: str
    head_commit: str
    description: str
    private: bool
    pulls: tuple[PullSummary, ...]
    failed_runs: tuple[FailedRun, ...]
    issues: tuple[IssueSummary, ...]
    overview: ProjectOverview | None
    snapshot_dir: str | None
    warnings: tuple[str, ...]
    scanned_at: str
    api_calls: int


def scan_repository(
    client: GitHubClient, link: str, *, files_root: Path | None, max_items: int = 20
) -> ScanResult:
    """List what in a repository can be verified; download the project if `files_root`."""
    repo = parse_repo_link(link)
    before = client.calls
    warnings: list[str] = []

    info = client.get_json(repo.api)
    branch = str(info["default_branch"])
    head = str(client.get_json(f"{repo.api}/commits/{quote_path(branch)}")["sha"])
    pulls_raw = client.get_json(
        f"{repo.api}/pulls",
        params={"state": "all", "sort": "updated", "direction": "desc", "per_page": max_items},
    )
    runs = _actions_runs(client, repo.api, warnings)
    issues_raw = client.get_json(f"{repo.api}/issues", params={"state": "open", "per_page": 50})

    by_commit: dict[str, list[dict[str, Any]]] = {}
    for run in runs:
        by_commit.setdefault(str(run.get("head_sha")), []).append(run)

    pulls = tuple(
        PullSummary(
            number=int(pr["number"]),
            title=str(pr.get("title") or ""),
            state="merged" if pr.get("merged_at") else str(pr.get("state")),
            draft=bool(pr.get("draft")),
            head_sha=str(pr["head"]["sha"]),
            ci=_ci_state(by_commit.get(str(pr["head"]["sha"]), []), any_runs=bool(runs)),
            url=str(pr.get("html_url") or f"{repo.url}/pull/{pr['number']}"),
        )
        for pr in pulls_raw
    )
    # GitHub leaves a run's PR list empty when the PR comes from a fork, so also match
    # the run's commit against the head commits of the pull requests just listed.
    pr_by_head = {pr.head_sha: pr.number for pr in pulls}
    failed = tuple(
        FailedRun(
            workflow=str(run.get("name") or "unnamed workflow"),
            branch=str(run.get("head_branch") or ""),
            event=str(run.get("event") or ""),
            commit=str(run.get("head_sha") or ""),
            pull_requests=_run_pull_requests(run, pr_by_head),
            url=str(run.get("html_url") or ""),
            created_at=str(run.get("created_at") or ""),
        )
        for run in runs
        if run.get("conclusion") in _FAILED
    )[:max_items]
    issues = tuple(
        _issue(item)
        for item in issues_raw
        if "pull_request" not in item  # GitHub's issue list includes PRs; skip them
    )[:max_items]

    overview: ProjectOverview | None = None
    folder: str | None = None
    if files_root is not None:
        try:
            snap = download_snapshot(client, repo, head, files_root)
        except GatewayError as exc:
            warnings.append(f"project files were not downloaded: {exc}")
        else:
            folder = snap.path.as_posix()
            overview = _overview(snap.path)
            if snap.skipped:
                warnings.append(f"{len(snap.skipped)} project file(s) could not be saved locally")

    if not pulls and not failed:
        warnings.append(
            "nothing to verify yet: no pull requests and no failed CI runs. Open a pull "
            "request, or use `pinocchio fetch-patch` with a patch file"
        )
    if overview is not None and overview.test_files == 0:
        warnings.append(
            "the project has no test files — verification will have no test evidence and "
            "must rely on the LLM checks alone"
        )
    if overview is not None and not overview.ci_files and not runs:
        warnings.append("no CI configured — there will be no CI results to use as evidence")

    return ScanResult(
        repo_url=repo.url,
        default_branch=branch,
        head_commit=head,
        description=str(info.get("description") or ""),
        private=bool(info.get("private")),
        pulls=pulls,
        failed_runs=failed,
        issues=issues,
        overview=overview,
        snapshot_dir=folder,
        warnings=tuple(warnings),
        scanned_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
        api_calls=client.calls - before,
    )


def save_scan(result: ScanResult, out_dir: Path) -> Path:
    """Write `<out_dir>/<owner>__<repo>.json` — a record of what the repo looked like."""
    out_dir.mkdir(parents=True, exist_ok=True)
    owner, name = result.repo_url.rstrip("/").split("/")[-2:]
    path = out_dir / f"{owner}__{name}.json"
    payload = {"format": "pinocchio-scan", "format_version": 1, **dataclasses.asdict(result)}
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return path


def _actions_runs(client: GitHubClient, api: str, warnings: list[str]) -> list[dict[str, Any]]:
    try:
        body = client.get_json(f"{api}/actions/runs", params={"per_page": 100})
    except (GitHubNotFound, GitHubRequestFailed) as exc:
        if isinstance(exc, GitHubRequestFailed) and exc.status != 403:
            raise
        warnings.append(f"could not read GitHub Actions runs ({exc})")
        return []
    return list(body.get("workflow_runs") or [])


def _run_pull_requests(run: dict[str, Any], pr_by_head: dict[str, int]) -> tuple[int, ...]:
    listed = tuple(int(p["number"]) for p in run.get("pull_requests") or [])
    if listed:
        return listed
    number = pr_by_head.get(str(run.get("head_sha")))
    return (number,) if number is not None else ()


def _issue(item: dict[str, Any]) -> IssueSummary:
    labels = tuple(str(label.get("name")) for label in item.get("labels") or [])
    return IssueSummary(
        number=int(item["number"]),
        title=str(item.get("title") or ""),
        labels=labels,
        is_bug=any("bug" in label.lower() for label in labels),
        url=str(item.get("html_url") or ""),
    )


def _ci_state(runs: list[dict[str, Any]], *, any_runs: bool) -> str:
    if not runs:
        return "not in recent runs" if any_runs else "no CI"
    conclusions = [run.get("conclusion") for run in runs]
    if any(c in _FAILED for c in conclusions):
        return "failed"
    if any(run.get("status") != "completed" for run in runs):
        return "running"
    if all(c in _OK for c in conclusions):
        return "passed"
    return next(str(c) for c in conclusions if c not in _OK)


def _overview(folder: Path) -> ProjectOverview:
    files = list_files(folder)
    extensions = Counter(PurePosixPath(f).suffix.lower() or "(none)" for f in files)
    ci_files, _ = select_ci_files(files, max_files=50)
    return ProjectOverview(
        files=len(files),
        test_files=sum(1 for f in files if is_test_path(f)),
        ci_files=tuple(ci_files),
        top_extensions=tuple(extensions.most_common(6)),
    )
