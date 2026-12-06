"""Loader for the synthetic fixture repository.

Owner: Manasvi (`tests/fixtures/`).

Why this module exists: `Phases.md` Phase 0 requires a fixture repository with at
least three correct and three overfitted patches, and `Memory.md` D4 requires that
the overfitted ones *genuinely pass* the repository's own test suite. "Genuinely"
has to be checkable by running something, otherwise "overfitted" is a string in a
metadata file and the fixture proves nothing.

So this module can materialise the toy repository with any one patch applied and
run either test suite against it. `tests/unit/test_fixtures.py` uses that to assert
the property the whole project depends on:

* baseline (no patch)   → visible suite FAILS      (the bug is real)
* correct patch         → visible suite passes, hidden tests pass
* overfitted patch      → visible suite passes, hidden tests FAIL

Patches are stored as complete replacement files rather than diffs, so applying
one is a file copy — no `patch` binary, no diff library, identical on Windows and
Linux. The unified diff needed for `Instance.patch_diff` is generated from those
files with `difflib`, which is standard library (`Rules.md` R2.4).
"""

from __future__ import annotations

import difflib
import json
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from pinocchio.common.models import Instance

FIXTURES_DIR = Path(__file__).resolve().parent
TOY_REPO_DIR = FIXTURES_DIR / "toy_repo"
PATCHES_DIR = FIXTURES_DIR / "patches"
HIDDEN_DIR = FIXTURES_DIR / "hidden"
MANIFEST_PATH = FIXTURES_DIR / "manifest.json"

# Where a materialised copy places the hidden test file. Kept at the repository
# root so that `import toy` resolves without touching sys.path.
_HIDDEN_TEST_FILENAME = "hidden_test.py"


@dataclass(frozen=True)
class Bug:
    """One defect in the toy repository, with its ground truth."""

    bug_id: str
    issue_text: str
    gold_files: list[str]
    gold_functions: list[str]
    visible_tests: str
    hidden_tests: str
    overfit_mechanism: str


@dataclass(frozen=True)
class Patch:
    """One proposed fix for a `Bug`, with its known label."""

    patch_id: str
    bug_id: str
    label: bool
    """True = genuinely correct, False = overfitted."""


@dataclass(frozen=True)
class Manifest:
    """The fixture set: what bugs exist and which patches address them."""

    bugs: dict[str, Bug]
    patches: dict[str, Patch]


@dataclass(frozen=True)
class SuiteResult:
    """Outcome of running a pytest suite against a materialised repository."""

    passed: bool
    returncode: int
    output: str


def load_manifest() -> Manifest:
    """Read `manifest.json` into typed objects.

    Typed rather than returned as raw dicts because four people will read these
    fixtures and a misspelled key should fail at load, not silently produce an
    empty gold set that quietly inflates a retrieval metric.
    """
    raw = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    bugs = {
        entry["bug_id"]: Bug(
            bug_id=entry["bug_id"],
            issue_text=entry["issue_text"],
            gold_files=list(entry["gold_files"]),
            gold_functions=list(entry["gold_functions"]),
            visible_tests=entry["visible_tests"],
            hidden_tests=entry["hidden_tests"],
            overfit_mechanism=entry["overfit_mechanism"],
        )
        for entry in raw["bugs"]
    }
    patches = {
        entry["patch_id"]: Patch(
            patch_id=entry["patch_id"],
            bug_id=entry["bug_id"],
            label=bool(entry["label"]),
        )
        for entry in raw["patches"]
    }
    return Manifest(bugs=bugs, patches=patches)


def patch_file_paths(patch_id: str) -> list[Path]:
    """Every replacement file belonging to `patch_id`, relative to its patch directory."""
    root = PATCHES_DIR / patch_id
    if not root.is_dir():
        raise FileNotFoundError(f"no patch directory for {patch_id!r} at {root}")
    return sorted(p.relative_to(root) for p in root.rglob("*.py"))


