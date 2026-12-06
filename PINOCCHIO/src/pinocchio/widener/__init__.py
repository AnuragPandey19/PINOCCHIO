"""Widener package for PINOCCHIO Step 1."""

from pinocchio.widener.dependency_analyzer import (
    CodeDefinition,
    FileImports,
    StructuralDependencies,
    extract_definitions,
    extract_imports,
)
from pinocchio.widener.diff_parser import DiffHunk, FileDiff, parse_unified_diff
from pinocchio.widener.llm_understanding import PatchUnderstanding, understand_patch
from pinocchio.widener.patch_widener import (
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
