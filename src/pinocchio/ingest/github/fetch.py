"""The gateway itself: turn a GitHub link into an `Instance` + `ContextBundle`.

Owner: Anurag (`gateway/`).

Two entry points, one output:

    fetch_pull_request("https://github.com/OWNER/REPO/pull/12")
    fetch_patch("https://github.com/OWNER/REPO", patch_text, base_ref="main")
        -> GatewayResult(instance, bundle)

What is fetched, and nothing more (the "fixed list" agreed for mid-sem):

    | what                          | why the verifier needs it                       |
    |-------------------------------|-------------------------------------------------|
    | the diff                      | the patch being judged                          |
    | PR title + description        | what the author says it does                    |
    | linked issue                  | what it was SUPPOSED to do (intent check)       |
    | base commit                   | the exact code version the patch applies to     |
    | changed files, before patch   | what the code looked like (code change check)   |
    | related test files            | what the tests check (intent & test check)      |
    | CI config files               | how the project runs its tests (step 7)         |
    | CI results already on GitHub  | did the patched code pass CI (step 7)           |

Not fetched: commit history (History Check is "later"), other issues, the whole
repository. Every skip and every failure to fetch is written to
`bundle.warnings` — incomplete evidence must be visible, never silent.

The base commit for a pull request is the MERGE BASE, not the tip of the target
branch. GitHub computes a PR's diff against the commit where the PR branched off;
if the target branch has moved on since, its tip contains code the diff was
never made against. Fetching "before" files from the merge base is the only way
the before-files and the diff describe the same thing.
"""

from __future__ import annotations

import dataclasses
import hashlib
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from pinocchio.core.errors import (
    GatewayError,
    GitHubNotFound,
    GitHubRequestFailed,
    PatchDoesNotApply,
)
from pinocchio.core.models import CICheck, ContextBundle, FileStatus, Instance
from pinocchio.ingest.github.client import DIFF, RAW, GitHubClient, quote_path
from pinocchio.ingest.github.diffparse import FilePatch, hunk_mismatches, parse_unified_diff
from pinocchio.ingest.github.links import (
    CommitRef,
    PullRequestRef,
    RepoRef,
    classify_link,
    linked_issue_numbers,
    parse_commit_link,
    parse_pull_request_link,
    parse_repo_link,
)
from pinocchio.ingest.github.selection import select_ci_files, select_test_files
from pinocchio.ingest.github.snapshot import MARKER, download_snapshot


@dataclass(frozen=True)
class Limits:
    """Safety stops, so one huge pull request cannot use up the hourly allowance."""

    max_changed_files: int = 50
    max_test_files: int = 8
    max_ci_files: int = 10
    max_file_bytes: int = 1_000_000


@dataclass(frozen=True)
class GatewayResult:
    """Everything one fetch produced, plus what it cost."""

    instance: Instance
    bundle: ContextBundle
    fetched_at: str
    """UTC time of the fetch. A pull request can change after this moment."""
    api_calls: int
    """GitHub requests this fetch used (retries included)."""
    authenticated: bool
    snapshot_dir: str | None = None
    """Local folder holding the whole project at the base commit, if it was downloaded."""


# GitHub's words for what happened to a file -> the four the verifier understands.
_GITHUB_STATUS: dict[str, FileStatus] = {
    "added": "added",
    "copied": "added",
    "removed": "deleted",
    "modified": "modified",
    "changed": "modified",
    "unchanged": "modified",
    "renamed": "renamed",
}


@dataclass(frozen=True)
class _Changed:
    base_path: str
    status: FileStatus
    new_path: str | None


@dataclass
class _Collected:
    """Scratch space while building a bundle."""

    changed_files: dict[str, str] = field(default_factory=dict)
    file_status: dict[str, FileStatus] = field(default_factory=dict)
    renames: dict[str, str] = field(default_factory=dict)
    test_files: dict[str, str] = field(default_factory=dict)
    test_reasons: dict[str, str] = field(default_factory=dict)
    ci_files: dict[str, str] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)


