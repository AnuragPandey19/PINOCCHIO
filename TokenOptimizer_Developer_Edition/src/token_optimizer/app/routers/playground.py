"""Input playground router for code parsing and safe repository ingestion."""

from __future__ import annotations

import io
import os
import zipfile
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, File, HTTPException, UploadFile

from token_optimizer import TokenOptimizer, estimate_tokens
from token_optimizer.adapters.parser_registry import get_global_registry
from token_optimizer.app.models import ParseCodeRequest, ParseCodeResponse

router = APIRouter(prefix="/api/playground", tags=["Playground"])

MAX_ZIP_SIZE_BYTES = 50 * 1024 * 1024  # 50 MB
MAX_UNCOMPRESSED_BYTES = 150 * 1024 * 1024  # 150 MB
MAX_FILES_COUNT = 500
MAX_DECOMPRESSION_RATIO = 100.0  # Max 100:1 compression ratio for large files
MAX_SOURCE_LENGTH_CHARS = 10_000_000  # 10 MB source text ceiling
ARCHIVE_EXTENSIONS = {".zip", ".tar", ".gz", ".tgz", ".bz2", ".xz", ".7z", ".rar"}
ALLOWED_EXTENSIONS = {
    ".py", ".pyw", ".js", ".jsx", ".mjs", ".ts", ".tsx",
    ".java", ".c", ".h", ".cpp", ".hpp", ".cc", ".cxx",
    ".md", ".json", ".txt", ".yaml", ".yml",
}


@router.post("/parse", response_model=ParseCodeResponse)
def parse_code_snippet(req: ParseCodeRequest) -> ParseCodeResponse:
    """Parses a code snippet into AST structural metadata, functions, classes, and tokens."""
    if len(req.content) > MAX_SOURCE_LENGTH_CHARS:
        raise HTTPException(
            status_code=413,
            detail=f"Source content exceeds maximum allowable length of {MAX_SOURCE_LENGTH_CHARS} characters.",
        )

    registry = get_global_registry()
    lang = req.language or registry.detect_language(req.content, req.filename)

    tokens = estimate_tokens(req.content)
    functions: List[str] = []
    classes: List[str] = []
    imports: List[str] = []
    error_msg: Optional[str] = None
    status = "PARSED_SUCCESSFULLY"

    try:
        parsed = registry.parse(req.content, req.filename, lang)
        functions = [f.name for f in parsed.functions]
        classes = [s.name for s in parsed.symbols if s.kind in ("class", "interface", "struct")]
        imports = [imp.module_path for imp in parsed.imports]
        if parsed.syntax_errors:
            status = "SYNTAX_ERROR"
            error_msg = "; ".join(parsed.syntax_errors)
    except Exception as ex:
        status = "PARSER_FALLBACK"
        error_msg = str(ex)

    return ParseCodeResponse(
        filename=req.filename,
        detected_language=lang,
        tokens=tokens,
        functions=functions,
        classes=classes,
        imports=imports,
        status=status,
        error=error_msg,
    )


