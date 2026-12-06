"""Input Normalizer for Hybrid PINOCCHIO Inputs.

Supports:
1. Automatic GitHub PR Mode (--repo owner/repo --pr 123)
2. Manual Input Mode (--patch patch.diff --repo-path ./repo --bug-report bug.md ...)
3. Hybrid Mode (GitHub PR defaults + Manual overrides)

Priority Resolution:
- Patch:       GitHub PR diff           -> Manual override: --patch
- Bug report:  Linked GitHub issue/PR   -> Manual override: --bug-report
                                           (Fallback: "Bug Report: Not available")
- Repository:  GitHub repo / API tree   -> Manual override: --repo-path
- Tests:       Repository test files    -> Manual override: --tests
- CI:          .github/workflows        -> Manual override: --ci
- History:     Git commits              -> Manual override: --history
"""

from __future__ import annotations

import logging
import os
import subprocess
from pathlib import Path

from pinocchio.ingestion.github_client import GitHubClient, parse_repo_identifier
from pinocchio.ingestion.models import (
    ChangedFileInfo,
    CommitInfo,
    IngestedPR,
    PRMetadata,
)
from pinocchio.widener.diff_parser import parse_unified_diff

logger = logging.getLogger(__name__)

_EXCLUDED_DIRS = {
    ".git",
    "__pycache__",
    ".pytest_cache",
    ".mypy_cache",
    ".venv",
    "venv",
    "node_modules",
    ".idea",
    ".vscode",
}


def _read_text_if_path(target: str | Path | None) -> str | None:
    """Read file content if target is an existing path, or return target string itself."""
    if target is None:
        return None
    p = Path(target)
    if p.is_file():
        try:
            return p.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            return p.read_text(encoding="latin-1")
    # If not a file, check if it's already diff or text content
    return str(target)


def _scan_local_repo(repo_dir: Path) -> tuple[list[str], str]:
    """Scan local repository directory for files and detect primary language."""
    tree: list[str] = []
    lang_counts: dict[str, int] = {}

    for root, dirs, files in os.walk(repo_dir):
        dirs[:] = [d for d in dirs if d not in _EXCLUDED_DIRS]
        for f in files:
            rel = Path(root, f).relative_to(repo_dir).as_posix()
            tree.append(rel)
            ext = Path(f).suffix.lower()
            if ext in (".py", ".pyw"):
                lang_counts["Python"] = lang_counts.get("Python", 0) + 1
            elif ext in (".js", ".jsx", ".ts", ".tsx"):
                lang_counts["TypeScript"] = lang_counts.get("TypeScript", 0) + 1
            elif ext in (".java",):
                lang_counts["Java"] = lang_counts.get("Java", 0) + 1
            elif ext in (".c", ".cpp", ".cc", ".h", ".hpp"):
                lang_counts["C++"] = lang_counts.get("C++", 0) + 1
            elif ext in (".go",):
                lang_counts["Go"] = lang_counts.get("Go", 0) + 1
            elif ext in (".rs",):
                lang_counts["Rust"] = lang_counts.get("Rust", 0) + 1

    primary_lang = "Python"
    if lang_counts:
        primary_lang = max(lang_counts.items(), key=lambda x: x[1])[0]

    return sorted(tree), primary_lang


def _get_local_git_head(repo_dir: Path) -> str:
    """Attempt to get current git commit SHA from local repository."""
    try:
        res = subprocess.run(
            ["git", "rev-parse", "HEAD"],
            cwd=str(repo_dir),
            capture_output=True,
            text=True,
            check=False,
        )
        if res.returncode == 0 and res.stdout.strip():
            return res.stdout.strip()
    except Exception:
        pass
    return "local-head-commit"


def _parse_history_file(content: str) -> list[CommitInfo]:
    """Parse manual commit history text into CommitInfo objects."""
    commits: list[CommitInfo] = []
    lines = content.strip().splitlines()
    curr_sha = ""
    curr_author = "unknown"
    curr_date = ""
    curr_msg_lines: list[str] = []

    for line in lines:
        line_s = line.strip()
        if line_s.startswith("commit "):
            if curr_sha:
                commits.append(
                    CommitInfo(
                        sha=curr_sha,
                        message="\n".join(curr_msg_lines).strip(),
                        author=curr_author,
                        date=curr_date,
                    )
                )
                curr_msg_lines = []
            curr_sha = line_s.split()[1]
        elif line_s.startswith("Author:"):
            curr_author = line_s.split("Author:", 1)[1].strip()
        elif line_s.startswith("Date:"):
            curr_date = line_s.split("Date:", 1)[1].strip()
        elif line.startswith("    "):
            curr_msg_lines.append(line.strip())
        elif curr_sha and line_s:
            curr_msg_lines.append(line_s)

    if curr_sha:
        commits.append(
            CommitInfo(
                sha=curr_sha,
                message="\n".join(curr_msg_lines).strip(),
                author=curr_author,
                date=curr_date,
            )
        )
    elif content.strip():
        # Fallback: each non-empty line as a commit summary
        for i, line in enumerate(lines):
            if line.strip():
                commits.append(
                    CommitInfo(
                        sha=f"commit-{i + 1:04x}",
                        message=line.strip(),
                        author="local",
                        date="",
                    )
                )

    return commits


