"""Tests for Steps 1–3 stabilization, LLM runtime observability, and OKF output.

Verifies:
A. LLM runtime status
B. Successful LLM path using mocked provider
C. Failed LLM -> deterministic fallback
D. Actual model tracking
E. LLM pruning enabled
F. LLM pruning disabled
G. LLM pruning failure -> deterministic fallback
H. context.md runtime section
I. OKF YAML frontmatter
J. OKF index generation
K. OKF files contain no secrets
L. OKF output matches ContextBundle data
M. Missing optional data is represented as unavailable
N. Existing pipeline still works without API key
Live. Optional live LLM test (@pytest.mark.live_llm)
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from pinocchio.core.llm_client import LLMClient
from pinocchio.core.runtime_status import LLMRuntimeStatus
from pinocchio_research.context.bundle import ContextBundle
from pinocchio_research.context.markdown_writer import generate_context_markdown
from pinocchio_research.context.okf_writer import write_okf_knowledge
from pinocchio.ingest.pr_models import ChangedFileInfo, IngestedPR, PRMetadata
from pinocchio_research.pipeline import prepare_context
from pinocchio_research.pruning.pruner import ContextPruner, PruningReport
from pinocchio.retrieve.models import CodeChunk, RetrievedChunk
from pinocchio.ingest.widen.llm_understanding import StructuredPatchUnderstanding, understand_patch
from pinocchio.ingest.widen.patch_widener import ChangedSymbol, WidenedPatchResult, WidenFileResult


@pytest.fixture
def minimal_bundle() -> ContextBundle:
    """Create a minimal synthetic ContextBundle for tests."""
    meta = PRMetadata(
        repo_owner="test-owner",
        repo_name="test-repo",
        pr_number=99,
        title="Fix null pointer exception in helper",
        body="Resolves crash on null input in helper()",
        state="open",
        author="alice",
        base_sha="1111222233334444555566667777888899990000",
        head_sha="aaaabbbbccccddddeeeeffff0000111122223333",
        base_ref="main",
        head_ref="fix-helper",
        created_at="2026-09-30T10:00:00Z",
        updated_at="2026-09-30T11:00:00Z",
        html_url="https://github.com/test-owner/test-repo/pull/99",
        issue_text="Issue #99: helper() crashes on None input",
    )
    changed_file = ChangedFileInfo(
        filename="helper.py",
        status="modified",
        additions=3,
        deletions=1,
        patch_diff=(
            "--- a/helper.py\n+++ b/helper.py\n@@ -5,3 +5,5 @@\n"
            "-    return val.strip()\n"
            "+    if val is None: return ''\n+    return val.strip()"
        ),
        base_content="def helper(val):\n    return val.strip()\n",
        head_content=(
            "def helper(val):\n    if val is None:\n        return ''\n    return val.strip()\n"
        ),
    )
    pr = IngestedPR(
        metadata=meta,
        changed_files=[changed_file],
        unified_diff=changed_file.patch_diff,
        commits=[],
        repo_tree=["helper.py"],
        primary_language="Python",
        relevant_test_files=[],
    )

    sym = ChangedSymbol(
        symbol_name="helper",
        symbol_kind="function",
        enclosing_class=None,
        start_line=1,
        end_line=5,
        changed_lines=[(2, 3)],
        surrounding_code="def helper(val):\n    if val is None: return ''\n    return val.strip()",
        callees=["strip"],
        callers=[],
        error_handling=[],
    )
    widen_file = WidenFileResult(
        file_path="helper.py",
        status="modified",
        added_lines=["    if val is None: return ''"],
        deleted_lines=["    return val.strip()"],
        changed_line_ranges=[(2, 3)],
        changed_symbols=[sym],
        surrounding_file_context=(
            "def helper(val):\n    if val is None:\n        return ''\n    return val.strip()"
        ),
    )
    widened = WidenedPatchResult(
        files=[widen_file],
        all_changed_symbols=["helper"],
        all_callees=["strip"],
        all_callers=[],
    )

    understanding = StructuredPatchUnderstanding(
        intent="Fix null pointer exception in helper when val is None",
        changed_behavior="helper now guards against None input and returns empty string",
        affected_symbols=["helper"],
        assumptions=["Input may be None or str"],
        suspected_edge_cases=["Non-string input types"],
        dependencies=["strip"],
        retrieval_queries=["helper null check", "helper strip"],
        confidence=0.92,
        uncertainties=["Whether empty string is expected or None should raise"],
    )

    chunk = RetrievedChunk(
        chunk=CodeChunk(
            chunk_id="helper_py_1_5",
            file="helper.py",
            symbol="helper",
            start_line=1,
            end_line=5,
            chunk_type="function",
            commit="aaaabbbb",
            language="Python",
            content="def helper(val):\n    if val is None: return ''\n    return val.strip()",
            token_count=25,
        ),
        rrf_score=0.88,
        priority=1,
        protected=True,
        relevance_reason="Contains modified symbol helper",
    )

    report = PruningReport(
        tokens_before=100,
        tokens_after=25,
        chunks_before=4,
        chunks_after=1,
        protected_chunks_kept=1,
        pruned_chunks_count=3,
        max_budget=4000,
    )

    rt = LLMRuntimeStatus(
        enabled=True,
        provider="OpenRouter",
        requested_model="openrouter/free",
        actual_model="nvidia/nemotron-3-ultra-550b-a55b:free",
        calls_made=1,
        successful_calls=1,
        failed_calls=0,
        fallback_used=False,
        latency_ms=120.5,
        llm_pruning_enabled=False,
        llm_pruning_calls=0,
        llm_pruning_fallback=False,
    )

    return ContextBundle.create(
        ingested_pr=pr,
        widened_result=widened,
        understanding=understanding,
        selected_chunks=[chunk],
        pruning_report=report,
        token_budget=4000,
        runtime_status=rt,
    )


# =============================================================================
# A. LLM Runtime Status
# =============================================================================


def test_llm_runtime_status_recording() -> None:
    """Verify LLMRuntimeStatus records success, failure, latency, and model tracking."""
    status = LLMRuntimeStatus(
        enabled=True,
        provider="OpenRouter",
        requested_model="openrouter/free",
    )
    assert status.calls_made == 0
    assert status.successful_calls == 0
    assert status.fallback_used is False

    # Record success
    status.record_call_success(actual_model="test-actual-model-v1", latency_ms=85.2)
    assert status.calls_made == 1
    assert status.successful_calls == 1
    assert status.actual_model == "test-actual-model-v1"
    assert status.latency_ms == 85.2

    # Record failure
    status.record_call_failure("API connection timeout")
    assert status.calls_made == 2
    assert status.failed_calls == 1
    assert status.fallback_used is True
    assert status.last_error == "API connection timeout"

    d = status.to_dict()
    assert d["provider"] == "OpenRouter"
    assert d["actual_model"] == "test-actual-model-v1"
    assert d["fallback_used"] is True


# =============================================================================
# B. Successful LLM Path Using Mocked Provider
# =============================================================================


def test_successful_llm_path_mocked() -> None:
    """Verify understand_patch successfully consumes and validates LLM JSON output."""
    widened = WidenedPatchResult(
        files=[],
        all_changed_symbols=["calculate"],
        all_callees=[],
        all_callers=[],
    )
    llm_output = json.dumps(
        {
            "intent": "Resolve precision loss in calculate",
            "changed_behavior": "Uses Decimal instead of float",
            "affected_symbols": ["calculate"],
            "assumptions": ["Inputs are numeric strings or floats"],
            "suspected_edge_cases": ["NaN or Inf values"],
            "dependencies": ["decimal.Decimal"],
            "retrieval_queries": ["calculate precision", "Decimal usage"],
            "confidence": 0.88,
            "uncertainties": ["Performance overhead of Decimal"],
        }
    )

    rt = LLMRuntimeStatus(enabled=True, provider="Groq", requested_model="llama-3.3-70b-versatile")
    mock_callable = MagicMock(return_value=llm_output)

    res = understand_patch(
        bug_description="Precision bug",
        pr_title="Fix calculate precision",
        pr_description="Use Decimal",
        patch_diff="--- a/f.py\n+++ b/f.py",
        widened_result=widened,
        llm_callable=mock_callable,
        runtime_status=rt,
    )

    assert mock_callable.called
    assert res.intent == "Resolve precision loss in calculate"
    assert res.changed_behavior == "Uses Decimal instead of float"
    assert "calculate" in res.affected_symbols
    assert res.confidence == 0.88
    # Verify explicit alias
    assert res.llm_understanding_confidence == 0.88
    assert rt.successful_calls == 1
    assert rt.fallback_used is False


# =============================================================================
# C. Failed LLM -> Deterministic Fallback
# =============================================================================


def test_failed_llm_fallback() -> None:
    """Verify failed LLM callable falls back to deterministic extraction."""
    widened = WidenedPatchResult(
        files=[],
        all_changed_symbols=["parse_token"],
        all_callees=["isspace"],
        all_callers=[],
    )

    def broken_callable(_prompt: str) -> str:
        raise ConnectionError("Endpoint unreachable")

    rt = LLMRuntimeStatus(enabled=True, provider="OpenRouter", requested_model="openrouter/free")

    res = understand_patch(
        bug_description="Crash on empty string input in parse_token",
        pr_title="Fix parse_token empty string crash",
        pr_description="Guard empty string",
        patch_diff="--- a/f.py\n+++ b/f.py\n+ if not token: return None",
        widened_result=widened,
        llm_callable=broken_callable,
        runtime_status=rt,
    )

    # Must NOT raise exception
    assert res is not None
    assert rt.failed_calls == 1
    assert rt.fallback_used is True
    assert "Endpoint unreachable" in (rt.last_error or "")
    # Deterministic fallback filled the intent
    assert "parse_token" in res.intent or "Crash" in res.intent
    assert "parse_token" in res.affected_symbols


# =============================================================================
# D. Actual Model Tracking
# =============================================================================


def test_actual_model_tracking_from_api_response() -> None:
    """Verify that actual model slug returned in API response is captured rather than guessed."""
    client = LLMClient(api_key="test-key", model="openrouter/free")

    mock_resp = MagicMock()
    mock_resp.json.return_value = {
        "model": "google/gemini-2.0-flash-exp:free",
        "choices": [{"message": {"content": '{"intent": "test"}'}}],
    }
    mock_resp.raise_for_status.return_value = None

    with patch("requests.post", return_value=mock_resp):
        res = client.complete("Prompt")
        assert res == '{"intent": "test"}'
        assert client.last_actual_model == "google/gemini-2.0-flash-exp:free"
        assert client.last_latency_ms > 0


def test_actual_model_tracking_unknown_when_absent() -> None:
    """Verify that if API response omits model field, it records unknown and does not guess."""
    client = LLMClient(api_key="test-key", model="openrouter/free")

    mock_resp = MagicMock()
    mock_resp.json.return_value = {
        "choices": [{"message": {"content": "ok"}}],
    }
    mock_resp.raise_for_status.return_value = None

    with patch("requests.post", return_value=mock_resp):
        client.complete("Prompt")
        assert client.last_actual_model == "unknown"


# =============================================================================
# E. LLM Pruning Enabled
# =============================================================================


def test_llm_pruning_enabled() -> None:
    """Verify that with enable_llm_pruning=True, LLM pruning evaluation is invoked."""
    chunk = RetrievedChunk(
        chunk=CodeChunk(
            chunk_id="chunk_1",
            file="logic.py",
            symbol="run_logic",
            start_line=1,
            end_line=10,
            chunk_type="function",
            commit="c1",
            language="Python",
            content="def run_logic(): pass",
            token_count=50,
        ),
        rrf_score=0.2,
        priority=3,
    )
    understanding = StructuredPatchUnderstanding(
        intent="Refactor run_logic",
        changed_behavior="Clean up logic",
        affected_symbols=["run_logic"],
    )

    llm_pruning_response = json.dumps(
        [
            {
                "chunk_id": "chunk_1",
                "relevance": 0.95,
                "reason": "Crucial function execution logic",
                "critical": True,
            }
        ]
    )
    mock_llm = MagicMock(return_value=llm_pruning_response)

    rt = LLMRuntimeStatus(enabled=True)
    pruner = ContextPruner(max_context_tokens=1000, enable_llm_pruning=True)
    selected, report = pruner.prune(
        candidate_chunks=[chunk],
        understanding=understanding,
        llm_callable=mock_llm,
        runtime_status=rt,
    )

    assert mock_llm.called
    assert rt.llm_pruning_enabled is True
    assert rt.llm_pruning_calls == 1
    assert rt.llm_pruning_fallback is False
    assert len(selected) == 1
    assert selected[0].is_critical is True


# =============================================================================
# F. LLM Pruning Disabled
# =============================================================================


def test_llm_pruning_disabled() -> None:
    """Verify that when enable_llm_pruning=False, LLM is never called for pruning."""
    chunk = RetrievedChunk(
        chunk=CodeChunk(
            chunk_id="chunk_1",
            file="logic.py",
            symbol="run_logic",
            start_line=1,
            end_line=10,
            chunk_type="function",
            commit="c1",
            language="Python",
            content="def run_logic(): pass",
            token_count=50,
        ),
        rrf_score=0.4,
        priority=2,
    )
    understanding = StructuredPatchUnderstanding(
        intent="Refactor run_logic",
        changed_behavior="Clean up logic",
        affected_symbols=["run_logic"],
    )

    mock_llm = MagicMock()
    rt = LLMRuntimeStatus(enabled=True)
    pruner = ContextPruner(max_context_tokens=1000, enable_llm_pruning=False)
    selected, report = pruner.prune(
        candidate_chunks=[chunk],
        understanding=understanding,
        llm_callable=mock_llm,
        runtime_status=rt,
    )

    assert not mock_llm.called
    assert rt.llm_pruning_enabled is False
    assert rt.llm_pruning_calls == 0
    assert len(selected) == 1


# =============================================================================
# G. LLM Pruning Failure -> Deterministic Fallback
# =============================================================================


def test_llm_pruning_failure_deterministic_fallback() -> None:
    """Verify LLM pruning failure falls back to deterministic scoring."""
    chunk = RetrievedChunk(
        chunk=CodeChunk(
            chunk_id="chunk_1",
            file="logic.py",
            symbol="run_logic",
            start_line=1,
            end_line=10,
            chunk_type="function",
            commit="c1",
            language="Python",
            content="def run_logic(): pass",
            token_count=50,
        ),
        rrf_score=0.3,
        priority=2,
    )
    understanding = StructuredPatchUnderstanding(
        intent="Refactor run_logic",
        changed_behavior="Clean up logic",
        affected_symbols=["run_logic"],
    )

    def failing_pruning_callable(_prompt: str) -> str:
        raise RuntimeError("Pruning model 503 Overloaded")

    rt = LLMRuntimeStatus(enabled=True)
    pruner = ContextPruner(max_context_tokens=1000, enable_llm_pruning=True)

    selected, report = pruner.prune(
        candidate_chunks=[chunk],
        understanding=understanding,
        llm_callable=failing_pruning_callable,
        runtime_status=rt,
    )

    assert rt.llm_pruning_fallback is True
    assert len(selected) == 1  # Successfully kept via deterministic fallback


# =============================================================================
# H. context.md Runtime Section
# =============================================================================


def test_context_md_runtime_section(minimal_bundle: ContextBundle) -> None:
    """Verify that context.md contains the exact required # Runtime section."""
    md = generate_context_markdown(minimal_bundle)

    assert "## Runtime" in md
    assert "- LLM Enabled: true" in md
    assert "- LLM Provider: OpenRouter" in md
    assert "- Requested Model: openrouter/free" in md
    assert "- Actual Model: nvidia/nemotron-3-ultra-550b-a55b:free" in md
    assert "- LLM Calls: 1" in md
    assert "- Successful Calls: 1" in md
    assert "- Failed Calls: 0" in md
    assert "- Fallback Used: false" in md
    assert "- LLM Pruning: disabled" in md
    assert "- LLM Pruning Calls: 0" in md
    assert "- Embedding Model: BAAI/bge-small-en-v1.5" in md
    assert "- Reranker Model: cross-encoder/ms-marco-MiniLM-L-6-v2" in md


