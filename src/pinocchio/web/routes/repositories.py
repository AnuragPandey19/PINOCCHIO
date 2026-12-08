"""Repository Ingestion and Explorer Routes.

Implements secure repository uploads, Zip-Slip vulnerability prevention,
tree navigation, and file content preview.
"""

from __future__ import annotations

import os
import shutil
import uuid
import zipfile
from collections import defaultdict
from pathlib import Path
from typing import Dict, List, Optional
from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status

from pinocchio.web.schemas import RepositoryFileResponse, RepositoryResponse, RepositoryTreeItem
from pinocchio.core.storage import StorageEngine
from pinocchio.core.paths import data_dir
from pinocchio.ingest.ast.parser_registry import get_global_registry

router = APIRouter(prefix="/repositories", tags=["Repositories"])


def get_storage() -> StorageEngine:
    return StorageEngine.get_instance()


def get_repos_dir() -> Path:
    base = data_dir() / "repositories"
    base.mkdir(parents=True, exist_ok=True)
    return base


MAX_ZIP_ENTRIES = 10_000
MAX_UNCOMPRESSED_TOTAL_BYTES = 500 * 1024 * 1024  # 500 MB
MAX_SINGLE_FILE_BYTES = 50 * 1024 * 1024  # 50 MB
MAX_COMPRESSION_RATIO = 100.0  # Max allowable ratio (uncompressed / compressed)

RESERVED_DEVICE_NAMES = {
    "CON", "PRN", "AUX", "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}


def sanitize_zip_path(target_dir: Path, path_str: str) -> Path:
    """Prevents Zip-Slip directory traversal and malicious path attacks."""
    if not path_str or not path_str.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="SECURITY VIOLATION: Empty archive path",
        )

    # 1. Reject null bytes and alternate data streams / drive colons
    if "\0" in path_str:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="SECURITY VIOLATION: Null byte in archive path",
        )
    if ":" in path_str:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="SECURITY VIOLATION: Illegal character ':' or alternate data stream in archive path",
        )

    # 2. Reject absolute and UNC paths
    if path_str.startswith(("/", "\\", "//", "\\\\")) or Path(path_str).is_absolute():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"SECURITY VIOLATION: Absolute or UNC path forbidden: {path_str}",
        )

    # 3. Reject directory traversal syntax and Windows device / trailing dot names
    parts = Path(path_str).as_posix().split("/")
    if ".." in parts:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"SECURITY VIOLATION: Archive contains path traversal escape: {path_str}",
        )

    for part in parts:
        if part.endswith(" ") or (part.endswith(".") and part not in (".", "..")):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"SECURITY VIOLATION: Trailing dot or space forbidden in path component: {part}",
            )
        base_stem = part.split(".")[0].upper()
        if base_stem in RESERVED_DEVICE_NAMES:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"SECURITY VIOLATION: Windows reserved device name forbidden: {part}",
            )

    resolved_target = target_dir.resolve()
    dest_path = (target_dir / path_str).resolve()
    try:
        dest_path.relative_to(resolved_target)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"SECURITY VIOLATION: Archive contains path traversal escape: {path_str}",
        )
    return dest_path


