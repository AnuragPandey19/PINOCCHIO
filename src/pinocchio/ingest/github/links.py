"""Understanding the links a user types, and the issue a pull request points at.

Owner: Anurag (`gateway/`).

Two jobs, both pure text processing (no network), so both are fully unit-tested:

1. Turn "https://github.com/psf/requests/pull/6767" (or "psf/requests#6767")
   into owner="psf", repo="requests", number=6767.
2. Find which issue a pull request says it fixes. GitHub links an issue to a PR
   when the PR description says e.g. "Fixes #45" — the same keywords are used
   here: close/closes/closed, fix/fixes/fixed, resolve/resolves/resolved.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from pinocchio.core.errors import InvalidGitHubLink

# GitHub owner and repository names: letters, digits, '-', '_' and '.'.
_NAME = r"[A-Za-z0-9_.-]+"

# The host is optional: "apache/commons-lang/pull/1919" (copied from the middle of a link) works too.
_PR_URL = re.compile(
    rf"^(?:(?:https?://)?(?:www\.)?github\.com/)?(?P<owner>{_NAME})/(?P<repo>{_NAME})"
    r"/pulls?/(?P<number>\d+)(?:[/?#].*)?$"
)
_PR_SHORT = re.compile(rf"^(?P<owner>{_NAME})/(?P<repo>{_NAME})#(?P<number>\d+)$")

_COMMIT_URL = re.compile(
    rf"^(?:(?:https?://)?(?:www\.)?github\.com/)?(?P<owner>{_NAME})/(?P<repo>{_NAME})"
    r"/commit/(?P<sha>[0-9a-fA-F]{7,40})(?:[/?#].*)?$"
)
_COMMIT_SHORT = re.compile(rf"^(?P<owner>{_NAME})/(?P<repo>{_NAME})@(?P<sha>[0-9a-fA-F]{{7,40}})$")

_REPO_URL = re.compile(
    rf"^(?:https?://)?(?:www\.)?github\.com/(?P<owner>{_NAME})/(?P<repo>{_NAME}?)"
    r"(?:\.git)?/?(?:[?#].*)?$"
)
_REPO_SSH = re.compile(rf"^git@github\.com:(?P<owner>{_NAME})/(?P<repo>{_NAME}?)(?:\.git)?$")
_REPO_SHORT = re.compile(rf"^(?P<owner>{_NAME})/(?P<repo>{_NAME})$")

_CLOSING = re.compile(
    r"\b(?:close[sd]?|fix(?:e[sd])?|resolve[sd]?)\s*:?\s+"
    r"(?:"
    rf"https?://github\.com/(?P<url_owner>{_NAME})/(?P<url_repo>{_NAME})/issues/(?P<url_num>\d+)"
    r"|"
    rf"(?:(?P<ref_owner>{_NAME})/(?P<ref_repo>{_NAME}))?#(?P<ref_num>\d+)"
    r")",
    re.IGNORECASE,
)

PR_EXAMPLE = "https://github.com/OWNER/REPO/pull/NUMBER (or OWNER/REPO#NUMBER)"
COMMIT_EXAMPLE = "https://github.com/OWNER/REPO/commit/SHA (or OWNER/REPO@SHA)"
REPO_EXAMPLE = "https://github.com/OWNER/REPO (or OWNER/REPO)"


@dataclass(frozen=True)
class RepoRef:
    owner: str
    repo: str

    @property
    def slug(self) -> str:
        return f"{self.owner}/{self.repo}"

    @property
    def url(self) -> str:
        return f"https://github.com/{self.slug}"

    @property
    def api(self) -> str:
        """Prefix for every REST call about this repository."""
        return f"/repos/{self.slug}"


@dataclass(frozen=True)
class PullRequestRef:
    repo: RepoRef
    number: int

    @property
    def url(self) -> str:
        return f"{self.repo.url}/pull/{self.number}"


@dataclass(frozen=True)
class CommitRef:
    repo: RepoRef
    sha: str
    """As typed: may be short (7+ characters). GitHub expands it."""

    @property
    def url(self) -> str:
        return f"{self.repo.url}/commit/{self.sha}"


def classify_link(text: str) -> PullRequestRef | CommitRef | RepoRef:
    """Work out what kind of GitHub link the user typed.

    A pull request or a commit is ONE change that can be verified. A repository is
    the whole project: it is scanned for things that can be verified.
    """
    for parse in (parse_pull_request_link, parse_commit_link, parse_repo_link):
        try:
            return parse(text)
        except InvalidGitHubLink:
            continue
    raise InvalidGitHubLink(text, f"{PR_EXAMPLE}, {COMMIT_EXAMPLE} or {REPO_EXAMPLE}")


def parse_commit_link(text: str) -> CommitRef:
    """Accepts https://github.com/OWNER/REPO/commit/SHA or OWNER/REPO@SHA."""
    cleaned = text.strip()
    match = _COMMIT_URL.match(cleaned) or _COMMIT_SHORT.match(cleaned)
    if match is None:
        raise InvalidGitHubLink(text, COMMIT_EXAMPLE)
    return CommitRef(RepoRef(match["owner"], _strip_git(match["repo"])), match["sha"].lower())


def parse_pull_request_link(text: str) -> PullRequestRef:
    """Accepts a full PR URL (any tab: /files, /commits, ...), the same without the host
    (OWNER/REPO/pull/NUMBER), or OWNER/REPO#NUMBER."""
    cleaned = text.strip()
    match = _PR_URL.match(cleaned) or _PR_SHORT.match(cleaned)
    if match is None:
        raise InvalidGitHubLink(text, PR_EXAMPLE)
    repo = RepoRef(match["owner"], _strip_git(match["repo"]))
    return PullRequestRef(repo, int(match["number"]))


def parse_repo_link(text: str) -> RepoRef:
    """Accepts https://github.com/OWNER/REPO(.git), git@github.com:OWNER/REPO.git, OWNER/REPO."""
    cleaned = text.strip()
    match = _REPO_URL.match(cleaned) or _REPO_SSH.match(cleaned) or _REPO_SHORT.match(cleaned)
    if match is None or not match["repo"]:
        raise InvalidGitHubLink(text, REPO_EXAMPLE)
    return RepoRef(match["owner"], _strip_git(match["repo"]))


def linked_issue_numbers(description: str, repo: RepoRef) -> list[int]:
    """Issue numbers in THIS repository that the PR description says it closes.

    References to other repositories ("fixes other/repo#3") are ignored: the
    gateway only reads issues from the repository it is verifying. Order is kept
    (the first one mentioned is usually the main one) and duplicates are dropped.
    """
    numbers: list[int] = []
    for match in _CLOSING.finditer(description):
        if match["url_num"] is not None:
            owner, name, number = match["url_owner"], match["url_repo"], match["url_num"]
        else:
            owner, name, number = match["ref_owner"], match["ref_repo"], match["ref_num"]
        if owner is not None and (owner.lower(), name.lower()) != (
            repo.owner.lower(),
            repo.repo.lower(),
        ):
            continue
        value = int(number)
        if value not in numbers:
            numbers.append(value)
    return numbers


def _strip_git(name: str) -> str:
    return name[:-4] if name.endswith(".git") else name