# =============================================================================
# I. OKF YAML Frontmatter
# =============================================================================


def test_okf_yaml_frontmatter(minimal_bundle: ContextBundle, tmp_path: Path) -> None:
    """Verify that generated OKF files have valid YAML frontmatter with required keys."""
    written = write_okf_knowledge(minimal_bundle, output_dir=tmp_path)

    for doc_name, path in written.items():
        content = path.read_text(encoding="utf-8")
        assert content.startswith("---\n"), f"{doc_name} missing frontmatter start"
        parts = content.split("---\n")
        assert len(parts) >= 3, f"{doc_name} missing frontmatter delimiter"
        frontmatter_text = parts[1]

        # Verify minimal required metadata fields
        assert "type:" in frontmatter_text
        assert 'version: "1.0"' in frontmatter_text or "version: '1.0'" in frontmatter_text
        assert "run_id:" in frontmatter_text
        assert "repository:" in frontmatter_text
        assert "commit:" in frontmatter_text
        assert "patch_hash:" in frontmatter_text
        assert "provider:" in frontmatter_text
        assert "requested_model:" in frontmatter_text
        assert "actual_model:" in frontmatter_text
        assert "llm_enabled:" in frontmatter_text
        assert "fallback_used:" in frontmatter_text


# =============================================================================
# J. OKF Index Generation
# =============================================================================


