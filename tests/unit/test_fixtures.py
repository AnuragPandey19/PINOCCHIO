"""Tests for the synthetic fixture repository.

This file is where `Memory.md` D4 stops being a claim and becomes a measurement.
The fixture is only useful if the overfitted patches *genuinely* pass the visible
test suite — if they merely carry `"label": false` in a JSON file, then Phases 3
and 5 are being validated against nothing.

Three properties are asserted, by running pytest against a materialised copy of
the toy repository:

    baseline (no patch)  → visible suite FAILS   — the bugs are real
    correct patch        → visible suite passes, hidden tests pass
    overfitted patch     → visible suite passes, hidden tests FAIL

The third line is the phenomenon the entire project exists to detect.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from pinocchio.common.models import Instance
from tests.fixtures import fixture_repo
from tests.fixtures.fixture_repo import Patch

MANIFEST = fixture_repo.load_manifest()
_BY_ID = sorted(MANIFEST.patches.values(), key=lambda p: p.patch_id)
CORRECT_PATCHES = [p for p in _BY_ID if p.label]
OVERFITTED = [p for p in _BY_ID if not p.label]
ALL_PATCHES = CORRECT_PATCHES + OVERFITTED


def _ids(patches: list[Patch]) -> list[str]:
    return [p.patch_id for p in patches]


class TestFixtureShape:
    def test_phase_zero_requires_at_least_three_of_each(self) -> None:
        assert len(CORRECT_PATCHES) >= 3, "Phases.md Phase 0 requires >= 3 correct patches"
        assert len(OVERFITTED) >= 3, "Phases.md Phase 0 requires >= 3 overfitted patches"

    def test_every_patch_refers_to_a_known_bug(self) -> None:
        for patch in ALL_PATCHES:
            assert patch.bug_id in MANIFEST.bugs

    def test_every_bug_has_both_a_correct_and_an_overfitted_patch(self) -> None:
        """Pairing matters: it isolates the label from every other difference."""
        for bug_id in MANIFEST.bugs:
            labels = {p.label for p in MANIFEST.patches.values() if p.bug_id == bug_id}
            assert labels == {True, False}, f"{bug_id} lacks a matched pair"

    def test_every_bug_declares_retrieval_ground_truth(self) -> None:
        """PRD.md G5 — retrieval is measured against these, so they cannot be empty."""
        for bug in MANIFEST.bugs.values():
            assert bug.gold_files
            assert bug.gold_functions
            assert all("::" in location for location in bug.gold_functions)


class TestBaselineIsBroken:
    """If these pass, the "bugs" are not bugs and every patch is trivially correct."""

    @pytest.mark.parametrize("bug_id", sorted(MANIFEST.bugs))
    def test_unpatched_repository_fails_the_visible_tests(
        self, bug_id: str, tmp_path: Path
    ) -> None:
        bug = MANIFEST.bugs[bug_id]
        repo = fixture_repo.materialise(tmp_path / f"baseline-{bug_id}")
        result = fixture_repo.run_visible_suite(repo, bug)
        assert not result.passed, f"{bug_id} is not actually broken:\n{result.output}"

    # There is deliberately no "baseline also fails the hidden tests" case here.
    # Measured 2026-09-05: bug01's hidden tests *pass* on the unpatched repository,
    # because they check that genuine errors still propagate — which the buggy code
    # does. Its overfitted patch fails them by introducing a new defect (a bare
    # except) rather than by leaving the old one in place.
    #
    # That is a real distinction between two kinds of overfitting, and worth
    # keeping in the fixture rather than flattening: some patches hide the bug,
    # some patch around it and break something else. Asserting a uniform property
    # here would mean weakening the hidden tests to make a tidy invariant true.


class TestEveryPatchPassesTheVisibleSuite:
    """The defining property of an overfitted patch: it passes the tests it was given."""

    @pytest.mark.parametrize("patch", ALL_PATCHES, ids=_ids(ALL_PATCHES))
    def test_visible_suite_passes(self, patch: Patch, tmp_path: Path) -> None:
        bug = MANIFEST.bugs[patch.bug_id]
        repo = fixture_repo.materialise(tmp_path / patch.patch_id, patch.patch_id)
        result = fixture_repo.run_visible_suite(repo, bug)
        assert result.passed, (
            f"{patch.patch_id} must pass the visible suite — an overfitted patch that fails "
            f"its own tests is not overfitted, it is just broken:\n{result.output}"
        )


class TestHiddenTestsSeparateCorrectFromOverfitted:
    @pytest.mark.parametrize("patch", CORRECT_PATCHES, ids=_ids(CORRECT_PATCHES))
    def test_correct_patch_passes_hidden_tests(self, patch: Patch, tmp_path: Path) -> None:
        bug = MANIFEST.bugs[patch.bug_id]
        repo = fixture_repo.materialise(tmp_path / patch.patch_id, patch.patch_id)
        result = fixture_repo.run_hidden_suite(repo, bug)
        assert result.passed, (
            f"{patch.patch_id} is labelled correct but fails the hidden tests — "
            f"either the patch or the label is wrong:\n{result.output}"
        )

    @pytest.mark.parametrize("patch", OVERFITTED, ids=_ids(OVERFITTED))
    def test_overfitted_patch_fails_hidden_tests(self, patch: Patch, tmp_path: Path) -> None:
        """The lie, made measurable: passes what it was shown, fails what it was not."""
        bug = MANIFEST.bugs[patch.bug_id]
        repo = fixture_repo.materialise(tmp_path / patch.patch_id, patch.patch_id)
        result = fixture_repo.run_hidden_suite(repo, bug)
        assert not result.passed, (
            f"{patch.patch_id} is labelled overfitted but passes the hidden tests — "
            f"it may actually be correct, which would make this fixture misleading "
            f"({bug.overfit_mechanism}):\n{result.output}"
        )


class TestDiffGeneration:
    @pytest.mark.parametrize("patch", ALL_PATCHES, ids=_ids(ALL_PATCHES))
    def test_diff_is_non_empty_and_well_formed(self, patch: Patch) -> None:
        diff = fixture_repo.unified_diff(patch.patch_id)
        assert diff.strip(), f"{patch.patch_id} produced an empty diff"
        assert diff.startswith("--- a/")
        assert "+++ b/" in diff

    @pytest.mark.parametrize("patch", ALL_PATCHES, ids=_ids(ALL_PATCHES))
    def test_diff_touches_the_gold_files(self, patch: Patch) -> None:
        diff = fixture_repo.unified_diff(patch.patch_id)
        for gold_file in MANIFEST.bugs[patch.bug_id].gold_files:
            assert gold_file in diff


class TestInstancesBuildFromFixtures:
    """Exercises `common/models.py` against realistic data rather than invented values."""

    def test_one_instance_per_patch(self) -> None:
        instances = fixture_repo.as_instances()
        assert len(instances) == len(MANIFEST.patches)
        assert all(isinstance(i, Instance) for i in instances)

    def test_labels_match_the_manifest(self) -> None:
        by_id = {i.instance_id: i for i in fixture_repo.as_instances()}
        for patch in ALL_PATCHES:
            assert by_id[f"fixture::{patch.patch_id}"].label is patch.label

    def test_every_instance_carries_provenance_and_ground_truth(self) -> None:
        for instance in fixture_repo.as_instances():
            assert instance.source == "fixture"
            assert instance.gold_files
            assert instance.gold_functions
            assert instance.patch_diff.strip()
