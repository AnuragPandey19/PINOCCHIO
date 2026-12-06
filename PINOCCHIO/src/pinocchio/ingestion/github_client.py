"""GitHub ingestion client for retrieving Pull Requests, diffs, and repository context.

Retrieves PR metadata, commit SHAs, unified diff, changed files, repository tree,
linked issues, relevant tests, and CI workflow configurations without full clone.
"""

from __future__ import annotations

import json
import logging
import os
import re
from pathlib import Path
from typing import Any

import requests

from pinocchio.ingestion.models import (
    ChangedFileInfo,
    CommitInfo,
    IngestedPR,
    PRMetadata,
)

logger = logging.getLogger(__name__)


def parse_repo_identifier(repo: str) -> tuple[str, str]:
    """Parse repository input into (owner, repo_name).

    Supports:
        - "owner/repo"
        - "https://github.com/owner/repo"
        - "https://github.com/owner/repo.git"
        - "git@github.com:owner/repo.git"
    """
    repo = repo.strip()
    if repo.endswith(".git"):
        repo = repo[:-4]

    if "github.com/" in repo:
        parts = repo.split("github.com/")[-1].split("/")
        if len(parts) >= 2:
            return parts[0], parts[1]
    elif "github.com:" in repo:
        parts = repo.split("github.com:")[-1].split("/")
        if len(parts) >= 2:
            return parts[0], parts[1]
    elif "/" in repo:
        parts = repo.split("/")
        if len(parts) == 2:
            return parts[0], parts[1]

    msg = f"Invalid repository identifier: '{repo}'. Expected 'owner/repo' or GitHub URL."
    raise ValueError(msg)