def test_okf_index_generation(minimal_bundle: ContextBundle, tmp_path: Path) -> None:
    """Verify okf/index.md links only to generated files that exist."""
    written = write_okf_knowledge(minimal_bundle, output_dir=tmp_path)

    index_path = written["index"]
    assert index_path.is_file()
    index_content = index_path.read_text(encoding="utf-8")

    assert "# PINOCCHIO Knowledge Index" in index_content
    assert "- [Patch](patch.md)" in index_content
    assert "- [Evidence](evidence.md)" in index_content
    assert "- [Tests](tests.md)" in index_content
    assert "- [Runtime](runtime.md)" in index_content
    assert "- [History](history.md)" in index_content

    # Verify all linked files actually exist on disk
    assert (tmp_path / "patch.md").is_file()
    assert (tmp_path / "evidence.md").is_file()
    assert (tmp_path / "tests.md").is_file()
    assert (tmp_path / "runtime.md").is_file()
    assert (tmp_path / "history.md").is_file()


# =============================================================================
# K. OKF Files Contain No Secrets
# =============================================================================


def test_okf_files_contain_no_secrets(minimal_bundle: ContextBundle, tmp_path: Path) -> None:
    """Audit that no raw API keys or Authorization headers leak into OKF files."""
    secret_key = "sk-or-v1-abcdef0123456789abcdef0123456789"
    minimal_bundle.runtime_status = LLMRuntimeStatus(
        enabled=True,
        provider="OpenRouter",
        last_error=f"401 Client Error: Bearer {secret_key}",
    )

    written = write_okf_knowledge(minimal_bundle, output_dir=tmp_path)
    for path in written.values():
        content = path.read_text(encoding="utf-8")
        assert secret_key not in content
        assert "Bearer sk-or-v1" not in content


