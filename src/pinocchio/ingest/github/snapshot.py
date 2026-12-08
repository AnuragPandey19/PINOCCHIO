"""The whole project at one commit, downloaded once and kept on disk.

Owner: Anurag (`gateway/`).

Why: the JSON from a fetch holds only the files the patch touches plus a few
tests. Two later steps need the rest of the project:

* step 2 (find needed context) — e.g. "who else calls `echo`?" needs every file;
* step 7 (run tests) — tests can only run against the complete project.

GitHub serves any commit of a repository as a single .tar.gz archive, so the whole
project costs ONE request, however many files it has. It is unpacked to

    data/repos/<owner>__<repo>__<first 12 characters of the commit>/

and reused on the next run: same commit, same files, no download.

Safety: an archive from the internet is untrusted. Unpacking writes only regular
files, only inside the target folder; links, "../" paths and (on Windows) names
Windows cannot store are skipped and listed, never silently dropped.
"""

from __future__ import annotations

import json
import os
import shutil
import tarfile
import tempfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

from pinocchio.ingest.github.client import GitHubClient
from pinocchio.ingest.github.links import RepoRef

MARKER = ".pinocchio-snapshot.json"
"""Written last. If it is missing, the folder is an interrupted download and is redone."""

DEFAULT_MAX_BYTES = 200_000_000

_WINDOWS_RESERVED = frozenset(
    {"con", "prn", "aux", "nul"} | {f"com{i}" for i in range(10)} | {f"lpt{i}" for i in range(10)}
)
_WINDOWS_BAD_CHARS = frozenset('<>:"|?*') | frozenset(chr(c) for c in range(32))


@dataclass(frozen=True)
class Snapshot:
    path: Path
    commit: str
    files: int
    skipped: tuple[str, ...]
    """Files not written, each with the reason."""
    downloaded_bytes: int
    """0 when the folder was reused from an earlier run."""


def snapshot_dir(root: Path, repo: RepoRef, commit: str) -> Path:
    return root / f"{repo.owner}__{repo.repo}__{commit[:12]}"


def download_snapshot(
    client: GitHubClient,
    repo: RepoRef,
    commit: str,
    root: Path,
    *,
    max_bytes: int = DEFAULT_MAX_BYTES,
) -> Snapshot:
    """Make sure `root` holds the project at `commit`; download it only if needed."""
    target = snapshot_dir(root, repo, commit)
    cached = _read_marker(target, commit)
    if cached is not None:
        return cached

    root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=root, ignore_cleanup_errors=True) as scratch:
        archive = Path(scratch) / "project.tar.gz"
        size = client.download(f"{repo.api}/tarball/{commit}", archive, max_bytes=max_bytes)
        staging = Path(scratch) / "files"
        files, skipped = _safe_extract(archive, staging)
        if target.exists():
            shutil.rmtree(target)  # an earlier, interrupted attempt
        staging.replace(target)

    (target / MARKER).write_text(
        json.dumps(
            {
                "repo": repo.slug,
                "commit": commit,
                "files": files,
                "skipped": skipped,
                "downloaded_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    return Snapshot(target, commit, files, tuple(skipped), size)


def list_files(snapshot_path: Path) -> list[str]:
    """Every project file as a repository-relative POSIX path ("src/click/utils.py")."""
    return sorted(
        p.relative_to(snapshot_path).as_posix()
        for p in snapshot_path.rglob("*")
        if p.is_file() and p.name != MARKER
    )


def _read_marker(target: Path, commit: str) -> Snapshot | None:
    marker = target / MARKER
    if not marker.is_file():
        return None
    try:
        data = json.loads(marker.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if data.get("commit") != commit:
        return None
    return Snapshot(target, commit, int(data["files"]), tuple(data.get("skipped", [])), 0)


def _safe_extract(archive: Path, dest: Path) -> tuple[int, list[str]]:
    """Unpack regular files only, only inside `dest`. Returns (files written, skipped)."""
    dest.mkdir(parents=True)
    written = 0
    skipped: list[str] = []
    with tarfile.open(archive, "r:gz") as tar:
        for member in tar:
            # GitHub wraps everything in one folder named "<owner>-<repo>-<sha>/"; drop it.
            parts = PurePosixPath(member.name).parts[1:]
            if not parts or member.isdir():
                continue
            relative = "/".join(parts)
            if not member.isfile():
                skipped.append(f"{relative}: link or special file, not copied")
                continue
            problem = _unsafe(parts)
            if problem is not None:
                skipped.append(f"{relative}: {problem}")
                continue
            source = tar.extractfile(member)
            if source is None:
                continue
            out = dest.joinpath(*parts)
            try:
                out.parent.mkdir(parents=True, exist_ok=True)
                with source, out.open("wb") as handle:
                    shutil.copyfileobj(source, handle)
            except OSError as exc:
                skipped.append(f"{relative}: could not be written ({exc.strerror or exc})")
                continue
            written += 1
    return written, skipped


def _unsafe(parts: tuple[str, ...]) -> str | None:
    if any(part in ("", ".", "..") for part in parts):
        return "unsafe path"
    if os.name == "nt":
        for part in parts:
            if (
                part.split(".", 1)[0].lower() in _WINDOWS_RESERVED
                or any(ch in _WINDOWS_BAD_CHARS for ch in part)
                or part.endswith((" ", "."))
            ):
                return "name Windows cannot store"
    return None
