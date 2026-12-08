"""The gateway end to end, against the fake GitHub in fake_github.py."""

from __future__ import annotations

from pathlib import Path

import pytest

from pinocchio.core.errors import GatewayError, GitHubRequestFailed, PatchDoesNotApply
from pinocchio.ingest.github.fetch import Gateway, Limits
from tests.gateway.fake_github import (
    API,
    BASE_TIP,
    BILLING_BEFORE,
    BILLING_PATCH,
    FILES_AT_MERGE_BASE,
    HEAD,
    MERGE_BASE,
    OLD_NAME_BEFORE,
    PR_DIFF,
    add_commit,
    add_repository_files,
    add_tarball,
    shop_pull_request,
    shop_repository,
)


class TestPullRequest:
    def test_instance_carries_the_patch_and_the_intent(self) -> None:
        result = Gateway(shop_pull_request().client()).fetch_pull_request(
            "https://github.com/acme/shop/pull/7"
        )
        inst = result.instance
        assert inst.instance_id == f"acme__shop__pr7__{HEAD[:7]}"
        assert inst.patch_diff == PR_DIFF
        assert inst.issue_text.startswith("Crash on empty orders")
        assert inst.metadata["issue_source"] == "linked issue #3"
        assert inst.label is None  # a live PR has no ground truth
        assert inst.source == "github"

    def test_base_commit_is_the_merge_base_not_the_branch_tip(self) -> None:
        result = Gateway(shop_pull_request().client()).fetch_pull_request("acme/shop#7")
        assert result.instance.base_commit == MERGE_BASE
        assert result.instance.base_commit != BASE_TIP
        assert result.instance.metadata["base_branch_sha"] == BASE_TIP

    def test_changed_files_are_before_patch_copies(self) -> None:
        bundle = Gateway(shop_pull_request().client()).fetch_pull_request("acme/shop#7").bundle
        assert bundle.changed_files["toy/billing.py"] == BILLING_BEFORE
        assert bundle.changed_files["toy/old_name.py"] == OLD_NAME_BEFORE  # keyed by OLD path
        assert bundle.changed_files["tests/test_new.py"] == ""  # created by the patch
        assert bundle.file_status == {
            "toy/billing.py": "modified",
            "toy/old_name.py": "renamed",
            "tests/test_new.py": "added",
        }
        assert bundle.renames == {"toy/old_name.py": "toy/new_name.py"}

    def test_related_tests_and_ci_files_are_fetched_with_reasons(self) -> None:
        bundle = Gateway(shop_pull_request().client()).fetch_pull_request("acme/shop#7").bundle
        assert list(bundle.test_files) == ["tests/test_billing.py", "tests/test_billing_edge.py"]
        assert "toy/billing.py" in bundle.test_reasons["tests/test_billing.py"]
        assert set(bundle.ci_files) == {".github/workflows/ci.yml", "tox.ini"}

    def test_ci_results_from_both_github_systems(self) -> None:
        bundle = Gateway(shop_pull_request().client()).fetch_pull_request("acme/shop#7").bundle
        summary = {(c.name, c.source, c.status, c.conclusion) for c in bundle.ci_checks}
        assert summary == {
            ("pytest (3.11)", "check_run", "completed", "success"),
            ("lint", "check_run", "in_progress", None),
            ("ci/travis", "commit_status", "completed", "failure"),
        }
        assert any("still running" in w for w in bundle.warnings)

    def test_counts_github_requests(self) -> None:
        fake = shop_pull_request()
        result = Gateway(fake.client()).fetch_pull_request("acme/shop#7")
        assert result.api_calls == len(fake.requests)
        assert result.authenticated is True

    def test_no_linked_issue_falls_back_to_the_pr_description(self) -> None:
        fake = shop_pull_request(body="Return 0 for an empty order list.")
        inst = Gateway(fake.client()).fetch_pull_request("acme/shop#7").instance
        assert inst.metadata["issue_source"] == "pr_description"
        assert (
            inst.issue_text == "Fix crash on empty order list\n\nReturn 0 for an empty order list."
        )

    def test_empty_description_is_warned_about(self) -> None:
        bundle = (
            Gateway(shop_pull_request(body="").client()).fetch_pull_request("acme/shop#7").bundle
        )
        assert any("empty description" in w for w in bundle.warnings)

    def test_linked_number_that_is_a_pull_request_is_skipped(self) -> None:
        fake = shop_pull_request()
        fake.add_json(f"{API}/issues/3", {"number": 3, "title": "a PR", "pull_request": {}})
        inst = Gateway(fake.client()).fetch_pull_request("acme/shop#7").instance
        assert inst.metadata["issue_source"] == "pr_description"

    def test_ci_permission_denied_is_a_warning_not_a_crash(self) -> None:
        fake = shop_pull_request()
        fake.add_json(f"{API}/commits/{HEAD}/check-runs", {"message": "no access"}, status=403)
        bundle = Gateway(fake.client()).fetch_pull_request("acme/shop#7").bundle
        assert any("could not read check runs" in w for w in bundle.warnings)
        assert [c.name for c in bundle.ci_checks] == ["ci/travis"]

    def test_other_ci_errors_are_not_swallowed(self) -> None:
        fake = shop_pull_request()
        fake.add_json(f"{API}/commits/{HEAD}/check-runs", {"message": "teapot"}, status=418)
        with pytest.raises(GitHubRequestFailed):
            Gateway(fake.client()).fetch_pull_request("acme/shop#7")

    def test_no_ci_at_all_is_warned_about(self) -> None:
        fake = shop_pull_request()
        fake.add_json(f"{API}/commits/{HEAD}/check-runs", {"total_count": 0, "check_runs": []})
        fake.add_json(f"{API}/commits/{HEAD}/status", {"state": "pending", "statuses": []})
        bundle = Gateway(fake.client()).fetch_pull_request("acme/shop#7").bundle
        assert bundle.ci_checks == ()
        assert any("no CI results" in w for w in bundle.warnings)

    def test_merge_base_failure_falls_back_with_a_warning(self) -> None:
        fake = shop_pull_request()
        del fake.routes[f"{API}/compare/{BASE_TIP}...{HEAD}"]
        add_repository_files(fake, BASE_TIP, FILES_AT_MERGE_BASE)
        result = Gateway(fake.client()).fetch_pull_request("acme/shop#7")
        assert result.instance.base_commit == BASE_TIP
        assert any("could not compute the merge base" in w for w in result.bundle.warnings)

    def test_file_limit_is_reported(self) -> None:
        limits = Limits(max_changed_files=1)
        bundle = (
            Gateway(shop_pull_request().client(), limits).fetch_pull_request("acme/shop#7").bundle
        )
        assert list(bundle.changed_files) == ["toy/billing.py"]
        assert any("only the first 1" in w for w in bundle.warnings)

    def test_oversized_file_is_skipped_with_a_warning(self) -> None:
        limits = Limits(max_file_bytes=60)  # billing.py is 106 bytes; old_name.py is 10
        bundle = (
            Gateway(shop_pull_request().client(), limits).fetch_pull_request("acme/shop#7").bundle
        )
        assert "toy/billing.py" not in bundle.changed_files
        assert "toy/old_name.py" in bundle.changed_files
        assert any("toy/billing.py: skipped" in w and "60-byte limit" in w for w in bundle.warnings)

    def test_nothing_readable_is_an_error_not_an_empty_bundle(self) -> None:
        fake = shop_pull_request()
        fake.add_json(
            f"{API}/pulls/7/files", [{"filename": "toy/billing.py", "status": "modified"}]
        )
        with pytest.raises(GatewayError, match="no readable text file"):
            Gateway(fake.client(), Limits(max_file_bytes=10)).fetch_pull_request("acme/shop#7")


