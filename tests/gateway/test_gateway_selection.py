"""Rules for choosing test and CI files."""

from __future__ import annotations

import pytest

from pinocchio.ingest.github.selection import (
    is_test_path,
    select_ci_files,
    select_test_files,
    source_stem,
    stem_of_test,
)


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("tests/test_billing.py", True),
        ("toy/billing_test.py", True),
        ("web/src/cart.test.ts", True),
        ("web/src/cart.spec.js", True),
        ("src/main/java/BillingTest.java", True),
        ("tests/helpers.py", True),  # inside a test folder
        ("tests/data/orders.json", False),  # data, not code
        ("toy/billing.py", False),
        ("toy/contest.py", False),
        ("README.md", False),
    ],
)
def test_is_test_path(path: str, expected: bool) -> None:
    assert is_test_path(path) is expected


@pytest.mark.parametrize(
    ("path", "stem"),
    [
        ("tests/test_billing.py", "billing"),
        ("billing_test.go", "billing"),
        ("cart.test.ts", "cart"),
        ("BillingTest.java", "billing"),
        ("BillingTests.java", "billing"),
    ],
)
def test_stem_of_test(path: str, stem: str) -> None:
    assert stem_of_test(path) == stem


def test_package_init_uses_the_folder_name() -> None:
    assert source_stem("toy/billing/__init__.py") == "billing"
    assert source_stem("__init__.py") is None


TREE = [
    "toy/billing.py",
    "tests/test_billing.py",
    "tests/test_billing_edge.py",
    "tests/test_other.py",
    "tests/test_billingual.py",
]


def test_exact_matches_come_before_prefix_matches_and_unrelated_are_skipped() -> None:
    chosen, warnings = select_test_files(["toy/billing.py"], TREE, max_files=8)
    assert list(chosen) == ["tests/test_billing.py", "tests/test_billing_edge.py"]
    assert "toy/billing.py" in chosen["tests/test_billing.py"]
    assert warnings == []


def test_limit_is_reported_not_silent() -> None:
    chosen, warnings = select_test_files(["toy/billing.py"], TREE, max_files=1)
    assert list(chosen) == ["tests/test_billing.py"]
    assert "1 more matching test file" in warnings[0]


def test_tests_changed_by_the_patch_are_not_selected_again() -> None:
    chosen, _ = select_test_files(["toy/billing.py", "tests/test_billing.py"], TREE, 8)
    assert "tests/test_billing.py" not in chosen


def test_no_match_is_reported() -> None:
    chosen, warnings = select_test_files(["toy/payments.py"], TREE, 8)
    assert chosen == {}
    assert "no test file" in warnings[0]


def test_tests_only_inside_the_patch_is_not_reported_as_missing() -> None:
    """Real case (pallets/click#3493): the only matching test is edited by the patch itself."""
    chosen, warnings = select_test_files(["toy/billing.py", "tests/test_billing.py"], TREE[:2], 8)
    assert chosen == {}
    assert warnings == []


def test_ci_files() -> None:
    tree = [".github/workflows/ci.yml", ".github/workflows/notes.md", "tox.ini", "src/a.py"]
    found, warnings = select_ci_files(tree, max_files=10)
    assert found == [".github/workflows/ci.yml", "tox.ini"]
    assert warnings == []


def test_no_ci_is_reported() -> None:
    found, warnings = select_ci_files(["src/a.py"], max_files=10)
    assert found == []
    assert "no CI configuration" in warnings[0]