class Gateway:
    """The only object in PINOCCHIO that talks to GitHub."""

    def __init__(self, client: GitHubClient, limits: Limits | None = None) -> None:
        self.client = client
        self.limits = limits if limits is not None else Limits()

    def fetch(self, link: str) -> GatewayResult:
        """Fetch one change: a pull request link or a commit link."""
        ref = classify_link(link)
        if isinstance(ref, PullRequestRef):
            return self.fetch_pull_request(link)
        if isinstance(ref, CommitRef):
            return self.fetch_commit(link)
        raise GatewayError(
            f"{ref.url} is a whole repository, not one change — scan it to see what can be verified"
        )

    def attach_snapshot(self, result: GatewayResult, root: Path) -> GatewayResult:
        """Download the whole project at the base commit (one request) and record where.

        A failure here does not throw away the fetch: the result comes back without
        the folder and with a warning saying why.
        """
        repo = parse_repo_link(result.instance.repo_url)
        before = self.client.calls
        warnings = list(result.bundle.warnings)
        folder: str | None = None
        try:
            snap = download_snapshot(self.client, repo, result.instance.base_commit, root)
        except GatewayError as exc:
            warnings.append(f"project files were not downloaded: {exc}")
        else:
            folder = snap.path.as_posix()
            if snap.skipped:
                warnings.append(
                    f"{len(snap.skipped)} project file(s) could not be saved locally "
                    f"(listed in {folder}/{MARKER})"
                )
        return dataclasses.replace(
            result,
            bundle=dataclasses.replace(result.bundle, warnings=tuple(warnings)),
            snapshot_dir=folder,
            api_calls=result.api_calls + self.client.calls - before,
        )

    # -- entry point 1: a pull request -----------------------------------------

    def fetch_pull_request(self, link: str) -> GatewayResult:
        ref = parse_pull_request_link(link)
        repo = ref.repo
        calls_before = self.client.calls
        out = _Collected()

        pr = self.client.get_json(f"{repo.api}/pulls/{ref.number}")
        head_sha = str(pr["head"]["sha"])
        base_branch_sha = str(pr["base"]["sha"])
        merge_base = self._merge_base(repo, base_branch_sha, head_sha, out.warnings)
        diff = self.client.get_text(f"{repo.api}/pulls/{ref.number}", accept=DIFF)
        listed = self.client.get_paginated(f"{repo.api}/pulls/{ref.number}/files", max_pages=30)
        changed = [_from_github_file(item) for item in listed]

        title = str(pr.get("title") or "")
        body = str(pr.get("body") or "")
        issue_text, issue_source, linked = self._intent(
            repo, title, body, "pr_description", out.warnings
        )

        tree, truncated = self._tree(repo, merge_base)
        self._fetch_changed(repo, merge_base, changed, out)
        self._fetch_context(repo, merge_base, changed, tree, out)
        checks = self._ci_checks(repo, head_sha, out.warnings)
        if truncated:
            out.warnings.append(_TRUNCATED)

        instance = Instance(
            instance_id=f"{repo.owner}__{repo.repo}__pr{ref.number}__{head_sha[:7]}",
            repo_url=repo.url,
            base_commit=merge_base,
            issue_text=issue_text,
            patch_diff=diff,
            label=None,
            gold_files=[],
            gold_functions=[],
            source="github",
            metadata={
                "input_kind": "pull_request",
                "pr_url": ref.url,
                "pr_number": ref.number,
                "pr_title": title,
                "pr_body": body,
                "pr_state": pr.get("state"),
                "pr_merged": bool(pr.get("merged")),
                "pr_draft": bool(pr.get("draft")),
                "pr_author": (pr.get("user") or {}).get("login"),
                "head_sha": head_sha,
                "base_ref": (pr.get("base") or {}).get("ref"),
                "base_branch_sha": base_branch_sha,
                "issue_source": issue_source,
                "linked_issues": linked,
            },
        )
        return self._result(instance, out, checks, calls_before)

    # -- entry point 2: a single commit ----------------------------------------

    def fetch_commit(self, link: str) -> GatewayResult:
        """Fetch one commit as a patch: the commit's own diff against its parent.

        This is how a CI failure on a branch with no pull request becomes something
        that can be verified: the commit CI failed on IS the candidate patch.
        """
        ref = parse_commit_link(link)
        repo = ref.repo
        calls_before = self.client.calls
        out = _Collected()

        commit = self.client.get_json(f"{repo.api}/commits/{ref.sha}")
        sha = str(commit["sha"])
        parents = commit.get("parents") or []
        if not parents:
            raise GatewayError(
                f"commit {sha[:12]} is the repository's first commit — there is no "
                "'before' version to compare it with"
            )
        if len(parents) > 1:
            out.warnings.append("this is a merge commit; it is compared with its first parent")
        base = str(parents[0]["sha"])
        diff = self.client.get_text(f"{repo.api}/commits/{sha}", accept=DIFF)
        listed = commit.get("files") or []
        if len(listed) >= 300:
            out.warnings.append(
                "GitHub lists at most 300 files per commit; later files are missing"
            )
        changed = [_from_github_file(item) for item in listed]

        message = str((commit.get("commit") or {}).get("message") or "")
        title, _, body = message.partition("\n")
        issue_text, issue_source, linked = self._intent(
            repo, title.strip(), body.strip(), "commit_message", out.warnings
        )

        tree, truncated = self._tree(repo, base)
        self._fetch_changed(repo, base, changed, out)
        self._fetch_context(repo, base, changed, tree, out)
        checks = self._ci_checks(repo, sha, out.warnings)
        if truncated:
            out.warnings.append(_TRUNCATED)

        instance = Instance(
            instance_id=f"{repo.owner}__{repo.repo}__commit-{sha[:12]}",
            repo_url=repo.url,
            base_commit=base,
            issue_text=issue_text,
            patch_diff=diff,
            label=None,
            gold_files=[],
            gold_functions=[],
            source="github",
            metadata={
                "input_kind": "commit",
                "commit_url": f"{repo.url}/commit/{sha}",
                "head_sha": sha,
                "commit_title": title.strip(),
                "commit_message": message,
                "commit_author": (commit.get("author") or {}).get("login"),
                "issue_source": issue_source,
                "linked_issues": linked,
            },
        )
        return self._result(instance, out, checks, calls_before)

    # -- entry point 3: a repository + a patch file ----------------------------

    def fetch_patch(
        self,
        repo_link: str,
        patch_text: str,
        *,
        base_ref: str | None = None,
        issue_number: int | None = None,
        issue_text: str | None = None,
        force: bool = False,
    ) -> GatewayResult:
        """Fetch context for a patch that was never opened as a pull request.

        `base_ref` is a branch, tag or commit SHA; default is the repository's
        default branch. If the patch does not fit that commit, PatchDoesNotApply is
        raised — unless `force`, in which case the mismatch becomes a warning.
        """
        if issue_number is not None and issue_text is not None:
            raise ValueError("give issue_number or issue_text, not both")
        repo = parse_repo_link(repo_link)
        patches = parse_unified_diff(patch_text)
        if not patches:
            raise GatewayError(
                "no file changes found in the patch — expected a unified diff "
                "(the output of `git diff`)"
            )
        calls_before = self.client.calls
        out = _Collected()

        info = self.client.get_json(repo.api)
        ref = base_ref or str(info["default_branch"])
        commit = self.client.get_json(f"{repo.api}/commits/{quote_path(ref)}")
        base_commit = str(commit["sha"])
        tree, truncated = self._tree(repo, base_commit)
        in_tree = set(tree)

        problems: list[str] = []
        changed: list[_Changed] = []
        by_path: dict[str, FilePatch] = {}
        for patch in patches:
            if patch.is_binary:
                out.warnings.append(f"{patch.base_path}: binary change, not verifiable as text")
                continue
            if patch.status == "added":
                if patch.base_path in in_tree:
                    problems.append(f"{patch.base_path}: the patch creates it, but it exists")
            elif patch.base_path not in in_tree and not truncated:
                problems.append(f"{patch.base_path}: does not exist at this commit")
            changed.append(_Changed(patch.base_path, patch.status, patch.new_path))
            by_path[patch.base_path] = patch
        if problems and not force:
            raise PatchDoesNotApply(base_commit, problems)  # before spending requests on files

        self._fetch_changed(repo, base_commit, changed, out)
        for path, text in out.changed_files.items():
            if out.file_status[path] != "added":
                problems.extend(hunk_mismatches(text, by_path[path]))
        if problems:
            if not force:
                raise PatchDoesNotApply(base_commit, problems)
            out.warnings.extend(f"patch mismatch ignored (--force): {p}" for p in problems)

        self._fetch_context(repo, base_commit, changed, tree, out)
        if truncated:
            out.warnings.append(_TRUNCATED)
        out.warnings.append(
            "no CI results: this patch was never pushed to GitHub, so GitHub has not run CI on it"
        )

        if issue_number is not None:
            issue = self.client.get_json(f"{repo.api}/issues/{issue_number}")
            text = _issue_body(issue)
            source = f"issue #{issue_number}"
        elif issue_text is not None:
            text, source = issue_text, "text given by the user"
        else:
            text, source = "", "none"
            out.warnings.append(
                "no issue given — the intent check will have nothing to compare the patch against"
            )

        digest = hashlib.sha256(patch_text.encode("utf-8")).hexdigest()[:10]
        instance = Instance(
            instance_id=f"{repo.owner}__{repo.repo}__patch-{digest}",
            repo_url=repo.url,
            base_commit=base_commit,
            issue_text=text,
            patch_diff=patch_text,
            label=None,
            gold_files=[],
            gold_functions=[],
            source="github",
            metadata={
                "input_kind": "patch_file",
                "base_ref": ref,
                "default_branch": info.get("default_branch"),
                "issue_source": source,
                "patch_sha256": hashlib.sha256(patch_text.encode("utf-8")).hexdigest(),
            },
        )
        return self._result(instance, out, (), calls_before)

    # -- shared steps ----------------------------------------------------------

    def _result(
        self,
        instance: Instance,
        out: _Collected,
        checks: tuple[CICheck, ...],
        calls_before: int,
    ) -> GatewayResult:
        bundle = ContextBundle(
            instance_id=instance.instance_id,
            origin="github",
            changed_files=out.changed_files,
            test_files=out.test_files,
            ci_files=out.ci_files,
            file_status=out.file_status,
            renames=out.renames,
            test_reasons=out.test_reasons,
            ci_checks=checks,
            warnings=tuple(out.warnings),
        )
        return GatewayResult(
            instance=instance,
            bundle=bundle,
            fetched_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
            api_calls=self.client.calls - calls_before,
            authenticated=self.client.authenticated,
        )

    def _merge_base(self, repo: RepoRef, base: str, head: str, warnings: list[str]) -> str:
        try:
            compare = self.client.get_json(
                f"{repo.api}/compare/{base}...{head}", params={"per_page": 1}
            )
        except GitHubNotFound:
            warnings.append(
                "could not compute the merge base (compare returned 404); using the target "
                "branch commit instead — before-files may include later changes"
            )
            return base
        return str(compare["merge_base_commit"]["sha"])

    def _intent(
        self, repo: RepoRef, title: str, body: str, fallback: str, warnings: list[str]
    ) -> tuple[str, str, list[int]]:
        """The issue the change says it fixes ("Fixes #45"); else its own title + description.

        `fallback` names that second source in the result ("pr_description",
        "commit_message"), so the verifier knows how strong the intent evidence is.
        """
        linked = linked_issue_numbers(body, repo)
        for number in linked[:3]:
            try:
                issue = self.client.get_json(f"{repo.api}/issues/{number}")
            except GitHubNotFound:
                warnings.append(f"linked issue #{number} could not be read (404)")
                continue
            if "pull_request" in issue:
                continue  # "#12" pointed at another pull request, not an issue
            return _issue_body(issue), f"linked issue #{number}", linked
        if not body.strip():
            warnings.append(
                "no linked issue and an empty description — the intent check has only "
                "the title to go on"
            )
        return f"{title}\n\n{body}".strip(), fallback, linked

    def _tree(self, repo: RepoRef, sha: str) -> tuple[list[str], bool]:
        """Every file path in the repository at `sha` (one request, however large)."""
        body = self.client.get_json(f"{repo.api}/git/trees/{sha}", params={"recursive": "1"})
        paths = [str(e["path"]) for e in body.get("tree", []) if e.get("type") == "blob"]
        return paths, bool(body.get("truncated"))

    def _file_at(self, repo: RepoRef, sha: str, path: str, warnings: list[str]) -> str | None:
        """A file's text at a commit, or None (with a warning saying why)."""
        try:
            data = self.client.get_bytes(
                f"{repo.api}/contents/{quote_path(path)}", accept=RAW, params={"ref": sha}
            )
        except GitHubNotFound:
            warnings.append(f"{path}: not found at {sha[:7]}")
            return None
        if len(data) > self.limits.max_file_bytes:
            warnings.append(
                f"{path}: skipped, {len(data):,} bytes is over the "
                f"{self.limits.max_file_bytes:,}-byte limit"
            )
            return None
        if b"\x00" in data[:8000]:
            warnings.append(f"{path}: skipped, binary file")
            return None
        try:
            return data.decode("utf-8")
        except UnicodeDecodeError:
            warnings.append(f"{path}: skipped, not UTF-8 text")
            return None

    def _fetch_changed(
        self, repo: RepoRef, sha: str, changed: list[_Changed], out: _Collected
    ) -> None:
        """Before-patch text of every changed file. Created files map to ""."""
        if len(changed) > self.limits.max_changed_files:
            out.warnings.append(
                f"the patch changes {len(changed)} files; only the first "
                f"{self.limits.max_changed_files} were fetched"
            )
            changed = changed[: self.limits.max_changed_files]
        for item in changed:
            if item.status == "added":
                text: str | None = ""
            else:
                text = self._file_at(repo, sha, item.base_path, out.warnings)
            if text is None:
                continue
            out.changed_files[item.base_path] = text
            out.file_status[item.base_path] = item.status
            if item.status == "renamed" and item.new_path is not None:
                out.renames[item.base_path] = item.new_path
        if not out.changed_files:
            raise GatewayError(
                "the patch changes no readable text file (all binary, too large or missing) — "
                "nothing to verify"
            )

    def _fetch_context(
        self, repo: RepoRef, sha: str, changed: list[_Changed], tree: list[str], out: _Collected
    ) -> None:
        """Related test files and CI configuration, chosen by `selection.py` rules."""
        names = [c.base_path for c in changed] + [c.new_path for c in changed if c.new_path]
        tests, notes = select_test_files(names, tree, self.limits.max_test_files)
        out.warnings.extend(notes)
        for path, reason in tests.items():
            text = self._file_at(repo, sha, path, out.warnings)
            if text is not None:
                out.test_files[path] = text
                out.test_reasons[path] = reason
        ci_paths, notes = select_ci_files(tree, self.limits.max_ci_files)
        out.warnings.extend(notes)
        for path in ci_paths:
            text = self._file_at(repo, sha, path, out.warnings)
            if text is not None:
                out.ci_files[path] = text

    def _ci_checks(self, repo: RepoRef, sha: str, warnings: list[str]) -> tuple[CICheck, ...]:
        """CI results GitHub already has for the patched commit — read, never run."""
        checks: list[CICheck] = []
        runs: list[Any] = []
        try:
            runs = self.client.get_paginated(
                f"{repo.api}/commits/{sha}/check-runs", item_key="check_runs", max_pages=5
            )
        except (GitHubNotFound, GitHubRequestFailed) as exc:
            if isinstance(exc, GitHubRequestFailed) and exc.status != 403:
                raise
            warnings.append(f"could not read check runs ({exc}); the token may lack permission")
        checks.extend(
            CICheck(
                name=str(run.get("name") or "unnamed check"),
                source="check_run",
                status=str(run.get("status") or "unknown"),
                conclusion=run.get("conclusion"),
                url=run.get("html_url"),
            )
            for run in runs
        )
        statuses: list[Any] = []
        try:
            statuses = self.client.get_json(f"{repo.api}/commits/{sha}/status").get("statuses", [])
        except (GitHubNotFound, GitHubRequestFailed) as exc:
            if isinstance(exc, GitHubRequestFailed) and exc.status != 403:
                raise
            warnings.append(f"could not read commit statuses ({exc})")
        for status in statuses:
            state = str(status.get("state") or "unknown")
            checks.append(
                CICheck(
                    name=str(status.get("context") or "unnamed status"),
                    source="commit_status",
                    status="in_progress" if state == "pending" else "completed",
                    conclusion=None if state == "pending" else state,
                    url=status.get("target_url"),
                )
            )
        if not checks:
            warnings.append(
                f"GitHub has no CI results for the patched commit {sha[:7]} — the repository "
                "may not run CI on pull requests"
            )
        running = sum(1 for c in checks if c.status != "completed")
        if running:
            warnings.append(f"{running} CI job(s) still running — fetch again later for results")
        return tuple(checks)


_TRUNCATED = (
    "the repository is too large for GitHub to list every file in one request; "
    "test and CI files outside the listed part may have been missed"
)


def _from_github_file(item: dict[str, Any]) -> _Changed:
    status = _GITHUB_STATUS.get(str(item.get("status")), "modified")
    filename = str(item["filename"])
    if status == "renamed":
        return _Changed(str(item.get("previous_filename") or filename), status, filename)
    if status == "deleted":
        return _Changed(filename, status, None)
    return _Changed(filename, status, filename)


def _issue_body(issue: dict[str, Any]) -> str:
    return f"{issue.get('title') or ''}\n\n{issue.get('body') or ''}".strip()
