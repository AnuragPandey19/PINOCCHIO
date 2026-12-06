"""Reading a patch file (a "unified diff") without needing git installed.

Owner: Anurag (`gateway/`).

A unified diff is the standard text format for "what changed". For the bug01
fixture it looks like this:

    --- a/toy/billing.py
    +++ b/toy/billing.py
    @@ -4,3 +4,5 @@ def average_order_value(orders):
         total = sum(o.amount for o in orders)
    +    if not orders:
    +        return 0
         return total / len(orders)

The `@@ -4,3 +4,5 @@` line is a *hunk header*: "in the old file, starting at line
4, take 3 lines; in the new file they become 5 lines starting at line 4". Lines
starting with a space are unchanged context, `-` lines were removed, `+` lines
were added.

This module is needed only for the "repo + patch file" input. For a pull
request, GitHub already reports which files changed.

It also answers one important question: does this patch actually fit this
version of the code? If the user names the wrong base commit, the old-side
lines of a hunk will not be found in the file, and verifying it would be
verifying nonsense.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from pinocchio.common.errors import GatewayError
from pinocchio.common.models import FileStatus

_HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


@dataclass(frozen=True)
class Hunk:
    old_start: int
    old_lines: tuple[str, ...]
    """Context + removed lines: what the base file must contain for the patch to apply."""
    new_lines: tuple[str, ...]
    """Context + added lines: what the region looks like after the patch."""
    added: int
    removed: int
    new_start: int = 0
    removed_at: tuple[int, ...] = ()
    """Positions in `old_lines` that are removed lines (the rest is context)."""
    added_at: tuple[int, ...] = ()
    """Positions in `new_lines` that are added lines (the rest is context)."""

    def removed_line_numbers(self) -> list[int]:
        """1-based line numbers, in the file BEFORE the patch, of the removed lines."""
        return [self.old_start + i for i in self.removed_at]

    def added_line_numbers(self) -> list[int]:
        """1-based line numbers, in the file AFTER the patch, of the added lines."""
        return [self.new_start + i for i in self.added_at]


@dataclass(frozen=True)
class FilePatch:
    old_path: str | None
    """Path before the patch; None when the patch creates the file."""
    new_path: str | None
    """Path after the patch; None when the patch deletes the file."""
    status: FileStatus
    hunks: tuple[Hunk, ...]
    is_binary: bool = False

    @property
    def base_path(self) -> str:
        """Where the file lives BEFORE the patch (the new path for created files)."""
        path = self.old_path if self.old_path is not None else self.new_path
        assert path is not None  # parse_unified_diff never builds a patch with neither
        return path

    @property
    def added_count(self) -> int:
        return sum(h.added for h in self.hunks)

    @property
    def removed_count(self) -> int:
        return sum(h.removed for h in self.hunks)


@dataclass
class _Building:
    """Mutable scratch state for one file while its diff lines are being read."""

    old_path: str | None = None
    new_path: str | None = None
    status: FileStatus | None = None
    is_binary: bool = False
    saw_paths: bool = False


def parse_unified_diff(text: str) -> list[FilePatch]:
    """Parse a git-style or plain unified diff into one `FilePatch` per file.

    Robust to the things real patch files contain: Windows line endings,
    "\\ No newline at end of file" markers, removed lines that themselves start
    with "--", blank context lines whose leading space an editor stripped, and
    `git diff --no-prefix` output without the a/ and b/ prefixes.
    """
    lines = [line.rstrip("\r") for line in text.split("\n")]
    patches: list[FilePatch] = []
    current: _Building | None = None
    hunks: list[Hunk] = []
    i = 0

    def finish() -> None:
        if current is not None and (
            current.saw_paths or current.status is not None or current.is_binary
        ):
            built = _finalise(current, hunks)
            if built is not None:
                patches.append(built)

    while i < len(lines):
        line = lines[i]
        if line.startswith("diff --git "):
            finish()
            current, hunks = _Building(), []
            current.old_path, current.new_path = _git_header_paths(line)
            i += 1
            continue
        if line.startswith("--- ") and i + 1 < len(lines) and lines[i + 1].startswith("+++ "):
            if current is None or current.saw_paths:
                # A plain diff (no "diff --git" line) starts each file here.
                finish()
                current, hunks = _Building(), []
            current.old_path = _diff_path(line[4:])
            current.new_path = _diff_path(lines[i + 1][4:])
            current.saw_paths = True
            i += 2
            continue
        if current is None:
            i += 1  # preamble: e-mail headers, commit message, etc.
            continue
        if line.startswith("new file mode"):
            current.status = "added"
        elif line.startswith("deleted file mode"):
            current.status = "deleted"
        elif line.startswith("rename from "):
            current.status, current.old_path = "renamed", line[len("rename from ") :]
        elif line.startswith("rename to "):
            current.status, current.new_path = "renamed", line[len("rename to ") :]
        elif line.startswith("Binary files ") or line.startswith("GIT binary patch"):
            current.is_binary = True
        elif line.startswith("@@"):
            hunk, i = _read_hunk(lines, i)
            hunks.append(hunk)
            continue
        i += 1
    finish()
    return patches


def _read_hunk(lines: list[str], start: int) -> tuple[Hunk, int]:
    """Read one hunk, using the header's line counts to know where it ends.

    Counting (instead of stopping at the first line that "looks like" a header)
    is what makes a removed line such as "-- old SQL comment" — which appears in
    the diff as "--- old SQL comment" — safe to parse.
    """
    match = _HUNK.match(lines[start])
    if match is None:
        raise GatewayError(f"malformed hunk header in patch: {lines[start]!r}")
    old_start = int(match[1])
    new_start = int(match[3])
    old_left = int(match[2]) if match[2] is not None else 1
    new_left = int(match[4]) if match[4] is not None else 1
    old: list[str] = []
    new: list[str] = []
    added = removed = 0
    removed_at: list[int] = []
    added_at: list[int] = []
    i = start + 1
    while i < len(lines) and (old_left > 0 or new_left > 0):
        line = lines[i]
        if line.startswith("\\"):
            i += 1  # "\ No newline at end of file"
            continue
        tag, body = (line[0], line[1:]) if line else (" ", "")
        if tag == " ":
            old.append(body)
            new.append(body)
            old_left -= 1
            new_left -= 1
        elif tag == "-":
            removed_at.append(len(old))
            old.append(body)
            old_left -= 1
            removed += 1
        elif tag == "+":
            added_at.append(len(new))
            new.append(body)
            new_left -= 1
            added += 1
        else:
            break  # counts in the header were wrong; stop rather than eat the next file
        i += 1
    while i < len(lines) and lines[i].startswith("\\"):
        i += 1
    hunk = Hunk(
        old_start, tuple(old), tuple(new), added, removed, new_start, tuple(removed_at),
        tuple(added_at),
    )  # fmt: skip
    return hunk, i


def _git_header_paths(line: str) -> tuple[str | None, str | None]:
    """'diff --git a/x y.py b/x y.py' -> ('x y.py', 'x y.py').

    Only a fallback: the ---/+++ lines and rename lines, when present, override it.
    Splitting on ' b/' (not on the first space) keeps paths with spaces intact.
    """
    rest = line[len("diff --git ") :].replace('"', "")
    if rest.startswith("a/") and " b/" in rest:
        old, new = rest[2:].split(" b/", 1)
        return old, new
    parts = rest.split(" ")
    if len(parts) == 2:
        return parts[0], parts[1]
    return None, None


def _diff_path(raw: str) -> str | None:
    """'a/toy/billing.py\\t2026-10-05 ...' -> 'toy/billing.py'; '/dev/null' -> None."""
    path = raw.split("\t", 1)[0].strip().strip('"')
    if path == "/dev/null":
        return None
    if path.startswith(("a/", "b/")):
        return path[2:]
    return path


def _finalise(state: _Building, hunks: list[Hunk]) -> FilePatch | None:
    old, new = state.old_path, state.new_path
    status = state.status
    if status == "added":
        old = None
    elif status == "deleted":
        new = None
    if old is None and new is None:
        return None
    if status is None:
        if old is None:
            status = "added"
        elif new is None:
            status = "deleted"
        elif old != new:
            status = "renamed"
        else:
            status = "modified"
    return FilePatch(old, new, status, tuple(hunks), state.is_binary)


def hunk_mismatches(base_text: str, patch: FilePatch) -> list[str]:
    """Return one message per hunk whose old-side lines are NOT in `base_text`.

    Like `git apply`, a hunk may sit at a different line number than its header
    claims (the file can have moved on a little) — what must match is the block of
    lines itself, contiguously. Line endings are ignored, so a patch made on
    Windows still matches a file stored with Unix line endings.
    """
    base = [line.rstrip("\r") for line in base_text.split("\n")]
    problems: list[str] = []
    for hunk in patch.hunks:
        block = list(hunk.old_lines)
        if not block:
            continue  # pure insertion into an empty region: nothing to match
        if not _contains_block(base, block, hunk.old_start - 1):
            problems.append(
                f"{patch.base_path}: the lines of hunk @@ -{hunk.old_start} were not found"
            )
    return problems


def _contains_block(base: list[str], block: list[str], hint: int) -> bool:
    size = len(block)
    if 0 <= hint <= len(base) - size and base[hint : hint + size] == block:
        return True
    return any(base[start : start + size] == block for start in range(len(base) - size + 1))


def apply_file_patch(base_text: str, patch: FilePatch) -> str:
    """The file's text AFTER the patch, computed locally from before-text + diff.

    No GitHub request: the after-version is fully determined by the before-version
    and the diff, so storing it as well would only create a second copy that could
    disagree with the first. Raises GatewayError if a hunk cannot be located (the
    same condition `hunk_mismatches` reports).
    """
    if patch.status == "added":
        lines: list[str] = []
        trailing_newline = True
    else:
        normalised = base_text.replace("\r\n", "\n")
        trailing_newline = normalised.endswith("\n")
        lines = normalised.split("\n")
        if trailing_newline:
            lines.pop()  # the empty string after the final newline is not a line
    cursor = 0
    for hunk in patch.hunks:
        block = list(hunk.old_lines)
        start = _locate(lines, block, hunk.old_start - 1, cursor)
        if start is None:
            raise GatewayError(
                f"{patch.base_path}: the lines of hunk @@ -{hunk.old_start} were not found; "
                "cannot build the patched version"
            )
        lines[start : start + len(block)] = list(hunk.new_lines)
        cursor = start + len(hunk.new_lines)
    text = "\n".join(lines)
    return text + "\n" if trailing_newline and lines else text


def patched_files(patch_diff: str, before: dict[str, str]) -> dict[str, str]:
    """After-patch text of every changed file, keyed by its path AFTER the patch.

    `before` is `ContextBundle.changed_files`. Deleted files are left out (they have
    no after-version); binary changes and files missing from `before` are skipped.
    """
    after: dict[str, str] = {}
    for patch in parse_unified_diff(patch_diff):
        if patch.is_binary or patch.new_path is None or patch.base_path not in before:
            continue
        after[patch.new_path] = apply_file_patch(before[patch.base_path], patch)
    return after


def _locate(lines: list[str], block: list[str], hint: int, cursor: int) -> int | None:
    """Where `block` sits in `lines`: at the header's position if possible, else the
    nearest match at or after the previous hunk, else anywhere."""
    size = len(block)
    if size == 0:
        # "@@ -5,0 +6,2 @@" means "insert after old line 5": index 5, i.e. hint + 1.
        return max(0, min(hint + 1, len(lines)))
    if 0 <= hint <= len(lines) - size and lines[hint : hint + size] == block:
        return hint
    last = len(lines) - size
    ordered: list[int] = list(range(cursor, last + 1)) + list(range(0, min(cursor, last + 1)))
    for start in ordered:
        if lines[start : start + size] == block:
            return start
    return None