class TestPatchFile:
    def test_happy_path(self) -> None:
        result = Gateway(shop_repository().client()).fetch_patch(
            "https://github.com/acme/shop", BILLING_PATCH, issue_number=3
        )
        assert result.instance.base_commit == MERGE_BASE
        assert result.instance.instance_id.startswith("acme__shop__patch-")
        assert result.instance.issue_text.startswith("Crash on empty orders")
        assert result.bundle.changed_files == {"toy/billing.py": BILLING_BEFORE}
        assert "tests/test_billing.py" in result.bundle.test_files
        assert result.bundle.ci_checks == ()
        assert any("never pushed to GitHub" in w for w in result.bundle.warnings)

    def test_same_patch_same_id(self) -> None:
        first = Gateway(shop_repository().client()).fetch_patch("acme/shop", BILLING_PATCH)
        second = Gateway(shop_repository().client()).fetch_patch("acme/shop", BILLING_PATCH)
        assert first.instance.instance_id == second.instance.instance_id

    def test_issue_text_instead_of_number(self) -> None:
        result = Gateway(shop_repository().client()).fetch_patch(
            "acme/shop", BILLING_PATCH, issue_text="crashes on []"
        )
        assert result.instance.issue_text == "crashes on []"

    def test_missing_issue_is_warned_about(self) -> None:
        result = Gateway(shop_repository().client()).fetch_patch("acme/shop", BILLING_PATCH)
        assert result.instance.issue_text == ""
        assert any("no issue given" in w for w in result.bundle.warnings)

    def test_patch_for_different_code_is_refused(self) -> None:
        wrong = BILLING_PATCH.replace(" total = sum", " total = add")
        with pytest.raises(PatchDoesNotApply, match="toy/billing.py"):
            Gateway(shop_repository().client()).fetch_patch("acme/shop", wrong)

    def test_force_turns_the_mismatch_into_a_warning(self) -> None:
        wrong = BILLING_PATCH.replace(" total = sum", " total = add")
        result = Gateway(shop_repository().client()).fetch_patch("acme/shop", wrong, force=True)
        assert any("mismatch ignored" in w for w in result.bundle.warnings)

    def test_patch_naming_a_file_that_does_not_exist_is_refused(self) -> None:
        ghost = BILLING_PATCH.replace("toy/billing.py", "toy/ghost.py")
        with pytest.raises(PatchDoesNotApply, match="does not exist"):
            Gateway(shop_repository().client()).fetch_patch("acme/shop", ghost)

    def test_not_a_diff(self) -> None:
        with pytest.raises(GatewayError, match="no file changes"):
            Gateway(shop_repository().client()).fetch_patch("acme/shop", "hello\n")

    def test_issue_number_and_text_together_is_a_programming_error(self) -> None:
        with pytest.raises(ValueError, match="not both"):
            Gateway(shop_repository().client()).fetch_patch(
                "acme/shop", BILLING_PATCH, issue_number=3, issue_text="x"
            )