@router.post("/upload", response_model=RepositoryResponse, status_code=status.HTTP_201_CREATED)
@router.post("/upload-zip", response_model=RepositoryResponse, status_code=status.HTTP_201_CREATED)
@router.post("/{project_id}/upload-zip", response_model=RepositoryResponse, status_code=status.HTTP_201_CREATED)
async def upload_repository_zip(
    file: UploadFile = File(...),
    name: Optional[str] = Form(None),
    project_id: Optional[str] = None,
    storage: StorageEngine = Depends(get_storage),
):
    """Uploads a ZIP repository archive with strict Zip-Slip protection."""
    if not file.filename or not file.filename.lower().endswith(".zip"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only .zip repository archives are supported",
        )

    repo_id = f"repo_{uuid.uuid4().hex[:12]}"
    repo_name = name or Path(file.filename).stem
    target_dir = get_repos_dir() / repo_id
    target_dir.mkdir(parents=True, exist_ok=True)

    # Save uploaded bytes to temporary zip
    temp_zip = target_dir / "uploaded.zip"
    try:
        with open(temp_zip, "wb") as f:
            while chunk := await file.read(1024 * 1024):  # 1MB chunks
                f.write(chunk)

        # Extract with Zip-Slip defense and Zip-Bomb mitigation
        files_manifest: List[str] = []
        languages: Dict[str, int] = defaultdict(int)
        registry = get_global_registry()
        total_uncompressed_bytes = 0
        entry_count = 0
        seen_entries: Set[str] = set()

        # Isolated staging directory for atomic extraction
        staging_dir = target_dir / "_staging"
        staging_dir.mkdir(parents=True, exist_ok=True)

        with zipfile.ZipFile(temp_zip, "r") as zf:
            infolist = zf.infolist()
            if len(infolist) > MAX_ZIP_ENTRIES:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=f"SECURITY VIOLATION: Archive contains {len(infolist)} entries, exceeding maximum limit of {MAX_ZIP_ENTRIES}",
                )

            for zip_info in infolist:
                if zip_info.is_dir():
                    continue

                entry_count += 1
                if entry_count > MAX_ZIP_ENTRIES:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=f"SECURITY VIOLATION: Entry count exceeded {MAX_ZIP_ENTRIES}",
                    )

                norm_entry_name = Path(zip_info.filename).as_posix()
                if norm_entry_name in seen_entries:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=f"SECURITY VIOLATION: Duplicate archive entry detected: {zip_info.filename}",
                    )
                seen_entries.add(norm_entry_name)

                # Reject symlink attributes
                is_symlink = (zip_info.external_attr >> 16) & 0o170000 == 0o120000
                if is_symlink:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=f"SECURITY VIOLATION: Symbolic links inside archives are prohibited: {zip_info.filename}",
                    )

                # Check uncompressed sizes and compression ratio
                uncompressed_sz = zip_info.file_size
                compressed_sz = zip_info.compress_size
                if uncompressed_sz > MAX_SINGLE_FILE_BYTES:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST,
                        detail=f"SECURITY VIOLATION: Entry '{zip_info.filename}' uncompressed size {uncompressed_sz} exceeds single file limit {MAX_SINGLE_FILE_BYTES}",
                    )

                if compressed_sz > 0:
                    ratio = uncompressed_sz / compressed_sz
                    if ratio > MAX_COMPRESSION_RATIO and uncompressed_sz > 1024 * 1024:
                        raise HTTPException(
                            status_code=status.HTTP_400_BAD_REQUEST,
                            detail=f"SECURITY VIOLATION: Suspicious compression ratio ({ratio:.1f}:1) for entry '{zip_info.filename}' (potential Zip bomb)",
                        )

                clean_dest = sanitize_zip_path(staging_dir, zip_info.filename)
                clean_dest.parent.mkdir(parents=True, exist_ok=True)

                # Streamed write with real runtime byte-counting to catch lied-about headers
                entry_streamed_bytes = 0
                with zf.open(zip_info) as source, open(clean_dest, "wb") as target:
                    while chunk := source.read(64 * 1024):
                        entry_streamed_bytes += len(chunk)
                        total_uncompressed_bytes += len(chunk)
                        if entry_streamed_bytes > MAX_SINGLE_FILE_BYTES:
                            raise HTTPException(
                                status_code=status.HTTP_400_BAD_REQUEST,
                                detail=f"SECURITY VIOLATION: Streamed file size exceeded limit {MAX_SINGLE_FILE_BYTES}",
                            )
                        if total_uncompressed_bytes > MAX_UNCOMPRESSED_TOTAL_BYTES:
                            raise HTTPException(
                                status_code=status.HTTP_400_BAD_REQUEST,
                                detail=f"SECURITY VIOLATION: Total uncompressed archive size exceeds limit of {MAX_UNCOMPRESSED_TOTAL_BYTES} bytes",
                            )
                        target.write(chunk)

                rel_path = clean_dest.relative_to(staging_dir).as_posix()
                files_manifest.append(rel_path)

                # Detect language
                ext = clean_dest.suffix.lower()
                lang = "other"
                if ext in (".py", ".pyw"):
                    lang = "python"
                elif ext in (".java",):
                    lang = "java"
                elif ext in (".js", ".jsx", ".mjs"):
                    lang = "javascript"
                elif ext in (".ts", ".tsx"):
                    lang = "typescript"
                elif ext in (".c", ".cpp", ".cc", ".h", ".hpp"):
                    lang = "cpp"
                elif ext in (".json", ".yaml", ".yml", ".md", ".xml", ".txt"):
                    lang = "config/text"
                languages[lang] += 1

        # Delete temp archive
        temp_zip.unlink(missing_ok=True)

        # Atomic promotion: move files from staging to target_dir
        for rel_p in files_manifest:
            src_f = staging_dir / rel_p
            dst_f = target_dir / rel_p
            dst_f.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(src_f), str(dst_f))
        shutil.rmtree(staging_dir, ignore_errors=True)

        created = storage.create_repository(
            repo_id=repo_id,
            name=repo_name,
            source_type="upload",
            storage_path=str(target_dir),
            file_count=len(files_manifest),
            total_bytes=total_uncompressed_bytes,
            languages=dict(languages),
            files_manifest=files_manifest,
        )

        if project_id:
            storage.update_project(project_id, repo_id=repo_id)

        return created

    except Exception as exc:
        shutil.rmtree(target_dir, ignore_errors=True)
        if isinstance(exc, HTTPException):
            raise
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to ingest repository archive: {exc}",
        ) from exc


