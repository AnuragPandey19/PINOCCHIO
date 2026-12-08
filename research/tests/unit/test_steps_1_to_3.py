"""Comprehensive test suite for PINOCCHIO Steps 1–3.

Tests:
1. GitHub ingestion & PR parsing
2. Step 1: Patch Widener, AST dependency analysis, and LLM patch understanding
3. Step 2: Intelligent chunking, BM25, Dense retrieval, and RRF rank fusion
4. Step 3: Context pruner, dependency protection, token budget enforcement,
   and context.md generation
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from pinocchio_research.ingestion.github_client import parse_repo_identifier
from pinocchio.ingest.pr_models import ChangedFileInfo, CommitInfo, IngestedPR, PRMetadata
from pinocchio_research.pipeline import prepare_context
from pinocchio_research.pruning.pruner import ContextPruner
from pinocchio.retrieve.bm25 import BM25Retriever
from pinocchio.retrieve.chunker import CodeAwareChunker
from pinocchio.retrieve.dense import DenseRetriever
from pinocchio.retrieve.models import CodeChunk, RetrievedChunk
from pinocchio.retrieve.query_generator import generate_retrieval_queries
from pinocchio.retrieve.rrf import reciprocal_rank_fusion
from pinocchio.ingest.widen.dependency_analyzer import (
    extract_callees_from_node,
    extract_definitions,
    extract_error_handling_from_node,
    extract_imports,
    find_callers_in_source,
)
from pinocchio.ingest.widen.diff_parser import parse_unified_diff
from pinocchio.ingest.widen.llm_understanding import PatchUnderstanding, understand_patch
from pinocchio.ingest.widen.patch_widener import widen_patch

CALCULATOR_PY = """import math
from utils import validate_input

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

    def calculate_ratio(self, val: float, total: float) -> float:
        return self.divide(val, total)
"""

TEST_CALCULATOR_PY = """import pytest
from calculator import Calculator

def test_divide():
    calc = Calculator()
    assert calc.divide(10, 2) == 5.0
    with pytest.raises(ZeroDivisionError):
        calc.divide(10, 0)
"""

CALCULATOR_DIFF = """--- a/calculator.py
+++ b/calculator.py
@@ -10,5 +10,7 @@
     def divide(self, a: float, b: float) -> float:
         validate_input(a, b)
+        if b == 0:
+            raise ZeroDivisionError("Cannot divide by zero")
         return round(a / b, self.precision)
"""


@pytest.fixture
def sample_ingested_pr() -> IngestedPR:
    """Create a sample IngestedPR matching the prompt's calculator divide example."""
    meta = PRMetadata(
        repo_owner="acme",
        repo_name="calculator-core",
        pr_number=42,
        title="Fix ZeroDivisionError in divide() method",
        body="Fixes #101: divide() was raising unhandled ZeroDivisionError when dividing by zero.",
        state="open",
        author="alice",
        base_sha="abc1234567890abcdef1234567890abcdef1234",
        head_sha="def9876543210fedcba9876543210fedcba9876",
        base_ref="main",
        head_ref="fix-zero-division",
        created_at="2026-09-30T10:00:00Z",
        updated_at="2026-09-30T11:00:00Z",
        html_url="https://github.com/acme/calculator-core/pull/42",
        linked_issues=["101"],
        issue_text="Issue #101: divide() crashes on zero input without proper error handling.",
    )
    changed_file = ChangedFileInfo(
        filename="calculator.py",
        status="modified",
        additions=2,
        deletions=0,
        patch_diff=CALCULATOR_DIFF,
        base_content=CALCULATOR_PY,
        head_content=CALCULATOR_PY,
    )
    test_file = ChangedFileInfo(
        filename="tests/test_calculator.py",
        status="modified",
        additions=5,
        deletions=0,
        patch_diff=(
            "--- a/tests/test_calculator.py\n"
            "+++ b/tests/test_calculator.py\n"
            "@@ -1,5 +1,7 @@\n"
            "+    with pytest.raises(ZeroDivisionError):\n"
            "+        calc.divide(10, 0)"
        ),
        base_content=TEST_CALCULATOR_PY,
        head_content=TEST_CALCULATOR_PY,
    )
    commits = [
        CommitInfo(
            sha="def98765",
            message="Prevent zero division with explicit check and ZeroDivisionError",
            author="alice",
            date="2026-09-30T10:30:00Z",
        )
    ]
    ci_workflows = {
        ".github/workflows/ci.yml": (
            "name: CI\n"
            "on: [push, pull_request]\n"
            "jobs:\n"
            "  test:\n"
            "    runs-on: ubuntu-latest\n"
            "    steps:\n"
            "    - uses: actions/checkout@v4\n"
            "    - run: pytest\n"
        )
    }

    return IngestedPR(
        metadata=meta,
        unified_diff=CALCULATOR_DIFF,
        changed_files=[changed_file, test_file],
        commits=commits,
        repo_tree=[
            "calculator.py",
            "tests/test_calculator.py",
            "utils.py",
            ".github/workflows/ci.yml",
        ],
        primary_language="Python",
        relevant_test_files=["tests/test_calculator.py"],
        ci_workflows=ci_workflows,
    )


