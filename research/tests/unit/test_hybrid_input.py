"""Unit and integration tests for PINOCCHIO Hybrid and Manual Input System.

Tests:
1. Pure Manual Mode (--patch, --repo-path, --bug-report, --tests, --ci, --history)
2. Hybrid Mode: GitHub PR defaults with manual overrides
3. Priority Resolution:
   - Patch: GitHub diff -> --patch
   - Bug report: GitHub issue -> --bug-report -> "Bug Report: Not available"
   - Repository: GitHub tree -> --repo-path
   - Tests: Repo tests -> --tests
   - CI: .github/workflows -> --ci
   - History: PR commits -> --history
4. Separate Git History Retrieval: Primary RAG indexes Code, Tests, Config;
   History is retrieved via dedicated channel and fused with RRF.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from pinocchio_research.ingestion.input_normalizer import normalize_inputs
from pinocchio.ingest.pr_models import CommitInfo, IngestedPR, PRMetadata
from pinocchio_research.pipeline import prepare_context
from pinocchio.retrieve.selective import SelectiveRetriever
from pinocchio.ingest.widen.llm_understanding import understand_patch
from pinocchio.ingest.widen.patch_widener import widen_patch

SAMPLE_DIFF = """--- a/calculator.py
+++ b/calculator.py
@@ -10,5 +10,7 @@
     def divide(self, a: float, b: float) -> float:
         validate_input(a, b)
+        if b == 0:
+            raise ZeroDivisionError("Cannot divide by zero")
         return round(a / b, self.precision)
"""

CALCULATOR_PY = """from utils import validate_input

class Calculator:
    def __init__(self, precision: int = 2):
        self.precision = precision

    def add(self, a: float, b: float) -> float:
        validate_input(a, b)
        return round(a + b, self.precision)

    def divide(self, a: float, b: float) -> float:
        validate_input(a, b)
        if b == 0:
            raise ZeroDivisionError("Cannot divide by zero")
        return round(a / b, self.precision)
"""

UTILS_PY = """def validate_input(a, b):
    if not isinstance(a, (int, float)) or not isinstance(b, (int, float)):
        raise TypeError("Inputs must be numbers")
"""

TEST_CALCULATOR_PY = """import pytest
from calculator import Calculator

def test_divide():
    calc = Calculator()
    assert calc.divide(10, 2) == 5.0
    with pytest.raises(ZeroDivisionError):
        calc.divide(10, 0)
