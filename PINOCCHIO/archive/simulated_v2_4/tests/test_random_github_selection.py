import json

# Import the module under test
from scripts.run_random_github_evaluation import (
    discover_unique_prs,
    save_manifest,
)


# Helper to create deterministic candidate lists per page
def make_fetch_mock(pages):
    """Return a function that mimics _fetch_candidates returning predefined pages.

    ``pages`` is a dict ``{page_number: [spec, ...]}``.
    """

    def _mock(page, _per_page=100, _token=None):
        return pages.get(page, [])

    return _mock


def test_duplicate_candidates_within_single_page(monkeypatch):
    # Page 1 contains duplicates
    mock_pages = {1: ["owner/repo#1", "owner/repo#2", "owner/repo#1"]}
    monkeypatch.setattr(
        "scripts.run_random_github_evaluation._fetch_candidates",
        make_fetch_mock(mock_pages),
    )

    selected, failures = discover_unique_prs(requested=3, seed=42)
    # Expected unique specs are only two distinct PRs
    assert len(selected) == 2
    assert set(selected) == {"owner/repo#1", "owner/repo#2"}
    assert failures == []


def test_unique_selection_across_multiple_pages(monkeypatch):
    # Page 1 has two PRs, page 2 repeats one and adds a new one
    mock_pages = {
        1: ["a/b#1", "c/d#2"],
        2: ["a/b#1", "e/f#3"],
    }
    monkeypatch.setattr(
        "scripts.run_random_github_evaluation._fetch_candidates",
        make_fetch_mock(mock_pages),
    )

    selected, failures = discover_unique_prs(requested=3, seed=1)
    assert len(selected) == 3
    # Order may depend on shuffling, but all three unique specs must be present
    assert set(selected) == {"a/b#1", "c/d#2", "e/f#3"}
    assert failures == []


def test_insufficient_unique_prs(monkeypatch):
    # Only three distinct PRs across all pages, request five
    mock_pages = {
        1: ["x/y#10", "x/y#11"],
        2: ["x/y#10", "x/y#12"],
    }
    monkeypatch.setattr(
        "scripts.run_random_github_evaluation._fetch_candidates",
        make_fetch_mock(mock_pages),
    )

    selected, failures = discover_unique_prs(requested=5, seed=7)
    # Only three unique PRs are available
    assert len(selected) == 3
    assert set(selected) == {"x/y#10", "x/y#11", "x/y#12"}
    assert failures == []


def test_deterministic_selection_same_seed(monkeypatch):
    mock_pages = {1: ["a/b#1", "c/d#2", "e/f#3"]}
    monkeypatch.setattr(
        "scripts.run_random_github_evaluation._fetch_candidates",
        make_fetch_mock(mock_pages),
    )

    first, _ = discover_unique_prs(requested=3, seed=123)
    second, _ = discover_unique_prs(requested=3, seed=123)
    assert first == second


def test_selection_differs_with_different_seeds(monkeypatch):
    mock_pages = {1: ["a/b#1", "c/d#2", "e/f#3"]}
    monkeypatch.setattr(
        "scripts.run_random_github_evaluation._fetch_candidates",
        make_fetch_mock(mock_pages),
    )

    sel1, _ = discover_unique_prs(requested=3, seed=10)
    sel2, _ = discover_unique_prs(requested=3, seed=20)
    # With the same candidate list, a different seed should change the shuffle order
    # It's possible (though unlikely) to end up with the same ordering; we guard against that
    assert sel1 != sel2 or set(sel1) != set(sel2)


def test_save_manifest_creates_correct_json(tmp_path):
    seed = 99
    requested = 2
    selected = ["owner/repo#5", "owner2/repo2#6"]
    manifest_path = tmp_path / "manifest.json"
    save_manifest(manifest_path, seed, requested, selected)

    data = json.loads(manifest_path.read_text())
    assert data["seed"] == seed
    assert data["requested_count"] == requested
    assert data["selected_count"] == len(selected)
    assert data["unique_count"] == len(set(selected))
    assert len(data["pr_entries"]) == len(selected)
    # Verify each entry contains required fields
    for entry, spec in zip(data["pr_entries"], selected, strict=True):
        owner, repo_pr = spec.split("/")
        repo, number = repo_pr.split("#")
        assert entry["owner"] == owner
        assert entry["repo"] == repo
        assert entry["pr_number"] == int(number)
        assert entry["url"].endswith(f"/{owner}/{repo}/pull/{number}")
