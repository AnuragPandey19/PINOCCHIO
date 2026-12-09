"""Choosing which test files and CI files to fetch — by plain rules, no AI.

Owner: Anurag (`gateway/`).

A real repository can hold thousands of files. The verifier needs a handful:
the tests that exercise the changed code, and the files that say how CI runs.
These rules are deliberately simple and explainable, because every choice is
recorded with its reason (`ContextBundle.test_reasons`) and must be defendable:

    changed file  toy/billing.py
    -> its "stem" is  billing
    -> tests whose own stem is billing:  tests/test_billing.py, billing_test.py,
       billing.test.js, BillingTest.java
    -> then tests whose stem starts with it:  tests/test_billing_edge_cases.py

This misses tests that exercise the code under an unrelated name. That is a
known limit, stated here and in the report, not hidden. Smarter selection
(reading imports, retrieval) is Harshita's indexing/retrieval work, planned for later.
"""

from __future__ import annotations

from pathlib import PurePosixPath

CODE_SUFFIXES = frozenset(
    {".py", ".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".java", ".kt", ".go", ".rb", ".rs",
     ".c", ".cc", ".cpp", ".h", ".hpp", ".cs", ".php", ".scala", ".swift"}
)  # fmt: skip

_TEST_DIRS = frozenset({"test", "tests", "testing", "__tests__", "spec", "specs"})

# Stems too generic to match tests by: every package has an __init__.py.
_GENERIC_STEMS = frozenset({"__init__", "__main__", "index", "main", "mod", "lib", "setup"})

CI_FILES = frozenset(
    {
        ".travis.yml",
        ".gitlab-ci.yml",
        "azure-pipelines.yml",
        ".circleci/config.yml",
        "Jenkinsfile",
        "tox.ini",
        "noxfile.py",
    }
)


def is_test_path(path: str) -> bool:
    """True for a source file that is a test, judged by its name or folder."""
    pure = PurePosixPath(path)
    if pure.suffix.lower() not in CODE_SUFFIXES:
        return False
    name = pure.name.lower()
    stem = pure.stem.lower()
    if name.startswith("test_") or stem.startswith("test_"):
        return True
    if stem.endswith(("_test", "_tests", "_spec", ".test", ".spec")):
        return True
    if pure.suffix in (".java", ".kt", ".scala", ".cs") and pure.stem.endswith(("Test", "Tests")):
        return True
    return any(part.lower() in _TEST_DIRS for part in pure.parts[:-1])


def source_stem(path: str) -> str | None:
    """The name a test of this file would carry, or None if it is too generic to use."""
    pure = PurePosixPath(path)
    stem = pure.stem
    if stem in _GENERIC_STEMS:
        # pkg/billing/__init__.py is tested as "billing"
        stem = pure.parent.name if pure.parent.name else stem
    if not stem or stem in _GENERIC_STEMS:
        return None
    return stem.lower()


def stem_of_test(path: str) -> str:
    """'tests/test_billing.py' -> 'billing'; 'BillingTest.java' -> 'billing'."""
    stem = PurePosixPath(path).stem
    for suffix in (".test", ".spec"):
        if stem.lower().endswith(suffix):
            stem = stem[: -len(suffix)]
    lowered = stem.lower()
    if lowered.startswith("test_"):
        return lowered[len("test_") :]
    for suffix in ("_tests", "_test", "_spec"):
        if lowered.endswith(suffix):
            return lowered[: -len(suffix)]
    for suffix in ("tests", "test"):
        if stem.endswith(suffix.capitalize()) and len(stem) > len(suffix):
            return lowered[: -len(suffix)]
    return lowered


def select_test_files(
    changed_paths: list[str], tree_paths: list[str], max_files: int
) -> tuple[dict[str, str], list[str]]:
    """Pick test files related to the changed files.

    Returns (path -> reason, warnings). Tests the patch itself edits are excluded:
    they are already in `changed_files`.
    """
    changed = set(changed_paths)
    tests = sorted(p for p in tree_paths if is_test_path(p) and p not in changed)
    stems = {
        p: s for p in changed_paths if not is_test_path(p) and (s := source_stem(p)) is not None
    }

    exact: dict[str, str] = {}
    prefix: dict[str, str] = {}
    for test in tests:
        name = stem_of_test(test)
        for source, stem in stems.items():
            if name == stem:
                exact.setdefault(test, f"test name matches changed file {source}")
            elif name.startswith(stem + "_"):
                prefix.setdefault(test, f"test name starts with changed file name {source}")

    ranked = {**exact, **{k: v for k, v in prefix.items() if k not in exact}}
    chosen = dict(list(ranked.items())[:max_files])
    warnings: list[str] = []
    if len(ranked) > max_files:
        warnings.append(
            f"{len(ranked) - max_files} more matching test file(s) were found but not fetched "
            f"(limit {max_files})"
        )
    patch_has_tests = any(is_test_path(p) for p in changed_paths)
    if stems and not chosen and not patch_has_tests:
        warnings.append(
            "no test file matches the changed files by name, and the patch touches no tests — "
            "the verifier will have no test evidence"
        )
    return chosen, warnings


def select_ci_files(tree_paths: list[str], max_files: int) -> tuple[list[str], list[str]]:
    """GitHub Actions workflows plus common CI/test-runner configs -> (paths, warnings)."""
    found = sorted(
        p
        for p in tree_paths
        if p in CI_FILES or (p.startswith(".github/workflows/") and p.endswith((".yml", ".yaml")))
    )
    warnings: list[str] = []
    if len(found) > max_files:
        warnings.append(
            f"{len(found) - max_files} more CI file(s) were found but not fetched "
            f"(limit {max_files})"
        )
    if not found:
        warnings.append("no CI configuration found in the repository")
    return found[:max_files], warnings
