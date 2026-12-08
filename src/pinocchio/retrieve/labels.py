"""Which code is the change, which is its test, and which is only nearby: from the diff's line numbers.

The jury is told that some evidence is "the changed code" and "its test", and that evidence is
protected: always kept, whatever the budget. So these labels must be right.

v3 guessed them from names, and on apache/commons-lang PR #1919 all three protected chunks were
wrong: "changed code" was simply the first function in the file (``getAllFields``), one "test"
was ``writeStaticField`` (its letters contain "test": wri-TE-ST-aticField), and the other was
just the first function of the test file. The function the PR changed was not protected at all.

v4 rules:

* **Changed code** (``diff_gold``, protected): a function whose lines the diff touches, in the
  repository as it was before the patch. A change outside every function (a field, an import)
  in a code file is protected as a small window of lines around it, never as a whole file.
  Changes to non-code files (a changelog, a README) are not protected: the diff already shows
  them, and they say nothing about whether the code is right. (PR #1918: v3 protected the whole
  78k-token ``changes.xml``.)
* **Its tests** (``test_gold``, protected): functions in test files (judged by the path, e.g.
  ``src/test/``, ``FooTest.java``, ``test_foo.py``) that the diff touches, or whose name names a
  changed function (``testWriteDeclaredStaticField`` for ``writeDeclaredStaticField``). At most
  ``MAX_PROTECTED_TESTS`` in total, touched ones first, then the smallest; the others stay as
  unprotected evidence and every test change is still in the diff. No "first function" fallback.
* Everything else is unprotected and competes for the budget.

Names are matched as whole words, so a change to ``get`` does not drag in every ``getX``.
"""

from __future__ import annotations

import re
from pathlib import PurePosixPath

from pinocchio.core.errors import GatewayError
from pinocchio.ingest.github.diffparse import Hunk, parse_unified_diff
from pinocchio.ingest.github.selection import CODE_SUFFIXES, is_test_path

WINDOW = 10
"""Lines kept on each side of a change that lies outside every function."""
MAX_PROTECTED_TESTS = 3
"""Most tests that are guaranteed a place. PR #1918 touches nine near-identical tests; all nine
in full would not fit a normal budget, and the diff shows each change anyway."""
MIN_NAME_LENGTH = 4
"""Shorter function names (add, get, run) are too common to find inside test names."""

Span = tuple[int, int]  # first and last line, 1-based, inclusive


def changed_regions(patch_diff: str) -> dict[str, list[Span]]:
    """For each file the patch modifies: the line ranges it changes, in the file BEFORE the patch.

    Files the patch creates are left out (they are not in the repository yet; the jury still
    sees them in the diff). An unreadable diff gives {} and the caller falls back to names.
    """
    try:
        patches = parse_unified_diff(patch_diff)
    except GatewayError:
        return {}
    regions: dict[str, list[Span]] = {}
    for fp in patches:
        if fp.old_path is None or fp.is_binary or not fp.hunks:
            continue
        regions[fp.old_path] = merge([hunk_span(h) for h in fp.hunks])
    return regions


def hunk_span(h: Hunk) -> Span:
    """The lines a hunk really changes, without its unchanged context lines.

    Example: context, context, -removed, +added, context starting at line 40 -> (42, 42).
    A pure insertion has no removed line; it is placed between the two lines around it.
    """
    old, new = len(h.old_lines), len(h.new_lines)
    first_removed = min(h.removed_at, default=old)
    first_added = min(h.added_at, default=new)
    lead = min(first_removed, first_added)  # unchanged lines before the change
    trail = min(old - 1 - max(h.removed_at, default=-1), new - 1 - max(h.added_at, default=-1))
    start, end = h.old_start + lead, h.old_start + old - 1 - trail
    if end < start:  # pure insertion: the lines just before and after the insertion point
        return max(1, start - 1), start
    return start, end


def merge(spans: list[Span]) -> list[Span]:
    out: list[Span] = []
    for s, e in sorted(spans):
        if out and s <= out[-1][1] + 1:
            out[-1] = (out[-1][0], max(out[-1][1], e))
        else:
            out.append((s, e))
    return out


def is_code_path(path: str) -> bool:
    """True for source code (by file extension); False for changelogs, docs, config."""
    return PurePosixPath(path).suffix.lower() in CODE_SUFFIXES


def overlaps(start: int, end: int, spans: list[Span]) -> bool:
    return any(s <= end and start <= e for s, e in spans)


def windows(spans: list[Span], n_lines: int, pad: int = WINDOW) -> list[Span]:
    """Each span widened by `pad` lines on both sides, kept inside the file, merged."""
    return merge([(max(1, s - pad), min(max(n_lines, 1), e + pad)) for s, e in spans])


def mentions(code: str, names: set[str]) -> bool:
    """True if the code uses one of the names as a whole word."""
    return any(re.search(rf"\b{re.escape(n)}\b", code) for n in names)


def names_a_changed_function(test_name: str, changed: set[str]) -> bool:
    """testWriteDeclaredStaticField names writeDeclaredStaticField; testGet does not name get."""
    t = test_name.lower()
    return any(len(c) >= MIN_NAME_LENGTH and c.lower() in t for c in changed)


def hunk_header_names(patch_diff: str) -> set[str]:
    """Fallback when the diff has no usable line numbers: the function named in each @@ header."""
    names: set[str] = set()
    for line in patch_diff.splitlines():
        if line.startswith("@@"):
            parts = line.split("@@")
            if len(parts) >= 3:
                m = re.findall(r"([A-Za-z_]\w*)\s*\(", parts[2])
                names.update(m[:1])  # the first name followed by "(" is the function
    return names


__all__ = [
    "MAX_PROTECTED_TESTS", "WINDOW", "changed_regions", "hunk_header_names", "hunk_span", "is_code_path", "is_test_path",
    "mentions", "merge", "names_a_changed_function", "overlaps", "windows",
]