# =============================================================================
# Ingestion Unit Tests
# =============================================================================


def test_parse_repo_identifier() -> None:
    assert parse_repo_identifier("owner/repo") == ("owner", "repo")
    assert parse_repo_identifier("https://github.com/owner/repo") == ("owner", "repo")
    assert parse_repo_identifier("https://github.com/owner/repo.git") == ("owner", "repo")
    assert parse_repo_identifier("git@github.com:owner/repo.git") == ("owner", "repo")

    with pytest.raises(ValueError):
        parse_repo_identifier("invalid_repo_string")


# =============================================================================
# Step 1: Patch Widener & Dependency Analysis Tests
# =============================================================================


def test_unified_diff_parser() -> None:
    file_diffs = parse_unified_diff(CALCULATOR_DIFF)
    assert len(file_diffs) == 1
    fd = file_diffs[0]
    assert fd.path == "calculator.py"
    assert len(fd.hunks) == 1
    hunk = fd.hunks[0]
    assert hunk.new_line_range == (10, 16)
    assert len(hunk.added_lines) == 2
    assert "if b == 0:" in hunk.added_lines[0][1]


def test_ast_dependency_analysis() -> None:
    defs = extract_definitions(CALCULATOR_PY)
    names = {d.name for d in defs}
    assert "Calculator" in names
    assert "divide" in names
    assert "calculate_ratio" in names

    # Callers of divide
    callers = find_callers_in_source(defs, "divide")
    assert "Calculator.calculate_ratio" in callers

    # Callees inside divide
    divide_def = next(d for d in defs if d.name == "divide")
    callees = extract_callees_from_node(divide_def.node)
    assert "validate_input" in callees
    assert "round" in callees

    # Error handling
    errs = extract_error_handling_from_node(divide_def.node)
    assert "raise ZeroDivisionError" in errs

    # Imports
    imports = extract_imports(CALCULATOR_PY)
    assert "math" in imports.modules
    assert imports.symbols.get("validate_input") == "utils"


def test_patch_widener(sample_ingested_pr: IngestedPR) -> None:
    widened = widen_patch(sample_ingested_pr)
    assert len(widened.files) >= 1
    calc_result = next(f for f in widened.files if f.file_path == "calculator.py")

    assert len(calc_result.changed_symbols) == 1
    sym = calc_result.changed_symbols[0]
    assert sym.symbol_name == "divide"
    assert sym.enclosing_class == "Calculator"
    assert sym.start_line <= 15
    assert "validate_input" in sym.callees
    assert "Calculator.calculate_ratio" in sym.callers
    assert "raise ZeroDivisionError" in sym.error_handling
    assert "ZeroDivisionError" in widened.all_referenced_symbols


# =============================================================================
# Step 1: LLM Patch Understanding Tests
# =============================================================================


def test_llm_patch_understanding_deterministic(sample_ingested_pr: IngestedPR) -> None:
    widened = widen_patch(sample_ingested_pr)
    understanding = understand_patch(
        bug_description=sample_ingested_pr.metadata.issue_text,
        pr_title=sample_ingested_pr.metadata.title,
        pr_description=sample_ingested_pr.metadata.body,
        patch_diff=sample_ingested_pr.unified_diff,
        widened_result=widened,
        llm_callable=None,
    )
    assert isinstance(understanding, PatchUnderstanding)
    assert "divide" in understanding.changed_symbols
    assert "ZeroDivisionError" in understanding.important_identifiers
    assert any("divide" in q for q in understanding.search_queries)
    assert "validate_input" in understanding.likely_dependencies
    assert any("test_divide" in k or "zero" in k for k in understanding.relevant_test_keywords)


def test_llm_patch_understanding_bans_forbidden_verdicts(sample_ingested_pr: IngestedPR) -> None:
    widened = widen_patch(sample_ingested_pr)

    # Simulated LLM response that incorrectly attempts to emit a verdict
    mock_response = json.dumps(
        {
            "bug_summary": "Zero division crash. The patch is CORRECT and should be accepted.",
            "patch_summary": "Adds check. OVERFITTED patch avoided.",
            "changed_symbols": ["divide"],
            "important_identifiers": ["ZeroDivisionError"],
            "search_queries": ["divide", "zero"],
            "likely_dependencies": ["validate_input"],
            "relevant_test_keywords": ["test_divide"],
        }
    )
    understanding = understand_patch(
        bug_description=sample_ingested_pr.metadata.issue_text,
        pr_title=sample_ingested_pr.metadata.title,
        pr_description=sample_ingested_pr.metadata.body,
        patch_diff=sample_ingested_pr.unified_diff,
        widened_result=widened,
        llm_callable=lambda _prompt: mock_response,
    )
    # Check that CORRECT and OVERFITTED are redacted
    assert "CORRECT" not in understanding.bug_summary
    assert "OVERFITTED" not in understanding.patch_summary