def _build_changed_files_from_diff(
    diff_text: str,
    repo_dir: Path | None = None,
) -> list[ChangedFileInfo]:
    """Build ChangedFileInfo list from diff text and local file system when available."""
    parsed_diffs = parse_unified_diff(diff_text)
    changed_files: list[ChangedFileInfo] = []

    for pd in parsed_diffs:
        # Determine status
        status = "modified"
        if not pd.deleted_lines and pd.added_lines:
            status = "added"
        elif pd.deleted_lines and not pd.added_lines:
            status = "deleted"

        file_content: str | None = None
        if repo_dir:
            f_path = repo_dir / pd.path
            if f_path.is_file():
                try:
                    file_content = f_path.read_text(encoding="utf-8")
                except UnicodeDecodeError:
                    file_content = f_path.read_text(encoding="latin-1")

        changed_files.append(
            ChangedFileInfo(
                filename=pd.path,
                status=status,
                additions=len(pd.added_lines),
                deletions=len(pd.deleted_lines),
                patch_diff=pd.raw_diff,
                base_content=file_content,
                head_content=file_content,
            )
        )

    return changed_files


def normalize_inputs(
    repo: str | None = None,
    pr_number: int | None = None,
    patch_path: str | Path | None = None,
    repo_path: str | Path | None = None,
    bug_report_path: str | Path | None = None,
    tests_path: str | Path | None = None,
    ci_path: str | Path | None = None,
    history_path: str | Path | None = None,
    github_token: str | None = None,
    client: GitHubClient | None = None,
) -> IngestedPR:
    """Normalize automatic GitHub inputs, manual inputs, and hybrid overrides.

    Follows the priority specification:
    - Patch: GitHub PR diff -> overridden by --patch
    - Bug report: Linked GitHub issue / PR -> overridden by --bug-report
      (If neither exists: "Bug Report: Not available")
    - Repository: GitHub repo -> overridden by --repo-path
    - Tests: Repository test files -> overridden by --tests
    - CI: .github/workflows -> overridden by --ci
    - History: Git commits -> overridden by --history
    """
    has_github = bool(repo and pr_number)
    has_manual_patch = bool(patch_path)
    local_repo_dir = Path(repo_path).resolve() if repo_path else None

    if not has_github and not has_manual_patch:
        msg = (
            "Invalid input: You must provide either automatic GitHub PR inputs "
            "(--repo and --pr) or manual patch input (--patch)."
        )
        raise ValueError(msg)

    # 1. Initialize Baseline
    if has_github and repo and pr_number and not patch_path:
        gh_client = client or GitHubClient(token=github_token)
        ingested = gh_client.ingest_pull_request(repo, pr_number)
        input_mode = "github"
    else:
        # Pure manual mode or fallback patch baseline
        r_name = local_repo_dir.name if local_repo_dir else (repo or "manual-repo")
        owner = "local"
        if repo and "/" in repo:
            owner, r_name = parse_repo_identifier(repo)

        base_sha = _get_local_git_head(local_repo_dir) if local_repo_dir else "manual-base-00000000"
        head_sha = "manual-head-11111111"

        meta = PRMetadata(
            repo_owner=owner,
            repo_name=r_name,
            pr_number=pr_number or 0,
            title=f"{repo} PR #{pr_number}" if repo and pr_number else "Manual Patch Ingestion",
            body="",
            state="local",
            author="manual",
            base_sha=base_sha,
            head_sha=head_sha,
            base_ref="main",
            head_ref="local-patch",
            input_mode="github_pr_diff" if repo and pr_number else "manual",
            source_repo_path=str(local_repo_dir) if local_repo_dir else "",
        )
        ingested = IngestedPR(
            metadata=meta,
            unified_diff="",
            changed_files=[],
            commits=[],
            repo_tree=[],
            primary_language="Python",
            relevant_test_files=[],
            ci_workflows={},
        )
        input_mode = "manual"

    # 2. Priority Override: Repository Path (--repo-path)
    if local_repo_dir and local_repo_dir.is_dir():
        tree, lang = _scan_local_repo(local_repo_dir)
        ingested.repo_tree = tree
        ingested.primary_language = lang
        ingested.metadata.source_repo_path = str(local_repo_dir)
        if has_github:
            input_mode = "hybrid"

    # 3. Priority Override: Patch (--patch)
    manual_diff_text = _read_text_if_path(patch_path)
    if manual_diff_text and manual_diff_text.strip():
        ingested.unified_diff = manual_diff_text.strip()
        ingested.changed_files = _build_changed_files_from_diff(
            manual_diff_text, repo_dir=local_repo_dir
        )
        if not local_repo_dir and ingested.changed_files:
            file_lang_counts: dict[str, int] = {}
            for cf in ingested.changed_files:
                ext = Path(cf.filename).suffix.lower()
                if ext in (".py", ".pyw"):
                    file_lang_counts["Python"] = file_lang_counts.get("Python", 0) + 1
                elif ext in (".js", ".jsx", ".ts", ".tsx"):
                    file_lang_counts["JavaScript"] = file_lang_counts.get("JavaScript", 0) + 1
                elif ext in (".java",):
                    file_lang_counts["Java"] = file_lang_counts.get("Java", 0) + 1
                elif ext in (".c", ".cpp", ".cc", ".h", ".hpp"):
                    file_lang_counts["C/C++"] = file_lang_counts.get("C/C++", 0) + 1
                elif ext in (".go",):
                    file_lang_counts["Go"] = file_lang_counts.get("Go", 0) + 1
                elif ext in (".rs",):
                    file_lang_counts["Rust"] = file_lang_counts.get("Rust", 0) + 1
            if file_lang_counts:
                ingested.primary_language = max(file_lang_counts.items(), key=lambda x: x[1])[0]
        if has_github:
            input_mode = "hybrid"
    elif local_repo_dir and not manual_diff_text:
        # Populate head/base content for files if they were retrieved from GitHub
        for cf in ingested.changed_files:
            if not cf.head_content:
                local_f = local_repo_dir / cf.filename
                if local_f.is_file():
                    try:
                        cf.head_content = local_f.read_text(encoding="utf-8")
                        cf.base_content = cf.head_content
                    except Exception:
                        pass

    # 4. Priority Override: Bug Report (--bug-report)
    manual_bug_report = _read_text_if_path(bug_report_path)
    if manual_bug_report and manual_bug_report.strip():
        ingested.metadata.issue_text = manual_bug_report.strip()
        if has_github:
            input_mode = "hybrid"
    else:
        # Check GitHub issue or PR body
        curr_issue = ingested.metadata.issue_text.strip()
        curr_body = ingested.metadata.body.strip()
        if not curr_issue and not curr_body:
            ingested.metadata.issue_text = "Bug Report: Not available"

    # 5. Priority Override: Tests (--tests)
    if tests_path:
        t_path = Path(tests_path)
        if t_path.is_file():
            rel_test = (
                t_path.relative_to(local_repo_dir).as_posix()
                if local_repo_dir and local_repo_dir in t_path.parents
                else str(tests_path)
            )
            ingested.relevant_test_files = [rel_test]
            if has_github:
                input_mode = "hybrid"
        elif t_path.is_dir():
            test_files: list[str] = []
            for root, _, files in os.walk(t_path):
                for f in files:
                    if f.startswith("test_") or f.endswith(("_test.py", ".spec.js", ".test.js")):
                        full_p = Path(root, f)
                        rel_test = (
                            full_p.relative_to(local_repo_dir).as_posix()
                            if local_repo_dir and local_repo_dir in full_p.parents
                            else full_p.as_posix()
                        )
                        test_files.append(rel_test)
            if test_files:
                ingested.relevant_test_files = sorted(test_files)
                if has_github:
                    input_mode = "hybrid"

    # 6. Priority Override: CI Configuration (--ci)
    manual_ci = _read_text_if_path(ci_path)
    if manual_ci and manual_ci.strip():
        ci_key = str(ci_path)
        ingested.ci_workflows = {ci_key: manual_ci.strip()}
        if has_github:
            input_mode = "hybrid"

    # 7. Priority Override: History (--history)
    manual_history = _read_text_if_path(history_path)
    if manual_history and manual_history.strip():
        ingested.commits = _parse_history_file(manual_history)
        if has_github:
            input_mode = "hybrid"
    elif not ingested.commits and local_repo_dir:
        # Attempt local git log if available
        try:
            res = subprocess.run(
                ["git", "log", "-n", "5", "--pretty=format:%H%x09%an%x09%ad%x09%s"],
                cwd=str(local_repo_dir),
                capture_output=True,
                text=True,
                check=False,
            )
            if res.returncode == 0 and res.stdout.strip():
                commits: list[CommitInfo] = []
                for line in res.stdout.strip().splitlines():
                    parts = line.split("\t")
                    if len(parts) >= 4:
                        commits.append(
                            CommitInfo(
                                sha=parts[0][:8],
                                author=parts[1],
                                date=parts[2],
                                message=parts[3],
                            )
                        )
                if commits:
                    ingested.commits = commits
        except Exception:
            pass

    # Ensure no duplicates in test files or repo tree
    ingested.repo_tree = list(dict.fromkeys(ingested.repo_tree))
    ingested.relevant_test_files = list(dict.fromkeys(ingested.relevant_test_files))
    ingested.metadata.input_mode = input_mode

    return ingested