@router.post("/upload-zip")
async def upload_repository_zip(file: UploadFile = File(...)) -> Dict[str, Any]:
    """Safely extracts a ZIP repository in-memory with strict defenses against attacks.
    
    Security Defenses Enforced:
    1. Size Limits: Max 50MB archive streaming rejection, max 150MB total uncompressed.
    2. Path Traversal Defense: Rejects '..', absolute paths (Unix and Windows drive letters), and backslashes.
    3. Symlink / Hardlink / Junction Defense: Non-regular files and reparse points rejected.
    4. File Count Limits: Max 500 files to prevent zip bombs.
    5. Pure Storage: Never executes uploaded code.
    """
    if not file.filename or not file.filename.lower().endswith(".zip"):
        raise HTTPException(status_code=400, detail="Only .zip archives are supported.")

    # Stream file to memory buffer with strict size ceiling
    buffer = io.BytesIO()
    total_bytes_read = 0
    chunk_size = 64 * 1024

    while True:
        chunk = await file.read(chunk_size)
        if not chunk:
            break
        total_bytes_read += len(chunk)
        if total_bytes_read > MAX_ZIP_SIZE_BYTES:
            raise HTTPException(
                status_code=413,
                detail=f"ZIP archive exceeds max allowed size of {MAX_ZIP_SIZE_BYTES // (1024 * 1024)}MB.",
            )
        buffer.write(chunk)

    buffer.seek(0)
    extracted_files: Dict[str, str] = {}
    total_uncompressed = 0

    try:
        with zipfile.ZipFile(buffer) as zf:
            infolist = zf.infolist()
            if len(infolist) > MAX_FILES_COUNT:
                raise HTTPException(
                    status_code=400,
                    detail=f"Archive contains {len(infolist)} files; maximum allowed is {MAX_FILES_COUNT}.",
                )

            for info in infolist:
                raw_name = info.filename

                # 1. Reject paths with backslashes or traversal characters
                if "\\" in raw_name:
                    raise HTTPException(
                        status_code=400,
                        detail=f"Path traversal detected: backslashes not allowed in archive entries ({raw_name})",
                    )

                # Check for Windows drive letters (e.g. C:...)
                if len(raw_name) >= 2 and raw_name[1] == ":" and raw_name[0].isalpha():
                    raise HTTPException(
                        status_code=400,
                        detail=f"Path traversal detected: absolute drive path ({raw_name})",
                    )

                # Normalize forward slashes
                norm_name = os.path.normpath(raw_name).replace("\\", "/")

                # Check for leading slashes or parent traversal components
                if norm_name.startswith("/") or norm_name.startswith("../") or "/../" in f"/{norm_name}/" or norm_name == "..":
                    raise HTTPException(
                        status_code=400,
                        detail=f"Path traversal detected in archive entry: {raw_name}",
                    )

                # Skip directories
                if info.is_dir() or norm_name.endswith("/"):
                    continue

                # 2. Symlink / Reparse Point / Special File Check
                # Unix mode 0o120000 = symlink; 0o140000 = socket; 0o060000 = block device; 0o020000 = char device; 0o010000 = FIFO
                unix_mode = info.external_attr >> 16
                if unix_mode != 0:
                    file_type = unix_mode & 0o170000
                    if file_type == 0o120000:
                        # Reject symlink
                        raise HTTPException(status_code=400, detail=f"Symlinks are rejected for security: {raw_name}")
                    if file_type not in (0o100000, 0):  # 0o100000 is regular file
                        raise HTTPException(status_code=400, detail=f"Non-regular file rejected for security: {raw_name}")

                # 3. Decompression bomb check
                total_uncompressed += info.file_size
                if total_uncompressed > MAX_UNCOMPRESSED_BYTES:
                    raise HTTPException(
                        status_code=413,
                        detail="Uncompressed size exceeds safety ceiling (potential decompression bomb).",
                    )

                if info.compress_size > 0:
                    ratio = info.file_size / info.compress_size
                    if ratio > MAX_DECOMPRESSION_RATIO and info.file_size > 1024 * 1024:
                        raise HTTPException(
                            status_code=400,
                            detail=f"Decompression ratio ({ratio:.1f}:1) exceeds safety threshold of {int(MAX_DECOMPRESSION_RATIO)}:1 (potential decompression bomb): {raw_name}",
                        )

                # 4. Extension filter and nested archive protection
                ext = Path(norm_name).suffix.lower()
                if ext in ARCHIVE_EXTENSIONS:
                    raise HTTPException(
                        status_code=400,
                        detail=f"Nested archives are rejected for security: {raw_name}",
                    )

                if ext in ALLOWED_EXTENSIONS:
                    file_bytes = zf.read(info)
                    text = file_bytes.decode("utf-8", errors="replace")
                    extracted_files[norm_name] = text

    except zipfile.BadZipFile:
        raise HTTPException(status_code=400, detail="Invalid or corrupt ZIP archive.")

    return {
        "status": "INGESTED_SUCCESSFULLY",
        "archive_name": file.filename,
        "files_count": len(extracted_files),
        "total_uncompressed_bytes": total_uncompressed,
        "files": extracted_files,
    }
