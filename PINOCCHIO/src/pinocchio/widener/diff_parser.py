"""Unified diff parser for extracting changed files, line numbers, and hunks.

Extracts line ranges, added lines, deleted lines, and hunk headers without requiring
external diff binaries.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field


@dataclass
class DiffHunk:
    """A single hunk within a unified diff."""

    old_start: int
    old_count: int
    new_start: int
    new_count: int
    header: str
    added_lines: list[tuple[int, str]] = field(default_factory=list)  # (new_lineno, content)
    deleted_lines: list[tuple[int, str]] = field(default_factory=list)  # (old_lineno, content)
    context_lines: list[str] = field(default_factory=list)

    @property
    def new_line_range(self) -> tuple[int, int]:
        if self.new_count == 0:
            return (self.new_start, self.new_start)
        return (self.new_start, self.new_start + self.new_count - 1)


@dataclass
class FileDiff:
    """Parsed diff for a single file."""

    old_path: str
    new_path: str
    hunks: list[DiffHunk] = field(default_factory=list)
    added_lines: list[str] = field(default_factory=list)
    deleted_lines: list[str] = field(default_factory=list)
    raw_diff: str = ""

    @property
    def path(self) -> str:
        return self.new_path if self.new_path != "/dev/null" else self.old_path

    @property
    def changed_line_ranges(self) -> list[tuple[int, int]]:
        """List of (start, end) 1-indexed line ranges changed in the new file."""
        return [hunk.new_line_range for hunk in self.hunks if hunk.new_count > 0]


_HUNK_HEADER_RE = re.compile(
    r"^@@\s+-(?P<old_start>\d+)(?:,(?P<old_count>\d+))?\s+\+(?P<new_start>\d+)(?:,(?P<new_count>\d+))?\s+@@(?P<section>.*)$"
)


def parse_unified_diff(diff_text: str) -> list[FileDiff]:
    """Parse a unified diff string into a list of FileDiff objects."""
    if not diff_text or not diff_text.strip():
        return []

    lines = diff_text.splitlines()
    files: list[FileDiff] = []
    current_file: FileDiff | None = None
    current_hunk: DiffHunk | None = None

    old_lineno = 0
    new_lineno = 0

    i = 0
    while i < len(lines):
        line = lines[i]

        if line.startswith("--- "):
            old_path = line[4:].strip()
            if old_path.startswith("a/"):
                old_path = old_path[2:]
            # Next line should be +++
            new_path = ""
            if i + 1 < len(lines) and lines[i + 1].startswith("+++ "):
                i += 1
                new_path = lines[i][4:].strip()
                if new_path.startswith("b/"):
                    new_path = new_path[2:]
            raw_hdr = f"--- a/{old_path}\n+++ b/{new_path}"
            current_file = FileDiff(old_path=old_path, new_path=new_path, raw_diff=raw_hdr)
            files.append(current_file)
            current_hunk = None
            i += 1
            continue

        match = _HUNK_HEADER_RE.match(line)
        if match:
            old_start = int(match.group("old_start"))
            old_count = int(match.group("old_count") or 1)
            new_start = int(match.group("new_start"))
            new_count = int(match.group("new_count") or 1)
            header = match.group("section").strip()

            current_hunk = DiffHunk(
                old_start=old_start,
                old_count=old_count,
                new_start=new_start,
                new_count=new_count,
                header=header,
            )
            if current_file is not None:
                current_file.hunks.append(current_hunk)
                current_file.raw_diff += f"\n{line}"

            old_lineno = old_start
            new_lineno = new_start
            i += 1
            continue

        if current_hunk is not None and current_file is not None:
            current_file.raw_diff += f"\n{line}"
            if line.startswith("+"):
                content = line[1:]
                current_hunk.added_lines.append((new_lineno, content))
                current_file.added_lines.append(content)
                new_lineno += 1
            elif line.startswith("-"):
                content = line[1:]
                current_hunk.deleted_lines.append((old_lineno, content))
                current_file.deleted_lines.append(content)
                old_lineno += 1
            elif line.startswith(" ") or line == "":
                content = line[1:] if line.startswith(" ") else ""
                current_hunk.context_lines.append(content)
                old_lineno += 1
                new_lineno += 1

        i += 1

    return files
