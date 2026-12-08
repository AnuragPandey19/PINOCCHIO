"""Patch-file parsing and the "does this patch fit the code" check."""

from __future__ import annotations

import pytest

from pinocchio.core.errors import GatewayError
from pinocchio.ingest.github.diffparse import (
    apply_file_patch,
    hunk_mismatches,
    parse_unified_diff,
    patched_files,
)
from tests.gateway.fake_github import BILLING_BEFORE, BILLING_PATCH, OLD_NAME_BEFORE, PR_DIFF


def test_git_diff_with_modify_rename_and_add() -> None:
    patches = {p.base_path: p for p in parse_unified_diff(PR_DIFF)}
    assert patches["toy/billing.py"].status == "modified"
    assert patches["toy/old_name.py"].status == "renamed"
    assert patches["toy/old_name.py"].new_path == "toy/new_name.py"
    assert patches["tests/test_new.py"].status == "added"
    assert patches["tests/test_new.py"].old_path is None


def test_counts_added_and_removed_lines() -> None:
    (billing,) = parse_unified_diff(BILLING_PATCH)
    assert (billing.added_count, billing.removed_count) == (2, 0)


def test_plain_diff_without_git_header() -> None:
    (patch,) = parse_unified_diff(BILLING_PATCH)
    assert patch.base_path == "toy/billing.py"
    assert patch.status == "modified"
    assert patch.hunks[0].old_lines[0] == "def average_order_value(orders):"


def test_deleted_file() -> None:
    text = "--- a/old.py\n+++ /dev/null\n@@ -1,1 +0,0 @@\n-x = 1\n"
    (patch,) = parse_unified_diff(text)
    assert patch.status == "deleted"
    assert patch.new_path is None


def test_removed_line_that_looks_like_a_file_header_is_not_misread() -> None:
    """'-- old comment' removed shows as '--- old comment'; line counting keeps it in the hunk."""
    text = (
        "--- a/q.sql\n+++ b/q.sql\n@@ -1,2 +1,1 @@\n--- old comment\n select 1;\n"
        "--- a/r.sql\n+++ b/r.sql\n@@ -1 +1 @@\n-a\n+b\n"
    )
    patches = parse_unified_diff(text)
    assert [p.base_path for p in patches] == ["q.sql", "r.sql"]
    assert patches[0].hunks[0].old_lines == ("-- old comment", "select 1;")


def test_windows_line_endings_and_no_newline_marker() -> None:
    text = BILLING_PATCH.replace("\n", "\r\n") + "\\ No newline at end of file\r\n"
    (patch,) = parse_unified_diff(text)
    assert all("\r" not in line for line in patch.hunks[0].old_lines)
    assert hunk_mismatches(BILLING_BEFORE, patch) == []


def test_binary_change_is_flagged() -> None:
    text = "diff --git a/logo.png b/logo.png\nBinary files a/logo.png and b/logo.png differ\n"
    (patch,) = parse_unified_diff(text)
    assert patch.is_binary


def test_paths_with_spaces() -> None:
    text = "diff --git a/my dir/a.py b/my dir/a.py\nold mode 100644\nnew mode 100755\n"
    text += "--- a/my dir/a.py\n+++ b/my dir/a.py\n@@ -1 +1 @@\n-a\n+b\n"
    (patch,) = parse_unified_diff(text)
    assert patch.base_path == "my dir/a.py"


def test_text_without_changes_gives_nothing() -> None:
    assert parse_unified_diff("just some words\n") == []


def test_malformed_hunk_header_is_a_domain_error() -> None:
    with pytest.raises(GatewayError, match="malformed hunk header"):
        parse_unified_diff("--- a/x.py\n+++ b/x.py\n@@ nonsense @@\n")


class TestHunkMismatches:
    def test_patch_fits_its_base(self) -> None:
        (patch,) = parse_unified_diff(BILLING_PATCH)
        assert hunk_mismatches(BILLING_BEFORE, patch) == []

    def test_patch_fits_when_the_code_moved_down(self) -> None:
        """Like git apply: the block may sit at a different line than the header says."""
        (patch,) = parse_unified_diff(BILLING_PATCH)
        assert hunk_mismatches("import os\n\n" + BILLING_BEFORE, patch) == []

    def test_patch_does_not_fit_different_code(self) -> None:
        (patch,) = parse_unified_diff(BILLING_PATCH)
        other = BILLING_BEFORE.replace("len(orders)", "max(len(orders), 1)")
        problems = hunk_mismatches(other, patch)
        assert len(problems) == 1
        assert "toy/billing.py" in problems[0]


BILLING_AFTER = (
    "def average_order_value(orders):\n"
    "    if not orders:\n"
    "        return 0\n"
    "    total = sum(o.amount for o in orders)\n"
    "    return total / len(orders)\n"
)


class TestApplyPatch:
    def test_builds_the_after_version(self) -> None:
        (patch,) = parse_unified_diff(BILLING_PATCH)
        assert apply_file_patch(BILLING_BEFORE, patch) == BILLING_AFTER

    def test_works_when_the_code_moved(self) -> None:
        (patch,) = parse_unified_diff(BILLING_PATCH)
        assert (
            apply_file_patch("import os\n" + BILLING_BEFORE, patch) == "import os\n" + BILLING_AFTER
        )

    def test_pure_insertion_goes_after_the_named_line(self) -> None:
        text = "--- a/x.py\n+++ b/x.py\n@@ -2,0 +3,1 @@\n+inserted\n"
        (patch,) = parse_unified_diff(text)
        assert apply_file_patch("one\ntwo\nthree\n", patch) == "one\ntwo\ninserted\nthree\n"

    def test_refuses_code_it_does_not_fit(self) -> None:
        (patch,) = parse_unified_diff(BILLING_PATCH)
        with pytest.raises(GatewayError, match="cannot build the patched version"):
            apply_file_patch("something else\n", patch)

    def test_patched_files_follow_renames_and_skip_deletions(self) -> None:
        before = {
            "toy/billing.py": BILLING_BEFORE,
            "toy/old_name.py": OLD_NAME_BEFORE,
            "tests/test_new.py": "",
        }
        after = patched_files(PR_DIFF, before)
        assert after == {
            "toy/billing.py": BILLING_AFTER,
            "toy/new_name.py": OLD_NAME_BEFORE,
            "tests/test_new.py": "def test_empty():\n    assert True\n",
        }
        deleted = "--- a/old.py\n+++ /dev/null\n@@ -1 +0,0 @@\n-x = 1\n"
        assert patched_files(deleted, {"old.py": "x = 1\n"}) == {}
