"""Patch Modality Classification Engine for PINOCCHIO (Step 4).

Classifies incoming PRs and patches into structural and functional modalities:
- BUG_FIX: Remedial logic fixing a bug, defect, or unexpected exception.
- PERFORMANCE: Computational efficiency, memory optimization, or algorithmic speedup.
- REFACTOR: Code restructuring, type annotations, or cosmetic cleanup without behavioral change.
- TEST_ONLY: Exclusively modifies or introduces test fixtures/cases without production changes.
- DOC_ONLY: Exclusively modifies documentation, docstrings, release notes, or markdown.
- BUILD_CI: Build configurations, CI workflows, toolchain manifests, or container specs.
- SECURITY: Hardening, vulnerability fixes, bounds sanitization, or cryptographic updates.
- API_CHANGE: Public API modification, deprecation cycle, or signature change.
- FEATURE: New user-facing capability, parameter, class, or functionality.
- DEPENDENCY: Dependency version bump, package management update, or vendored dependency rollup.

NOTE: As per experimental controls, patch modality is initially utilized strictly for
reporting, evidence routing, modality-gap detection, and diagnostic analysis. It does
NOT alter the core selective correctness decision policy or isotonic thresholds.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from pinocchio.analysis.overfitting import (
    is_test_or_doc_filepath,
    parse_diff_by_files,
)

logger = logging.getLogger(__name__)


class PatchModality(StrEnum):
    """Enumeration of recognized patch modalities."""

    BUG_FIX = "BUG_FIX"
    PERFORMANCE = "PERFORMANCE"
    REFACTOR = "REFACTOR"
    TEST_ONLY = "TEST_ONLY"
    DOC_ONLY = "DOC_ONLY"
    BUILD_CI = "BUILD_CI"
    SECURITY = "SECURITY"
    API_CHANGE = "API_CHANGE"
    FEATURE = "FEATURE"
    DEPENDENCY = "DEPENDENCY"


@dataclass
class ModalityClassificationReport:
    """Report detailing the classified modalities and reasoning for a patch."""

    primary_modality: PatchModality
    secondary_modalities: list[PatchModality] = field(default_factory=list)
    rationale: str = ""
    is_code_modifying: bool = True
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "primary_modality": self.primary_modality.value,
            "secondary_modalities": [m.value for m in self.secondary_modalities],
            "rationale": self.rationale,
            "is_code_modifying": self.is_code_modifying,
            "metadata": self.metadata,
        }


def is_ci_or_build_filepath(path: str) -> bool:
    """Return True if path represents build, toolchain, or CI configuration."""
    p = path.lower().replace("\\", "/")
    ci_markers = (
        ".github/",
        ".gitlab-ci",
        ".circleci",
        ".travis",
        "jenkins",
        "docker",
        "containerfile",
        "makefile",
        "cmakelists.txt",
        "meson.build",
        "setup.py",
        "setup.cfg",
        "pyproject.toml",
        "tox.ini",
        "noxfile.py",
        ".pre-commit",
        "azure-pipelines",
        "appveyor",
        ".buildkite",
        "configure",
        "configure.ac",
        "aclocal.m4",
    )

    return any(m in p for m in ci_markers)


def is_dependency_filepath(path: str) -> bool:
    """Return True if path represents lockfiles or dependency manifests."""
    p = path.lower().replace("\\", "/")
    dep_files = (
        "requirements.txt",
        "requirements-dev.txt",
        "cargo.lock",
        "cargo.toml",
        "go.mod",
        "go.sum",
        "package.json",
        "package-lock.json",
        "yarn.lock",
        "pnpm-lock.yaml",
        "pixi.toml",
        "pixi.lock",
        "gemfile.lock",
        "poetry.lock",
    )
    fname = p.split("/")[-1]
    return fname in dep_files


def is_strictly_doc_filepath(path: str) -> bool:
    """Return True if path represents strictly documentation and non-code documentation assets."""
    p = path.lower().replace("\\", "/")
    doc_prefixes = ("doc/", "docs/", "news.d/", "release/", "changes/")
    doc_extensions = (".md", ".rst", ".txt", ".adoc")
    fname = p.split("/")[-1]
    return any(p.startswith(pref) or f"/{pref}" in p for pref in doc_prefixes) or any(
        fname.endswith(ext) for ext in doc_extensions
    )


def is_test_filepath(path: str) -> bool:
    """Return True if path represents a test file or test fixture."""
    p = path.lower().replace("\\", "/")
    if is_ci_or_build_filepath(p) or is_strictly_doc_filepath(p) or is_dependency_filepath(p):
        return False
    test_markers = (
        "/test/",
        "/tests/",
        "/testing/",
        "/spec/",
        "/specs/",
        "/t/",
        "test_",
        "_test.",
        "testcase",
        "tests.",
        "/fixtures/",
        "/fixture/",
        "/mock/",
        "/mocks/",
        "/benchmarks/",
        "/benchmark/",
        "bench_",
    )
    test_prefixes = ("test/", "tests/", "testing/", "spec/", "specs/", "t/")
    return p.startswith(test_prefixes) or any(m in p for m in test_markers)


def classify_patch_modality(
    patch_diff: str,
    pr_title: str = "",
    pr_body: str = "",
    understanding_intent: str = "",
) -> ModalityClassificationReport:
    """Classify the primary and secondary modalities of a pull request / patch.

    Analyzes file distribution in diff, commit text, PR title/body, and LLM understanding intent.
    """
    diff_files = parse_diff_by_files(patch_diff)
    file_paths = [fpath for fpath, _ in diff_files]
    total_files = len(file_paths)

    text_corpus = f"{pr_title} {pr_body} {understanding_intent}".lower()

    if total_files == 0:
        return ModalityClassificationReport(
            primary_modality=PatchModality.BUG_FIX,
            rationale="Empty diff; defaulting to standard BUG_FIX modality.",
            is_code_modifying=False,
        )

    # 1. Structural File Checks: BUILD_CI, DEPENDENCY, DOC_ONLY, TEST_ONLY
    all_ci = all(
        is_ci_or_build_filepath(p) or is_strictly_doc_filepath(p) for p in file_paths
    ) and any(is_ci_or_build_filepath(p) for p in file_paths)
    all_deps = all(
        is_dependency_filepath(p) or is_strictly_doc_filepath(p) for p in file_paths
    ) and any(is_dependency_filepath(p) for p in file_paths)
    all_docs = all(is_strictly_doc_filepath(p) for p in file_paths)
    all_tests = all(is_test_filepath(p) or is_strictly_doc_filepath(p) for p in file_paths) and any(
        is_test_filepath(p) for p in file_paths
    )

    if all_ci:
        return ModalityClassificationReport(
            primary_modality=PatchModality.BUILD_CI,
            rationale=(
                f"All {total_files} modified files are CI workflows, build toolchain configs, "
                "or associated release notes."
            ),
            is_code_modifying=False,
        )

    if all_deps:
        return ModalityClassificationReport(
            primary_modality=PatchModality.DEPENDENCY,
            rationale=(
                f"All {total_files} modified files are package manifests, lockfiles, "
                "or associated release notes."
            ),
            is_code_modifying=False,
        )

    if all_docs:
        return ModalityClassificationReport(
            primary_modality=PatchModality.DOC_ONLY,
            rationale=(
                f"All {total_files} modified files are documentation, release notes, or text files."
            ),
            is_code_modifying=False,
        )

    if all_tests:
        return ModalityClassificationReport(
            primary_modality=PatchModality.TEST_ONLY,
            rationale=(
                f"All {total_files} modified files are located within test suites "
                "or associated release notes."
            ),
            is_code_modifying=False,
        )

    # 2. Semantic & Textual Indicators across Title, Body, and Understanding Intent
    secondary: list[PatchModality] = []

    # Check for Security (vulnerabilities, memory corruption, OOB reads)
    sec_regex = (
        r"\b(oob|out-of-bounds|out of bounds|cve-\d+|vulnerability|security|sanitiz|"
        r"buffer overflow|injection|xss|csrf|denial of service|rce|use-after-free)\b"
    )
    is_security = bool(re.search(sec_regex, text_corpus))
    if is_security:
        secondary.append(PatchModality.SECURITY)

    # Check for Dependency Update
    is_dependency = bool(
        re.search(
            r"\b(bump|dependency|dependencies|deps|upgrade version|vendored|rollup)\b", text_corpus
        )
        or any(is_dependency_filepath(p) for p in file_paths)
    )
    if is_dependency:
        secondary.append(PatchModality.DEPENDENCY)

    # Check for Performance
    perf_regex = (
        r"\b(perf:|perf\b|performance|faster|speedup|speed up|latency|benchmark|"
        r"vectorize|fast path|cache|memory leak|amortized|allocations)\b"
    )
    is_performance = bool(re.search(perf_regex, text_corpus))
    if is_performance:
        secondary.append(PatchModality.PERFORMANCE)

    # Check for API Change & Deprecations
    api_regex = (
        r"\b(dep:|deprecat|breaking change|signature|rename public|api change|"
        r"public export|__all__)\b"
    )
    is_api_change = bool(re.search(api_regex, text_corpus))
    if is_api_change:
        secondary.append(PatchModality.API_CHANGE)

    # Check for Feature / Enhancements
    feat_regex = (
        r"\b(enh:|enhancement|feature|feat:|add support for|new function|new class|"
        r"new argument|expose)\b"
    )
    is_feature = bool(re.search(feat_regex, text_corpus))
    if is_feature:
        secondary.append(PatchModality.FEATURE)

    # Check for Refactor & Maintenance
    refactor_regex = (
        r"\b(maint:|refactor|cleanup|clean up|code styling|type annotations|type checking|"
        r"typing|typevar|modernize|lint|circular import)\b"
    )
    is_refactor = bool(re.search(refactor_regex, text_corpus))
    if is_refactor:
        secondary.append(PatchModality.REFACTOR)

    # Check for Build / CI if partially present
    if any(is_ci_or_build_filepath(p) for p in file_paths):
        secondary.append(PatchModality.BUILD_CI)

    # Check for Test if partially present
    if any(is_test_filepath(p) for p in file_paths):
        secondary.append(PatchModality.TEST_ONLY)

    # Check for Docs if partially present
    if any(is_strictly_doc_filepath(p) for p in file_paths):
        secondary.append(PatchModality.DOC_ONLY)

    # Determine Primary Modality based on domain hierarchy:
    # Security > Dependency > Performance > API_CHANGE > Feature > Refactor > Bug Fix
    # Author explicit prefix tags in scientific python repositories (SciPy, NumPy, CPython)
    clean_title = pr_title.lower().strip()
    if clean_title.startswith("dep:") or "deprecat" in clean_title:
        primary = PatchModality.API_CHANGE
        rationale = "PR title explicitly specifies API deprecation or contract modification."
    elif clean_title.startswith("perf:") or (
        clean_title.startswith("enh:") and any(w in clean_title for w in ("fast", "speed", "perf"))
    ):
        primary = PatchModality.PERFORMANCE
        rationale = (
            "PR title explicitly designates performance optimization or algorithmic speedup."
        )
    elif (
        clean_title.startswith("enh:") or clean_title.startswith("feat:") or "expose" in clean_title
    ):
        primary = PatchModality.FEATURE
        rationale = "PR title designates new functionality or feature enhancement."
    elif clean_title.startswith("maint:") or "circular import" in clean_title:
        primary = PatchModality.REFACTOR
        rationale = "PR title designates codebase maintenance or internal refactoring."
    elif clean_title.startswith("tst:"):
        primary = PatchModality.TEST_ONLY
        rationale = "PR title designates test suite modification."
    elif clean_title.startswith("doc:") or clean_title.startswith("docs:"):
        primary = PatchModality.DOC_ONLY
        rationale = "PR title designates documentation update."
    elif is_security and (
        "oob" in text_corpus or "cve" in text_corpus or "vulnerability" in text_corpus
    ):
        primary = PatchModality.SECURITY
        rationale = (
            "Patch addresses a security vulnerability, advisory, or boundary sanitization issue."
        )
    elif is_dependency:
        primary = PatchModality.DEPENDENCY
        rationale = "Patch updates dependencies, vendored packages, or toolchain versions."
    elif is_performance:
        primary = PatchModality.PERFORMANCE
        rationale = (
            "Patch explicitly targets runtime performance, vectorization, caching, "
            "or memory optimization."
        )
    elif is_api_change:
        primary = PatchModality.API_CHANGE
        rationale = (
            "Patch alters public API contracts, introduces deprecations, "
            "or changes function signatures."
        )
    elif is_feature:
        primary = PatchModality.FEATURE
        rationale = "Patch introduces new functionality, user-facing capabilities, or extensions."
    elif is_refactor:
        primary = PatchModality.REFACTOR
        rationale = (
            "Patch restructures or refactors internal implementation without "
            "behavioral bugfix focus."
        )

    else:
        primary = PatchModality.BUG_FIX
        rationale = (
            "Patch targets bug fix, error remediation, or correctness issue in production logic."
        )

    # Filter out primary from secondary
    unique_secondary = [m for m in dict.fromkeys(secondary) if m != primary]

    return ModalityClassificationReport(
        primary_modality=primary,
        secondary_modalities=unique_secondary,
        rationale=rationale,
        is_code_modifying=True,
        metadata={
            "total_files": total_files,
            "has_tests": any(is_test_or_doc_filepath(p) for p in file_paths),
            "has_docs": any(is_strictly_doc_filepath(p) for p in file_paths),
            "has_ci": any(is_ci_or_build_filepath(p) for p in file_paths),
        },
    )
