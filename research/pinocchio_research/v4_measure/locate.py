"""Rebuild a normalised patch as a standard diff against the buggy source.

v3's normalisation (benchmark/normalise.py) strips file names, hunk headers and indentation, so a
verdict cannot come from tool formatting. The v4 pipeline needs a file and line numbers to find
the changed function. So each normalised hunk is located in the buggy project (comparing lines
without indentation and ignoring blank lines) and written out again in ONE format generated
here, with the project's own indentation. Both measurement arms then see the identical text, and
no repair tool's formatting can leak the label.

A hunk must be found exactly once; otherwise the patch is not used and the reason is recorded.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from pinocchio.ingest.github.diffparse import patched_files


class LocateError(ValueError):
    """The patch cannot be placed in the source unambiguously."""


@dataclass(frozen=True)
class Located:
    path: str
    start: int  # index (0-based) of the first original line the hunk covers
    end: int  # index after the last covered original line
    hunk: list[str]  # normalised lines: " x", "-x", "+x"


def split_hunks(normalised: str) -> list[list[str]]:
    hunks: list[list[str]] = [[]]
    for line in normalised.splitlines():
        if line == "...":
            hunks.append([])
        elif line:
            hunks[-1].append(line)
    return [h for h in hunks if h]


@lru_cache(maxsize=None)
def _index(text: str) -> tuple[tuple[str, ...], tuple[int, ...]]:
    """Non-blank lines without indentation, and their line indices in the file."""
    lines = text.splitlines()
    keep = [(ln.strip(), i) for i, ln in enumerate(lines) if ln.strip()]
    return tuple(k for k, _ in keep), tuple(i for _, i in keep)


def locate(hunk: list[str], files: dict[str, str]) -> Located:
    old = [ln[1:] for ln in hunk if ln[0] in " -"]
    if not old:
        raise LocateError("hunk has no unchanged or removed line to anchor it")
    found: list[Located] = []
    for path, text in files.items():
        if old[0] not in text:  # cheap pre-check: the first anchor line must appear somewhere
            continue
        stripped, where = _index(text)
        n = len(old)
        for i in range(len(stripped) - n + 1):
            if stripped[i : i + n] == tuple(old):
                found.append(Located(path, where[i], where[i + n - 1] + 1, hunk))
                if len(found) > 1:
                    raise LocateError(f"hunk matches more than one place ({found[0].path}, {path})")
    if not found:
        raise LocateError("hunk not found in the source")
    return found[0]


def rebuild(normalised: str, files: dict[str, str]) -> str:
    """A unified diff (git style) equivalent to `normalised`, against `files` (path -> text)."""
    placed = [locate(h, files) for h in split_hunks(normalised)]
    by_file: dict[str, list[Located]] = {}
    for p in placed:
        by_file.setdefault(p.path, []).append(p)
    out: list[str] = []
    for path in sorted(by_file):
        src = files[path].splitlines()
        hunks = sorted(by_file[path], key=lambda p: p.start)
        for a, b in zip(hunks, hunks[1:]):
            if b.start < a.end:
                raise LocateError(f"two hunks overlap in {path}")
        out += [f"diff --git a/{path} b/{path}", f"--- a/{path}", f"+++ b/{path}"]
        shift = 0
        for h in hunks:
            body: list[str] = []
            pos, indent = h.start, ""
            for line in h.hunk:
                marker, code = line[0], line[1:]
                if marker == "+":
                    body.append("+" + indent + code)
                    continue
                while not src[pos].strip():  # blank source lines inside the hunk stay as context
                    body.append(" ")
                    pos += 1
                indent = src[pos][: len(src[pos]) - len(src[pos].lstrip())]
                body.append(marker + src[pos])
                pos += 1
            old_n = sum(1 for b in body if b[0] in " -")
            new_n = sum(1 for b in body if b[0] in " +")
            out.append(f"@@ -{h.start + 1},{old_n} +{h.start + 1 + shift},{new_n} @@")
            out += body
            shift += new_n - old_n
    diff = "\n".join(out) + "\n"
    patched_files(diff, {p: files[p] for p in by_file})  # raises if the diff does not apply
    return diff


def source_files(root: Path, suffix: str = ".java") -> dict[str, str]:
    """Every source file under `root` (paths relative to it, with forward slashes)."""
    return {
        p.relative_to(root).as_posix(): p.read_text(encoding="utf-8", errors="replace")
        for p in root.rglob(f"*{suffix}")
        if p.is_file()
    }