class TestCommit:
    """A commit is a change too: how a CI failure with no pull request gets verified."""

    SHA = "6" * 40

    def test_commit_is_compared_with_its_parent(self) -> None:
        fake = shop_repository()
        add_commit(fake, self.SHA, [MERGE_BASE], "Fix crash\n\nFixes #3")
        result = Gateway(fake.client()).fetch(f"https://github.com/acme/shop/commit/{self.SHA}")
        inst = result.instance
        assert inst.base_commit == MERGE_BASE
        assert inst.instance_id == f"acme__shop__commit-{self.SHA[:12]}"
        assert inst.metadata["input_kind"] == "commit"
        assert inst.metadata["issue_source"] == "linked issue #3"
        assert result.bundle.changed_files == {"toy/billing.py": BILLING_BEFORE}
        assert [(c.name, c.conclusion) for c in result.bundle.ci_checks] == [("tests", "failure")]

    def test_commit_message_is_the_intent_when_no_issue_is_linked(self) -> None:
        fake = shop_repository()
        add_commit(fake, self.SHA, [MERGE_BASE], "Return 0 for empty orders")
        inst = Gateway(fake.client()).fetch(f"acme/shop@{self.SHA}").instance
        assert inst.metadata["issue_source"] == "commit_message"
        assert inst.issue_text == "Return 0 for empty orders"

    def test_first_commit_has_nothing_to_compare_with(self) -> None:
        fake = shop_repository()
        add_commit(fake, self.SHA, [], "Initial commit")
        with pytest.raises(GatewayError, match="first commit"):
            Gateway(fake.client()).fetch(f"acme/shop@{self.SHA}")

    def test_merge_commit_is_flagged(self) -> None:
        fake = shop_repository()
        add_commit(fake, self.SHA, [MERGE_BASE, "7" * 40], "Merge branch 'fix'")
        result = Gateway(fake.client()).fetch(f"acme/shop@{self.SHA}")
        assert any("merge commit" in w for w in result.bundle.warnings)


def test_repository_link_is_not_one_change() -> None:
    with pytest.raises(GatewayError, match="scan it"):
        Gateway(shop_repository().client()).fetch("https://github.com/acme/shop")


class TestAttachSnapshot:
    def test_records_the_folder_and_counts_the_request(self, tmp_path: Path) -> None:
        fake = shop_pull_request()
        add_tarball(fake, MERGE_BASE, {"toy/billing.py": BILLING_BEFORE.encode()})
        gateway = Gateway(fake.client())
        result = gateway.attach_snapshot(gateway.fetch("acme/shop#7"), tmp_path)
        assert result.snapshot_dir == (tmp_path / f"acme__shop__{MERGE_BASE[:12]}").as_posix()
        assert result.api_calls == len(fake.requests) - 1  # the redirect target is not GitHub API

    def test_failure_keeps_the_fetch_and_explains(self, tmp_path: Path) -> None:
        gateway = Gateway(shop_pull_request().client())  # no tarball route -> 404
        result = gateway.attach_snapshot(gateway.fetch("acme/shop#7"), tmp_path)
        assert result.snapshot_dir is None
        assert any("project files were not downloaded" in w for w in result.bundle.warnings)