# =============================================================================
# L. OKF Output Matches ContextBundle Data
# =============================================================================


def test_okf_matches_context_bundle(minimal_bundle: ContextBundle, tmp_path: Path) -> None:
    """Verify that OKF files are directly derived from the same ContextBundle without drift."""
    written = write_okf_knowledge(minimal_bundle, output_dir=tmp_path)

    patch_md = written["patch"].read_text(encoding="utf-8")
    assert minimal_bundle.understanding.intent in patch_md
    assert minimal_bundle.understanding.changed_behavior in patch_md
    assert "helper" in patch_md

    evidence_md = written["evidence"].read_text(encoding="utf-8")
    assert "helper_py_1_5" in evidence_md
    assert "Contains modified symbol helper" in evidence_md

    runtime_md = written["runtime"].read_text(encoding="utf-8")
    assert minimal_bundle.runtime_status.actual_model in runtime_md


# =============================================================================
# M. Missing Optional Data Represented as Unavailable
# =============================================================================


def test_missing_optional_data_as_unavailable(
    minimal_bundle: ContextBundle,
    tmp_path: Path,
) -> None:
    """Verify missing components are marked Status: Not available."""
    # Ensure no commits and no test chunks
    minimal_bundle.ingested_pr.commits = []
    minimal_bundle.ingested_pr.changed_files = [
        f for f in minimal_bundle.ingested_pr.changed_files if "test" not in f.filename
    ]
    minimal_bundle.understanding.test_keywords_cache = []
    minimal_bundle.selected_chunks = []
    minimal_bundle.overfitting_report = None

    written = write_okf_knowledge(minimal_bundle, output_dir=tmp_path)

    # History
    history_md = written["history"].read_text(encoding="utf-8")
    assert "Status: Not available" in history_md

    # Evidence
    evidence_md = written["evidence"].read_text(encoding="utf-8")
    assert "Status: Not available" in evidence_md

    # Overfitting should not exist or be marked unavailable
    assert "overfitting" not in written