def unified_diff(patch_id: str) -> str:
    """Generate the unified diff this patch represents against the buggy baseline.

    Produced rather than stored so that the diff can never drift out of sync with
    the replacement files — there is one source of truth, and it is the files.
    """
    chunks: list[str] = []
    for relative in patch_file_paths(patch_id):
        original = (TOY_REPO_DIR / relative).read_text(encoding="utf-8").splitlines(keepends=True)
        patched = (
            (PATCHES_DIR / patch_id / relative)
            .read_text(encoding="utf-8")
            .splitlines(keepends=True)
        )
        posix = relative.as_posix()
        chunks.extend(
            difflib.unified_diff(original, patched, fromfile=f"a/{posix}", tofile=f"b/{posix}")
        )
    return "".join(chunks)


def materialise(destination: Path, patch_id: str | None = None) -> Path:
    """Copy the toy repository to `destination`, optionally applying one patch.

    `patch_id=None` gives the unpatched baseline, which is what proves the bugs
    are real rather than assumed.
    """
    if destination.exists():
        shutil.rmtree(destination)
    shutil.copytree(TOY_REPO_DIR, destination)
    if patch_id is not None:
        root = PATCHES_DIR / patch_id
        for relative in patch_file_paths(patch_id):
            target = destination / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(root / relative, target)
    return destination


def run_suite(repo_dir: Path, target: str) -> SuiteResult:
    """Run pytest on `target` inside `repo_dir` and report whether it passed.

    Runs as a subprocess rather than in-process because the toy repository defines
    a module named `toy` that must be imported fresh for each patch. Importing six
    different versions of the same module into one interpreter is a cache problem
    waiting to produce a wrong answer, and a wrong answer here would invalidate the
    fixture that everything else is checked against.
    """
    completed = subprocess.run(
        [sys.executable, "-m", "pytest", target, "-q", "--no-header", "-p", "no:cacheprovider"],
        cwd=repo_dir,
        capture_output=True,
        text=True,
        check=False,
    )
    return SuiteResult(
        passed=completed.returncode == 0,
        returncode=completed.returncode,
        output=completed.stdout + completed.stderr,
    )


def run_visible_suite(repo_dir: Path, bug: Bug) -> SuiteResult:
    """Run the visible tests for `bug` — the tests a patch author for it was given.

    Scoped to one bug's test file rather than the whole `tests/` directory because
    the toy repository deliberately carries three independent defects at once. A
    patch for one of them leaves the other two failing, which says nothing about
    whether that patch is correct.
    """
    return run_suite(repo_dir, bug.visible_tests)


def run_hidden_suite(repo_dir: Path, bug: Bug) -> SuiteResult:
    """Run the hidden tests for `bug` against a materialised repository.

    The hidden test file is copied in at call time rather than living in the toy
    repository, because a patch author who could read it would no longer be able
    to write an overfitted patch by accident — which is the whole point.
    """
    shutil.copy2(HIDDEN_DIR / bug.hidden_tests, repo_dir / _HIDDEN_TEST_FILENAME)
    return run_suite(repo_dir, _HIDDEN_TEST_FILENAME)


def as_instances() -> list[Instance]:
    """Build a PINOCCHIO `Instance` for every fixture patch.

    Exists so that Phase 0 can check `common/models.py` against realistic data
    rather than only against values invented inside a test. It is not a dataset
    builder — those are Phase 1, live in `dataset/builders/`, and read real
    benchmarks.
    """
    manifest = load_manifest()
    instances: list[Instance] = []
    for patch in manifest.patches.values():
        bug = manifest.bugs[patch.bug_id]
        instances.append(
            Instance(
                instance_id=f"fixture::{patch.patch_id}",
                repo_url="fixture://toy_repo",
                base_commit="0" * 40,
                issue_text=bug.issue_text,
                patch_diff=unified_diff(patch.patch_id),
                label=patch.label,
                gold_files=list(bug.gold_files),
                gold_functions=list(bug.gold_functions),
                source="fixture",
                metadata={"bug_id": bug.bug_id, "overfit_mechanism": bug.overfit_mechanism},
            )
        )
    return instances
