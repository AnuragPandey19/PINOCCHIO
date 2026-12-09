"""Link parsing and "Fixes #45" detection — pure text, no network."""

from __future__ import annotations

import pytest

from pinocchio.core.errors import InvalidGitHubLink
from pinocchio.ingest.github.links import (
    RepoRef,
    linked_issue_numbers,
    parse_pull_request_link,
    parse_repo_link,
)

SHOP = RepoRef("acme", "shop")


@pytest.mark.parametrize(
    "link",
    [
        "https://github.com/acme/shop/pull/7",
        "https://github.com/acme/shop/pull/7/files",
        "https://github.com/acme/shop/pull/7?diff=split#discussion",
        "http://www.github.com/acme/shop/pull/7/",
        "github.com/acme/shop/pull/7",
        "acme/shop/pull/7",  # copied without the host (found 10 Dec 2026: this was refused)
        "acme/shop/pull/7/files",
        "  acme/shop#7  ",
    ],
)
def test_pull_request_link_forms(link: str) -> None:
    ref = parse_pull_request_link(link)
    assert (ref.repo.owner, ref.repo.repo, ref.number) == ("acme", "shop", 7)
    assert ref.url == "https://github.com/acme/shop/pull/7"


@pytest.mark.parametrize(
    "link",
    ["", "https://gitlab.com/acme/shop/pull/7", "gitlab.com/acme/shop/pull/7", "https://github.com/acme/shop",
     "acme/shop#x", "acme/shop/issues/7"],
)
def test_bad_pull_request_link_is_rejected_with_an_example(link: str) -> None:
    with pytest.raises(InvalidGitHubLink, match="OWNER/REPO"):
        parse_pull_request_link(link)


@pytest.mark.parametrize(
    "link",
    [
        "https://github.com/acme/shop",
        "https://github.com/acme/shop.git",
        "https://github.com/acme/shop/",
        "git@github.com:acme/shop.git",
        "acme/shop",
    ],
)
def test_repo_link_forms(link: str) -> None:
    assert parse_repo_link(link) == SHOP


def test_pr_link_is_not_a_repo_link() -> None:
    with pytest.raises(InvalidGitHubLink):
        parse_repo_link("https://github.com/acme/shop/pull/7")


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        ("Fixes #3", [3]),
        ("closes #3 and resolves #9", [3, 9]),
        ("Fix: #12", [12]),
        ("RESOLVED acme/shop#4", [4]),
        ("fixes https://github.com/acme/shop/issues/5", [5]),
        ("fixes #3, fixes #3 again", [3]),
        ("fixes other/repo#3", []),
        ("see #3 for context", []),  # "see" is not a closing keyword
        ("prefixes #3", []),  # keyword must be a whole word
        ("", []),
    ],
)
def test_linked_issue_numbers(body: str, expected: list[int]) -> None:
    assert linked_issue_numbers(body, SHOP) == expected


@pytest.mark.parametrize("link", ["https://github.com/acme/shop/commit/abc1234", "acme/shop/commit/abc1234", "acme/shop@abc1234"])
def test_commit_link_forms(link: str) -> None:
    from pinocchio.ingest.github.links import parse_commit_link

    ref = parse_commit_link(link)
    assert (ref.repo.slug, ref.sha) == ("acme/shop", "abc1234")