# =============================================================================
# Step 2: Intelligent Chunking & Hybrid Retrieval Tests
# =============================================================================


def test_code_aware_chunking() -> None:
    chunker = CodeAwareChunker()
    chunks = chunker.chunk_file(
        "calculator.py", CALCULATOR_PY, commit_sha="abc1234", language="Python"
    )

    types = {c.chunk_type for c in chunks}
    assert "function" in types or "class" in types

    divide_chunk = next(c for c in chunks if "divide" in c.symbol)
    assert divide_chunk.file == "calculator.py"
    assert divide_chunk.commit == "abc1234"
    assert divide_chunk.language == "Python"
    assert divide_chunk.token_count > 0

    meta_dict = divide_chunk.to_metadata_dict()
    assert meta_dict["file"] == "calculator.py"
    assert meta_dict["symbol"] == "Calculator.divide"
    assert meta_dict["chunk_type"] == "function"

    test_chunks = chunker.chunk_file(
        "tests/test_calculator.py", TEST_CALCULATOR_PY, commit_sha="abc1234", language="Python"
    )
    assert all(c.chunk_type == "test" for c in test_chunks)


def test_retrieval_query_generation(sample_ingested_pr: IngestedPR) -> None:
    widened = widen_patch(sample_ingested_pr)
    understanding = understand_patch(
        bug_description=sample_ingested_pr.metadata.issue_text,
        pr_title=sample_ingested_pr.metadata.title,
        pr_description=sample_ingested_pr.metadata.body,
        patch_diff=sample_ingested_pr.unified_diff,
        widened_result=widened,
    )
    queries = generate_retrieval_queries(
        widened_result=widened,
        understanding=understanding,
        pr_title=sample_ingested_pr.metadata.title,
        pr_body=sample_ingested_pr.metadata.body,
    )
    assert len(queries.keyword_queries) > 0
    assert len(queries.dense_queries) > 0
    assert len(queries.test_queries) > 0


def test_bm25_dense_rrf() -> None:
    chunker = CodeAwareChunker()
    chunks = chunker.chunk_file(
        "calculator.py", CALCULATOR_PY, commit_sha="abc123", language="Python"
    )
    chunks.extend(
        chunker.chunk_file(
            "tests/test_calculator.py", TEST_CALCULATOR_PY, commit_sha="abc123", language="Python"
        )
    )

    bm25 = BM25Retriever(chunks)
    bm25_results = bm25.search("divide ZeroDivisionError", top_k=5)
    assert len(bm25_results) > 0
    assert any("divide" in c[0].symbol for c in bm25_results)

    dense = DenseRetriever(chunks)
    dense_results = dense.search("handling division by zero error", top_k=5)
    assert len(dense_results) > 0

    # RRF Fusion
    fused = reciprocal_rank_fusion(bm25_results, dense_results, k=60, top_k=5)
    assert len(fused) > 0
    top_fused = fused[0]
    assert top_fused.rrf_score > 0
    assert top_fused.retrieval_method in ("bm25", "dense", "hybrid")


# =============================================================================
# Step 3: Context / Pruning Layer Tests
# =============================================================================