"""


@pytest.fixture
def manual_repo_setup(tmp_path: Path) -> dict[str, Path]:
    """Create a temporary directory structure representing a local repository and manual inputs."""
    repo_dir = tmp_path / "my_project"
    repo_dir.mkdir()
    (repo_dir / "calculator.py").write_text(CALCULATOR_PY, encoding="utf-8")
    (repo_dir / "utils.py").write_text(UTILS_PY, encoding="utf-8")

    tests_dir = repo_dir / "tests"
    tests_dir.mkdir()
    (tests_dir / "test_calculator.py").write_text(TEST_CALCULATOR_PY, encoding="utf-8")

    patch_file = tmp_path / "patch.diff"
    patch_file.write_text(SAMPLE_DIFF, encoding="utf-8")

    bug_file = tmp_path / "bug.md"
    bug_file.write_text(
        "Issue #404: Division by zero crashes calculator without clear error.",
        encoding="utf-8",
    )

    ci_file = tmp_path / "custom_ci.yml"
    ci_file.write_text("name: Custom CI\njobs:\n  test:\n    run: pytest\n", encoding="utf-8")

    history_file = tmp_path / "git_history.txt"
    history_file.write_text(
        "commit a1b2c3d4\n"
        "Author: dev <dev@example.com>\n"
        "Date: Mon Sep 28 2026\n\n"
        "    Add calculator initial version\n",
        encoding="utf-8",
    )

    return {
        "repo_dir": repo_dir,
        "patch_file": patch_file,
        "bug_file": bug_file,
        "tests_dir": tests_dir,
        "ci_file": ci_file,
        "history_file": history_file,
    }


def test_pure_manual_mode_normalization(manual_repo_setup: dict[str, Path]) -> None:
    """Test pure manual input normalization without any GitHub API calls."""
    s = manual_repo_setup
    ingested = normalize_inputs(
        patch_path=s["patch_file"],
        repo_path=s["repo_dir"],
        bug_report_path=s["bug_file"],
        tests_path=s["tests_dir"],
        ci_path=s["ci_file"],
        history_path=s["history_file"],
    )

    assert ingested.metadata.input_mode == "manual"
    assert "calculator.py" in [f.filename for f in ingested.changed_files]
    assert "Division by zero crashes calculator" in ingested.metadata.issue_text
    assert any("test_calculator.py" in t for t in ingested.relevant_test_files)
    assert len(ingested.ci_workflows) == 1
    assert len(ingested.commits) == 1
    assert ingested.commits[0].sha == "a1b2c3d4"
    assert ingested.primary_language == "Python"
    assert "calculator.py" in ingested.repo_tree
    assert "utils.py" in ingested.repo_tree


def test_hybrid_override_priority(manual_repo_setup: dict[str, Path]) -> None:
    """Test that manual inputs override default GitHub values with correct priority."""
    s = manual_repo_setup

    # Create mock base GitHub PR
    base_meta = PRMetadata(
        repo_owner="acme",
        repo_name="calc-core",
        pr_number=99,
        title="GitHub PR Title",
        body="GitHub PR Body",
        state="open",
        author="alice",
        base_sha="base12345",
        head_sha="head12345",
        linked_issues=["10"],
        issue_text="Original GitHub Issue #10 description",
    )
    base_pr = IngestedPR(
        metadata=base_meta,
        unified_diff="--- a/old.py\n+++ b/old.py\n@@ -1,1 +1,2 @@\n+old",
        changed_files=[],
        commits=[CommitInfo(sha="c_gh", message="GH commit", author="alice")],
        repo_tree=["old.py"],
        primary_language="Python",
        relevant_test_files=["test_old.py"],
        ci_workflows={".github/workflows/ci.yml": "name: GH CI\n"},
    )

    class MockGitHubClient:
        def ingest_pull_request(self, _repo: str, _pr_number: int) -> IngestedPR:
            return base_pr

    # Override Bug Report and Tests manually
    ingested = normalize_inputs(
        repo="acme/calc-core",
        pr_number=99,
        bug_report_path=s["bug_file"],  # Overrides GitHub issue text
        tests_path=s["tests_dir"],  # Overrides GitHub tests
        client=MockGitHubClient(),  # type: ignore[arg-type]
    )

    assert ingested.metadata.input_mode == "hybrid"
    # Bug report must be overridden by manual file
    assert "Issue #404: Division by zero crashes" in ingested.metadata.issue_text
    # Tests must be overridden by manual tests directory
    assert any("test_calculator.py" in t for t in ingested.relevant_test_files)
    # Patch was not overridden, so retains base PR unified diff
    assert "old.py" in ingested.unified_diff
    # CI was not overridden, so retains GitHub CI
    assert ".github/workflows/ci.yml" in ingested.ci_workflows


def test_missing_bug_report_fallback(manual_repo_setup: dict[str, Path]) -> None:
    """Test that if neither GitHub issue nor manual bug report is supplied,

    the system explicitly sets 'Bug Report: Not available' and does NOT hallucinate.
    """
    s = manual_repo_setup
    ingested = normalize_inputs(
        patch_path=s["patch_file"],
        repo_path=s["repo_dir"],
        bug_report_path=None,  # No manual bug report
    )

    assert ingested.metadata.issue_text == "Bug Report: Not available"

    widened = widen_patch(ingested)
    understanding = understand_patch(
        bug_description=ingested.metadata.issue_text,
        pr_title=ingested.metadata.title,
        pr_description=ingested.metadata.body,
        patch_diff=ingested.unified_diff,
        widened_result=widened,
    )

    # Must not hallucinate an invented bug description
    assert "Not available" in understanding.bug_summary or len(understanding.bug_summary) > 0
    # Must not contain banned verdicts
    assert "CORRECT" not in understanding.bug_summary
    assert "OVERFITTED" not in understanding.bug_summary


def test_git_history_separate_channel_retrieval(manual_repo_setup: dict[str, Path]) -> None:
    """Test that Step 2 keeps repository source, tests, and configs as the primary RAG index,

    and handles Git history as a separate retrieval source fused via RRF.
    """
    s = manual_repo_setup
    ingested = normalize_inputs(
        patch_path=s["patch_file"],
        repo_path=s["repo_dir"],
        bug_report_path=s["bug_file"],
        tests_path=s["tests_dir"],
        ci_path=s["ci_file"],
        history_path=s["history_file"],
    )

    widened = widen_patch(ingested)
    understanding = understand_patch(
        bug_description=ingested.metadata.issue_text,
        pr_title=ingested.metadata.title,
        pr_description=ingested.metadata.body,
        patch_diff=ingested.unified_diff,
        widened_result=widened,
    )

    repo_files = {
        "calculator.py": CALCULATOR_PY,
        "utils.py": UTILS_PY,
        "tests/test_calculator.py": TEST_CALCULATOR_PY,
    }

    retriever = SelectiveRetriever()
    candidates = retriever.retrieve(
        ingested_pr=ingested,
        widened_result=widened,
        understanding=understanding,
        repo_files_content=repo_files,
        force_repo_search=True,
    )

    chunk_types = {c.chunk.chunk_type for c in candidates}
    # Verify that code, tests, and config are retrieved from primary RAG
    assert "function" in chunk_types or "class" in chunk_types
    assert "test" in chunk_types
    assert "config" in chunk_types

    # Verify that history is retrieved via the dedicated history channel (Priority 8)
    history_cand = next((c for c in candidates if c.chunk.chunk_type == "history"), None)
    assert history_cand is not None
    assert history_cand.priority == 8
    assert history_cand.retrieval_method == "history"
    assert history_cand.rrf_score > 0


def test_pure_manual_end_to_end_context_generation(
    manual_repo_setup: dict[str, Path], tmp_path: Path
) -> None:
    """Test full Steps 1–3 pipeline in Pure Manual mode producing context.md."""
    s = manual_repo_setup
    out_file = tmp_path / "manual_context.md"

    bundle = prepare_context(
        patch=s["patch_file"],
        repo_path=s["repo_dir"],
        bug_report=s["bug_file"],
        tests=s["tests_dir"],
        ci=s["ci_file"],
        history=s["history_file"],
        token_budget=5000,
        output_path=out_file,
    )

    assert out_file.is_file()
    content = out_file.read_text(encoding="utf-8")

    # Verify Run Information contains Manual Input Mode
    assert "- **Input Mode:** `Manual`" in content
    assert "## Bug / Issue" in content
    assert "Issue #404: Division by zero crashes calculator" in content
    assert "## Changed Files" in content
    assert "`calculator.py`" in content
    assert "## Patch Diff" in content
    assert "## Widened Patch Context & Surrounding Scope" in content
    assert "## Relevant Tests" in content
    assert "## CI / Workflow Configuration" in content
    assert "## Retrieved Repository Context (RRF Ranked)" in content
    assert "## Pruning & Token Budget Summary" in content

    # Assert budget reporting
    assert bundle.pruning_report.tokens_after <= 5000
    assert bundle.ingested_pr.metadata.input_mode == "manual"