class GitHubIngestionClient:
    """Client for querying the GitHub REST API and building IngestedPR bundles."""

    def __init__(
        self,
        token: str | None = None,
        cache_dir: Path | None = None,
        base_url: str = "https://api.github.com",
    ) -> None:
        self.token = token or os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
        self.base_url = base_url.rstrip("/")
        self.cache_dir = cache_dir or Path("data/cache/github")
        self.cache_dir.mkdir(parents=True, exist_ok=True)

        self.session = requests.Session()
        self.session.headers.update(
            {
                "Accept": "application/vnd.github.v3+json",
                "User-Agent": "PINOCCHIO-Verifier/0.1.0",
            }
        )
        if self.token:
            self.session.headers["Authorization"] = f"token {self.token}"

    def _get(self, endpoint: str, accept_header: str | None = None) -> Any:
        url = f"{self.base_url}/{endpoint.lstrip('/')}"
        headers = {}
        if accept_header:
            headers["Accept"] = accept_header

        response = self.session.get(url, headers=headers, timeout=30)
        if response.status_code == 404:
            raise ValueError(f"Resource not found on GitHub: {url}")
        if response.status_code == 401 or response.status_code == 403:
            msg = f"GitHub API error ({response.status_code}): {response.text}"
            if "rate limit" in response.text.lower():
                msg += "\nTip: Set the GITHUB_TOKEN environment variable to increase rate limits."
            raise PermissionError(msg)
        response.raise_for_status()

        if accept_header and "json" not in accept_header:
            return response.text
        return response.json()

    def fetch_file_content(self, owner: str, repo: str, file_path: str, ref: str) -> str | None:
        """Fetch raw content of a file at a specific commit ref."""
        try:
            endpoint = f"repos/{owner}/{repo}/contents/{file_path}?ref={ref}"
            res = self._get(endpoint, accept_header="application/vnd.github.v3.raw")
            return str(res) if res is not None else None
        except Exception as exc:
            logger.debug(f"Could not fetch {file_path} at ref {ref}: {exc}")
            return None

    def find_linked_issues(self, owner: str, repo: str, pr_body: str) -> tuple[list[str], str]:
        """Detect and fetch linked issue descriptions from the PR body."""
        if not pr_body:
            return [], ""

        issue_patterns = [
            r"(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)\s+#(\d+)",
            r"(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)\s+https?://github\.com/[^/]+/[^/]+/issues/(\d+)",
            r"#(\d+)",
        ]

        issue_ids: list[str] = []
        for pattern in issue_patterns:
            matches = re.findall(pattern, pr_body, re.IGNORECASE)
            for match in matches:
                if match not in issue_ids:
                    issue_ids.append(match)

        combined_issue_text: list[str] = []
        for issue_id in issue_ids[:3]:  # Limit to first 3 candidate linked issues
            try:
                data = self._get(f"repos/{owner}/{repo}/issues/{issue_id}")
                title = data.get("title", "")
                body = data.get("body", "") or ""
                combined_issue_text.append(f"Issue #{issue_id}: {title}\n{body}")
            except Exception as e:
                logger.debug(f"Could not fetch linked issue #{issue_id}: {e}")

        return issue_ids, "\n\n".join(combined_issue_text)

    def ingest_pull_request(self, repo_str: str, pr_number: int) -> IngestedPR:
        """Ingest a complete PR bundle automatically from GitHub."""
        owner, repo_name = parse_repo_identifier(repo_str)
        cache_file = self.cache_dir / f"{owner}_{repo_name}_pr_{pr_number}.json"

        # Check local cache first for efficiency and reproducibility
        if cache_file.is_file():
            try:
                with cache_file.open("r", encoding="utf-8") as f:
                    cached_data = json.load(f)
                    return self._deserialize_ingested_pr(cached_data)
            except Exception as exc:
                logger.warning(f"Failed to read cache {cache_file}: {exc}. Re-fetching.")

        logger.info(f"Ingesting GitHub PR: {owner}/{repo_name}#{pr_number}")

        # 1. PR Details
        pr_data = self._get(f"repos/{owner}/{repo_name}/pulls/{pr_number}")
        title = pr_data.get("title", "")
        body = pr_data.get("body", "") or ""
        state = pr_data.get("state", "open")
        author = pr_data.get("user", {}).get("login", "")
        base_sha = pr_data.get("base", {}).get("sha", "")
        head_sha = pr_data.get("head", {}).get("sha", "")
        base_ref = pr_data.get("base", {}).get("ref", "main")
        head_ref = pr_data.get("head", {}).get("ref", "")
        html_url = pr_data.get("html_url", "")
        created_at = pr_data.get("created_at", "")
        updated_at = pr_data.get("updated_at", "")

        # 2. Unified PR Diff
        try:
            unified_diff = self._get(
                f"repos/{owner}/{repo_name}/pulls/{pr_number}",
                accept_header="application/vnd.github.v3.diff",
            )
        except Exception:
            unified_diff = ""

        # 3. Linked Issue / Bug Report
        linked_issues, issue_text = self.find_linked_issues(owner, repo_name, body)
        if not issue_text.strip():
            issue_text = body

        metadata = PRMetadata(
            repo_owner=owner,
            repo_name=repo_name,
            pr_number=pr_number,
            title=title,
            body=body,
            state=state,
            author=author,
            base_sha=base_sha,
            head_sha=head_sha,
            base_ref=base_ref,
            head_ref=head_ref,
            created_at=created_at,
            updated_at=updated_at,
            html_url=html_url,
            linked_issues=linked_issues,
            issue_text=issue_text,
        )

        # 4. Changed Files Details
        files_data = self._get(f"repos/{owner}/{repo_name}/pulls/{pr_number}/files")
        changed_files: list[ChangedFileInfo] = []
        for file_item in files_data:
            fname = file_item.get("filename", "")
            patch = file_item.get("patch", "")
            status = file_item.get("status", "modified")
            additions = file_item.get("additions", 0)
            deletions = file_item.get("deletions", 0)

            # Fetch file contents at base and head commits
            base_content = None
            head_content = None
            if status != "added" and base_sha:
                base_content = self.fetch_file_content(owner, repo_name, fname, base_sha)
            if status != "deleted" and head_sha:
                head_content = self.fetch_file_content(owner, repo_name, fname, head_sha)

            changed_files.append(
                ChangedFileInfo(
                    filename=fname,
                    status=status,
                    additions=additions,
                    deletions=deletions,
                    patch_diff=patch,
                    base_content=base_content,
                    head_content=head_content,
                )
            )

        # 5. Commits
        commits_data = self._get(f"repos/{owner}/{repo_name}/pulls/{pr_number}/commits")
        commits: list[CommitInfo] = []
        for c in commits_data:
            sha = c.get("sha", "")
            commit_obj = c.get("commit", {})
            msg = commit_obj.get("message", "")
            author_name = commit_obj.get("author", {}).get("name", "")
            c_date = commit_obj.get("author", {}).get("date", "")
            commits.append(CommitInfo(sha=sha, message=msg, author=author_name, date=c_date))

        # 6. Repository Tree (without full clone)
        repo_tree: list[str] = []
        try:
            tree_data = self._get(f"repos/{owner}/{repo_name}/git/trees/{base_sha}?recursive=1")
            for item in tree_data.get("tree", []):
                if item.get("type") == "blob":
                    repo_tree.append(item.get("path", ""))
        except Exception as exc:
            logger.warning(f"Could not fetch full repository tree: {exc}")
            # Fall back to changed files list
            repo_tree = [f.filename for f in changed_files]

        # 7. Repository Language
        repo_info = self._get(f"repos/{owner}/{repo_name}")
        primary_language = repo_info.get("language") or "Python"

        # 8. Filter Relevant Test Files from Tree
        test_patterns = [
            r"test_.*\.py$",
            r".*_test\.py$",
            r"^tests?/.*\.py$",
            r".*\.spec\.[jt]sx?$",
            r".*\.test\.[jt]sx?$",
            r"tests?/.*\.[jt]sx?$",
        ]
        test_re = re.compile("|".join(test_patterns), re.IGNORECASE)
        relevant_test_files = [path for path in repo_tree if test_re.search(path)]

        # 9. GitHub Actions / CI Workflow Configuration
        ci_workflows: dict[str, str] = {}
        workflow_files = [
            p
            for p in repo_tree
            if p.startswith(".github/workflows/") and (p.endswith(".yml") or p.endswith(".yaml"))
        ]
        for wf_path in workflow_files[:5]:
            wf_content = self.fetch_file_content(owner, repo_name, wf_path, base_sha)
            if wf_content:
                ci_workflows[wf_path] = wf_content

        bundle = IngestedPR(
            metadata=metadata,
            unified_diff=unified_diff,
            changed_files=changed_files,
            commits=commits,
            repo_tree=repo_tree,
            primary_language=primary_language,
            relevant_test_files=relevant_test_files,
            ci_workflows=ci_workflows,
            raw_metadata=pr_data,
        )

        # Cache the bundle for reproducibility
        try:
            with cache_file.open("w", encoding="utf-8") as f:
                json.dump(self._serialize_ingested_pr(bundle), f, indent=2)
        except Exception as exc:
            logger.debug(f"Could not write cache file {cache_file}: {exc}")

        return bundle

    def _serialize_ingested_pr(self, bundle: IngestedPR) -> dict[str, Any]:
        return {
            "metadata": {
                "repo_owner": bundle.metadata.repo_owner,
                "repo_name": bundle.metadata.repo_name,
                "pr_number": bundle.metadata.pr_number,
                "title": bundle.metadata.title,
                "body": bundle.metadata.body,
                "state": bundle.metadata.state,
                "author": bundle.metadata.author,
                "base_sha": bundle.metadata.base_sha,
                "head_sha": bundle.metadata.head_sha,
                "base_ref": bundle.metadata.base_ref,
                "head_ref": bundle.metadata.head_ref,
                "created_at": bundle.metadata.created_at,
                "updated_at": bundle.metadata.updated_at,
                "html_url": bundle.metadata.html_url,
                "linked_issues": bundle.metadata.linked_issues,
                "issue_text": bundle.metadata.issue_text,
            },
            "unified_diff": bundle.unified_diff,
            "changed_files": [
                {
                    "filename": f.filename,
                    "status": f.status,
                    "additions": f.additions,
                    "deletions": f.deletions,
                    "patch_diff": f.patch_diff,
                    "base_content": f.base_content,
                    "head_content": f.head_content,
                }
                for f in bundle.changed_files
            ],
            "commits": [
                {"sha": c.sha, "message": c.message, "author": c.author, "date": c.date}
                for c in bundle.commits
            ],
            "repo_tree": bundle.repo_tree,
            "primary_language": bundle.primary_language,
            "relevant_test_files": bundle.relevant_test_files,
            "ci_workflows": bundle.ci_workflows,
            "raw_metadata": bundle.raw_metadata,
        }

    def _deserialize_ingested_pr(self, data: dict[str, Any]) -> IngestedPR:
        meta_d = data["metadata"]
        metadata = PRMetadata(**meta_d)
        changed_files = [ChangedFileInfo(**f) for f in data.get("changed_files", [])]
        commits = [CommitInfo(**c) for c in data.get("commits", [])]
        return IngestedPR(
            metadata=metadata,
            unified_diff=data.get("unified_diff", ""),
            changed_files=changed_files,
            commits=commits,
            repo_tree=data.get("repo_tree", []),
            primary_language=data.get("primary_language", "Python"),
            relevant_test_files=data.get("relevant_test_files", []),
            ci_workflows=data.get("ci_workflows", {}),
            raw_metadata=data.get("raw_metadata", {}),
        )


# Alias for concise reference
GitHubClient = GitHubIngestionClient