def test_dependency_and_test_protection() -> None:
    chunk_func = CodeChunk(
        chunk_id="calc.py::divide",
        file="calc.py",
        symbol="divide",
        start_line=10,
        end_line=20,
        chunk_type="function",
        commit="c1",
        language="Python",
        content="def divide(a, b): ...",
        token_count=100,
    )
    chunk_dep = CodeChunk(
        chunk_id="utils.py::validate_input",
        file="utils.py",
        symbol="validate_input",
        start_line=1,
        end_line=10,
        chunk_type="function",
        commit="c1",
        language="Python",
        content="def validate_input(a, b): ...",
        token_count=80,
    )
    chunk_test = CodeChunk(
        chunk_id="test_calc.py::test_divide",
        file="test_calc.py",
        symbol="test_divide",
        start_line=1,
        end_line=15,
        chunk_type="test",
        commit="c1",
        language="Python",
        content="def test_divide(): ...",
        token_count=120,
    )
    chunk_unrelated = CodeChunk(
        chunk_id="other.py::unrelated_fn",
        file="other.py",
        symbol="unrelated_fn",
        start_line=1,
        end_line=200,
        chunk_type="function",
        commit="c1",
        language="Python",
        content="def unrelated_fn(): ...",
        token_count=1500,
    )

    # Chunk with low score but protected by dependency analysis
    cand_dep = RetrievedChunk(chunk=chunk_dep, rrf_score=0.01, protected=True, priority=3)
    cand_unrelated = RetrievedChunk(
        chunk=chunk_unrelated, rrf_score=0.005, protected=False, priority=6
    )

    candidates = [
        RetrievedChunk(chunk=chunk_func, rrf_score=0.9, protected=True, priority=1),
        cand_dep,
        RetrievedChunk(chunk=chunk_test, rrf_score=0.7, protected=True, priority=2),
        cand_unrelated,
    ]

    understanding = PatchUnderstanding(
        bug_summary="division by zero",
        patch_summary="add check",
        changed_symbols=["divide"],
        important_identifiers=["ZeroDivisionError"],
        search_queries=["divide"],
        likely_dependencies=["validate_input"],
        relevant_test_keywords=["test_divide"],
    )

    pruner = ContextPruner(max_context_tokens=500)
    selected, report = pruner.prune(candidates, understanding)

    selected_ids = {c.chunk_id for c in selected}
    # Protected items MUST be retained even with low retrieval score
    assert "calc.py::divide" in selected_ids
    assert "utils.py::validate_input" in selected_ids
    assert "test_calc.py::test_divide" in selected_ids
    assert "other.py::unrelated_fn" not in selected_ids

    # Budget reporting assertions
    assert report.tokens_after <= 500
    assert report.tokens_before == 100 + 80 + 120 + 1500
    assert report.chunks_before == 4
    assert report.chunks_after == 3
    assert report.protected_chunks_kept == 3


def test_token_budget_enforcement() -> None:
    # Create chunks totaling 2000 tokens
    chunks = [
        RetrievedChunk(
            chunk=CodeChunk(
                chunk_id=f"chunk_{i}",
                file="f.py",
                symbol=f"fn_{i}",
                start_line=i * 10,
                end_line=i * 10 + 9,
                chunk_type="function",
                commit="c1",
                language="Python",
                content=f"def fn_{i}(): pass",
                token_count=200,
            ),
            rrf_score=0.5 - (i * 0.04),
            priority=5,
        )
        for i in range(10)
    ]
    understanding = PatchUnderstanding(
        bug_summary="",
        patch_summary="",
        changed_symbols=[],
        important_identifiers=[],
        search_queries=[],
    )

    # Budget: 700 tokens -> should fit at most 3 chunks (600 tokens)
    pruner = ContextPruner(max_context_tokens=700)
    selected, report = pruner.prune(chunks, understanding)

    assert report.tokens_after <= 700
    assert len(selected) == 3
    assert report.tokens_after == 600


# =============================================================================
# Step 3: context.md Generation and Master Pipeline Test
# =============================================================================


def test_markdown_writer_and_sections(sample_ingested_pr: IngestedPR, tmp_path: Path) -> None:
    repo_files = {
        "calculator.py": CALCULATOR_PY,
        "tests/test_calculator.py": TEST_CALCULATOR_PY,
        "utils.py": (
            "def validate_input(a, b):\n"
            "    if not isinstance(a, (int, float)) or not isinstance(b, (int, float)):\n"
            "        raise TypeError('Inputs must be numbers')\n"
        ),
    }
    out_file = tmp_path / "context.md"

    bundle = prepare_context(
        repo="acme/calculator-core",
        pr_number=42,
        token_budget=4000,
        output_path=out_file,
        ingested_pr_override=sample_ingested_pr,
        local_repo_files=repo_files,
    )
    assert bundle.ingested_pr.metadata.pr_number == 42

    assert out_file.is_file()
    content = out_file.read_text(encoding="utf-8")

    # Verify all required headings from specification
    assert "# PINOCCHIO Optimized Context" in content
    assert "## Run Information" in content
    assert "## Bug / Issue" in content
    assert "## Patch Summary" in content
    assert "## Changed Files" in content
    assert "## Changed Functions / Classes" in content
    assert "## Patch Diff" in content
    assert "## Widened Patch Context & Surrounding Scope" in content
    assert "## Structural Dependencies & Call Graph" in content
    assert "## Relevant Tests" in content
    assert "## CI / Workflow Configuration" in content
    assert "## Retrieved Repository Context (RRF Ranked)" in content
    assert "## Pruning & Token Budget Summary" in content

    # Verify run information details
    assert "acme/calculator-core" in content
    assert "#42" in content
    assert "abc1234567890abcdef1234567890abcdef1234" in content
    assert "def9876543210fedcba9876543210fedcba9876" in content

    # Verify pruning report in markdown
    assert "Configured Token Budget" in content
    assert "Tokens Before Pruning" in content
    assert "Tokens After Pruning" in content
