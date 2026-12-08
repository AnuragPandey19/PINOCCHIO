"""From a gateway fetch to something the 8-stage pipeline can run (v3).

Owner: Anurag (`gateway/`).

The gateway produces a `GatewayResult` (an `Instance` + `ContextBundle`, plus the
whole project on disk when a snapshot was taken). The web pipeline wants a
*repository* (a folder plus a list of files to read) and an *assessment* (the
patch, the issue text, the CI status). This module does that translation, and
nothing else - no network, no database - so every rule here is unit-tested.

Rules, each chosen to stay honest and bounded:

* **Which files the pipeline reads.** A snapshot can hold thousands of files; the
  token optimizer must choose among candidates, not drown in them. So the
  manifest is: the files the patch changes, the related tests the gateway chose
  (with its recorded reasons), then source files from the SAME folders with the
  same extension, up to `max_files`. The selection and its reasons are returned
  so they can be shown and defended.
* **No snapshot?** The bundle's own files (before the patch) are written to a
  folder and used instead. Smaller context, but real files - never a diff
  pasted in place of a file.
* **CI status.** Read from GitHub's own results: any failed or timed-out job ->
  "FAIL"; all finished and successful -> "PASS"; jobs still running -> "PENDING";
  no results at all -> "UNKNOWN". Cancelled or skipped jobs are not counted as a
  pass. The jury is never told PASS without evidence.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from pinocchio.core.models import CICheck
from pinocchio.ingest.github.fetch import GatewayResult
from pinocchio.ingest.github.selection import is_test_path

FAILED = frozenset({"failure", "timed_out", "action_required", "startup_failure", "error"})
PASSED = frozenset({"success", "neutral"})
LANGUAGES = {
    ".py": "python", ".pyw": "python", ".java": "java", ".js": "javascript", ".jsx": "javascript",
    ".mjs": "javascript", ".ts": "typescript", ".tsx": "typescript", ".c": "cpp", ".cpp": "cpp",
    ".cc": "cpp", ".h": "cpp", ".hpp": "cpp", ".go": "go", ".rs": "rust",
}


def ci_status_from_checks(checks: tuple[CICheck, ...]) -> str:
    if not checks:
        return "UNKNOWN"
    conclusions = [(c.conclusion or "").lower() for c in checks]
    if any(c in FAILED for c in conclusions):
        return "FAIL"
    if any(c.status.lower() != "completed" or not c.conclusion for c in checks):
        return "PENDING"
    if all(c in PASSED for c in conclusions):
        return "PASS"
    return "UNKNOWN"


@dataclass(frozen=True)
class Selection:
    files: list[str]
    reasons: dict[str, str] = field(default_factory=dict)
    truncated: bool = False


def select_context_files(
    result: GatewayResult, available: list[str], max_files: int = 40
) -> Selection:
    """Pick the files the pipeline should read from `available` (snapshot paths)."""
    have = set(available)
    bundle = result.bundle
    chosen: dict[str, str] = {}

    def add(path: str, reason: str) -> None:
        if path in have and path not in chosen and len(chosen) < max_files:
            chosen[path] = reason

    for path, status in sorted(bundle.file_status.items()):
        if status != "added":
            add(path, f"changed by the patch ({status})")
    for path in sorted(bundle.changed_files):
        add(path, "changed by the patch")
    for path in sorted(bundle.test_files):
        add(path, f"related test: {bundle.test_reasons.get(path, 'chosen by the gateway')}")

    folders = {(str(PurePosixPath(p).parent), PurePosixPath(p).suffix) for p in bundle.changed_files}
    siblings = sorted(
        p
        for p in available
        if (str(PurePosixPath(p).parent), PurePosixPath(p).suffix) in folders
        and PurePosixPath(p).suffix in LANGUAGES
        and not is_test_path(p)
    )
    for path in siblings:
        add(path, "source file in the same folder as a changed file")
    wanted = len(set(bundle.changed_files) | set(bundle.test_files) | set(siblings))
    return Selection(files=list(chosen), reasons=chosen, truncated=wanted > len(chosen))


def write_bundle_files(result: GatewayResult, folder: Path) -> list[str]:
    """No snapshot: write the bundle's before-patch files to `folder`. Returns their paths."""
    written: list[str] = []
    files = {**result.bundle.test_files, **result.bundle.changed_files}
    for rel, text in sorted(files.items()):
        if not text:  # a file the patch creates had no content before it
            continue
        target = (folder / rel).resolve()
        if folder.resolve() not in target.parents:
            continue  # never write outside the folder, whatever the path says
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
        written.append(rel)
    return written


def language_counts(paths: list[str]) -> dict[str, int]:
    return dict(Counter(LANGUAGES.get(PurePosixPath(p).suffix.lower(), "other") for p in paths))
