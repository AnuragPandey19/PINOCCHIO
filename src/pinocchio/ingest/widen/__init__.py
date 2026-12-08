"""Widener package for PINOCCHIO Step 1."""

from pinocchio.ingest.widen.dependency_analyzer import (
    CodeDefinition,
    FileImports,
    StructuralDependencies,
    extract_definitions,
    extract_imports,
)
from pinocchio.ingest.widen.diff_parser import DiffHunk, FileDiff, parse_unified_diff
from pinocchio.ingest.widen.llm_understanding import PatchUnderstanding, understand_patch
from pinocchio.ingest.widen.patch_widener import (
    ChangedSymbol,
    WidenedPatchResult,
    WidenFileResult,
    widen_patch,
)

__all__ = [
    "DiffHunk",
    "FileDiff",
    "parse_unified_diff",
    "CodeDefinition",
    "FileImports",
    "StructuralDependencies",
    "extract_definitions",
    "extract_imports",
    "ChangedSymbol",
    "WidenFileResult",
    "WidenedPatchResult",
    "widen_patch",
    "PatchUnderstanding",
    "understand_patch",
]