@router.get("", response_model=List[RepositoryResponse])
def list_repositories(storage: StorageEngine = Depends(get_storage)):
    return storage.list_repositories()


@router.get("/{repo_id}", response_model=RepositoryResponse)
def get_repository(repo_id: str, storage: StorageEngine = Depends(get_storage)):
    repo = storage.get_repository(repo_id)
    if not repo:
        raise HTTPException(status_code=404, detail=f"Repository '{repo_id}' not found")
    return repo


@router.get("/{repo_id}/tree", response_model=List[RepositoryTreeItem])
def get_repository_tree(repo_id: str, storage: StorageEngine = Depends(get_storage)):
    repo = storage.get_repository(repo_id)
    if not repo:
        raise HTTPException(status_code=404, detail=f"Repository '{repo_id}' not found")

    items: List[RepositoryTreeItem] = []
    base_dir = Path(repo["storage_path"])

    for rel_path in repo.get("files_manifest", []):
        fpath = base_dir / rel_path
        size = fpath.stat().st_size if fpath.exists() else 0
        ext = fpath.suffix.lower()
        items.append(
            RepositoryTreeItem(
                path=rel_path,
                name=fpath.name,
                type="file",
                size=size,
                language=ext.lstrip(".") if ext else "text",
            )
        )
    return items


@router.get("/{repo_id}/file", response_model=RepositoryFileResponse)
def get_repository_file(repo_id: str, path: str, storage: StorageEngine = Depends(get_storage)):
    if not path or "\0" in path or ":" in path:
        raise HTTPException(status_code=400, detail="Invalid file path syntax")

    repo = storage.get_repository(repo_id)
    if not repo:
        raise HTTPException(status_code=404, detail=f"Repository '{repo_id}' not found")

    base_dir = Path(repo["storage_path"]).resolve()
    target_file = (base_dir / path).resolve()

    try:
        target_file.relative_to(base_dir)
    except ValueError:
        raise HTTPException(status_code=400, detail="Path traversal escape denied")

    if target_file.is_symlink():
        raise HTTPException(status_code=400, detail="Symlink access denied")

    if not target_file.is_file():
        raise HTTPException(status_code=404, detail=f"File '{path}' not found in repository")

    try:
        content = target_file.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        content = target_file.read_text(encoding="latin-1")

    ext = target_file.suffix.lower().lstrip(".")
    return RepositoryFileResponse(
        repository_id=repo_id,
        path=path,
        content=content,
        size=len(content),
        language=ext or "text",
    )
