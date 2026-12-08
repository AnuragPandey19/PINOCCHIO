"""Scanning a repository: what can be verified, and what evidence the project offers."""

from __future__ import annotations

import json
from pathlib import Path

import httpx

from pinocchio.ingest.github.scan import save_scan, scan_repository
from tests.gateway.fake_github import BROKEN_PUSH, add_tarball, shop_scan


def test_pull_requests_carry_their_ci_state() -> None:
    result = scan_repository(shop_scan().client(), "acme/shop", files_root=None)
    states = {pr.number: (pr.state, pr.ci) for pr in result.pulls}
    assert states == {7: ("merged", "passed"), 8: ("open", "failed")}


def test_failed_runs_point_at_a_verifiable_change() -> None:
    result = scan_repository(shop_scan().client(), "acme/shop", files_root=None)
    by_branch = {run.branch: run for run in result.failed_runs}
    assert by_branch["discounts"].pull_requests == (8,)
    assert by_branch["main"].pull_requests == ()  # no PR: the commit itself is the change
    assert by_branch["main"].commit == BROKEN_PUSH


def test_fork_pull_request_runs_are_matched_by_commit() -> None:
    """Real case (pallets/click): runs from fork PRs come with an empty PR list."""
    fake = shop_scan()
    runs = fake.routes["/repos/acme/shop/actions/runs"]

    def without_pr_lists(request: httpx.Request) -> httpx.Response:
        body = runs(request).json()
        for run in body["workflow_runs"]:
            run["pull_requests"] = []
        return httpx.Response(200, json=body)

    fake.add("/repos/acme/shop/actions/runs", without_pr_lists)
    result = scan_repository(fake.client(), "acme/shop", files_root=None)
    by_branch = {run.branch: run for run in result.failed_runs}
    assert by_branch["discounts"].pull_requests == (8,)  # found through PR #8's head commit
    assert by_branch["main"].pull_requests == ()


def test_issues_exclude_pull_requests_and_flag_bugs() -> None:
    result = scan_repository(shop_scan().client(), "acme/shop", files_root=None)
    assert [(i.number, i.is_bug) for i in result.issues] == [(3, True), (9, False)]


def test_project_files_and_overview(tmp_path: Path) -> None:
    fake = shop_scan()
    result = scan_repository(fake.client(), "acme/shop", files_root=tmp_path)
    assert result.snapshot_dir is not None
    assert result.overview is not None
    assert result.overview.files == 10
    assert result.overview.test_files == 3
    assert result.overview.ci_files == (".github/workflows/ci.yml", "tox.ini")
    assert result.api_calls == 6


def test_empty_repository_says_there_is_nothing_to_verify() -> None:
    """The HYBRIX case: no PRs, no CI runs."""
    fake = shop_scan(pulls=False)
    fake.add_json("/repos/acme/shop/actions/runs", {"workflow_runs": []})
    result = scan_repository(fake.client(), "acme/shop", files_root=None)
    assert any("nothing to verify yet" in w for w in result.warnings)


def test_project_without_tests_is_warned_about(tmp_path: Path) -> None:
    fake = shop_scan()
    add_tarball(fake, "1" * 40, {"src/app.py": b"print(1)\n"})
    result = scan_repository(fake.client(), "acme/shop", files_root=tmp_path)
    assert any("no test files" in w for w in result.warnings)


def test_actions_unreadable_is_a_warning() -> None:
    result = scan_repository(shop_scan(actions_status=403).client(), "acme/shop", files_root=None)
    assert any("could not read GitHub Actions runs" in w for w in result.warnings)
    assert {pr.ci for pr in result.pulls} == {"no CI"}


def test_scan_is_saved(tmp_path: Path) -> None:
    result = scan_repository(shop_scan().client(), "acme/shop", files_root=None)
    path = save_scan(result, tmp_path)
    assert path.name == "acme__shop.json"
    assert json.loads(path.read_text(encoding="utf-8"))["format"] == "pinocchio-scan"