# =============================================================================
# N. Existing Pipeline Still Works Without API Key
# =============================================================================


def test_existing_pipeline_still_works_without_api_key(
    tmp_path: Path,
) -> None:
    """Verify prepare_context runs to completion without any API key."""
    patch_file = tmp_path / "fix.diff"
    diff_text = (
        "--- a/calc.py\n+++ b/calc.py\n@@ -1,3 +1,4 @@\n"
        " def add(a, b):\n+    if a is None: return b\n"
        "     return a + b\n"
    )
    patch_file.write_text(
        diff_text,
        encoding="utf-8",
    )
    repo_dir = tmp_path / "repo"
    repo_dir.mkdir()
    (repo_dir / "calc.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")

    out_md = tmp_path / "output_context.md"
    okf_dir = tmp_path / "okf"

    bundle = prepare_context(
        patch=patch_file,
        repo_path=repo_dir,
        output_path=out_md,
        okf_dir=okf_dir,
        token_budget=2000,
    )

    assert out_md.is_file()
    assert (okf_dir / "index.md").is_file()
    assert (okf_dir / "patch.md").is_file()
    assert bundle.runtime_status is not None
    assert bundle.runtime_status.enabled is False
    assert bundle.runtime_status.fallback_used is False


# =============================================================================
# Live LLM Test (Opt-in via pytest -m live_llm)
# =============================================================================


@pytest.mark.live_llm
def test_live_openrouter_call_opt_in() -> None:
    """Opt-in live integration test verifying an actual HTTP call to the configured LLM.

    Run explicitly with:
        pytest -m live_llm
    Skipped by default when no live key is present.
    """
    key = os.environ.get("OPENROUTER_API_KEY") or os.environ.get("GROQ_API_KEY")
    if not key:
        pytest.skip("No live LLM API key found in environment for opt-in live test")

    client = LLMClient()
    prompt = 'Return ONLY a JSON object: {"greeting": "hello", "step": 1}'
    response_text = client.complete(prompt)

    assert response_text is not None
    assert len(response_text) > 0
    # Verify response contains JSON
    data = json.loads(response_text.strip("`").strip().replace("json", ""))
    assert "greeting" in data or "step" in data
    assert client.last_actual_model != "unknown"
