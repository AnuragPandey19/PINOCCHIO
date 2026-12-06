"""Data models for GitHub ingestion and repository state.

Represents all inputs retrieved from GitHub PRs and repository commit states.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class CommitInfo:
    """Information about a single commit within a pull request."""

    sha: str
    message: str
    author: str
    date: str = ""


@dataclass
class ChangedFileInfo:
    """Information and contents of a file changed in the PR."""

    filename: str
    status: str  # modified, added, deleted, renamed
    additions: int
    deletions: int
    patch_diff: str
    base_content: str | None = None
    head_content: str | None = None


@dataclass
class PRMetadata:
    """Complete metadata of an ingested Pull Request."""

    repo_owner: str
    repo_name: str
    pr_number: int
    title: str
    body: str
    state: str
    author: str
    base_sha: str
    head_sha: str
    base_ref: str = "main"
    head_ref: str = ""
    created_at: str = ""
    updated_at: str = ""
    html_url: str = ""
    linked_issues: list[str] = field(default_factory=list)
    issue_text: str = ""
    input_mode: str = "github"  # "github", "manual", "hybrid"
    source_repo_path: str = ""


@dataclass
class IngestedPR:
    """Full bundle retrieved from GitHub before widening and retrieval."""

    metadata: PRMetadata
    unified_diff: str
    changed_files: list[ChangedFileInfo]
    commits: list[CommitInfo]
    repo_tree: list[str]
    primary_language: str
    relevant_test_files: list[str]
    ci_workflows: dict[str, str] = field(default_factory=dict)
    raw_metadata: dict[str, Any] = field(default_factory=dict)
