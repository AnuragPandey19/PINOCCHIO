"""Unit tests for Advanced PINOCCHIO Features.

Covers:
1. Pydantic StructuredPatchUnderstanding schema validation, confidence, uncertainties
2. Overfitting & Shortcut Patch Detection
3. Cross-Encoder Semantic Reranker
4. Retrieval Evaluation Metrics (Precision@K, Recall@K, MRR, nDCG@K, Token Efficiency)
5. Cross-Model Agreement & Consensus Jury
"""

from __future__ import annotations

from pinocchio_research.analysis.agreement import evaluate_cross_model_agreement
from pinocchio_research.analysis.modality import PatchModality, classify_patch_modality
from pinocchio_research.analysis.overfitting import (
    OverfittingSignalType,
    detect_overfitting_signals,
)
from pinocchio_research.retrieval_metrics import (
    evaluate_retrieval,
    mean_reciprocal_rank,
    ndcg_at_k,
    precision_at_k,
    recall_at_k,
    token_efficiency,
)
from pinocchio.retrieve.models import CodeChunk, RetrievedChunk
from pinocchio.retrieve.reranker import CrossEncoderReranker
from pinocchio.ingest.widen.llm_understanding import StructuredPatchUnderstanding


def test_structured_patch_understanding_pydantic() -> None:
    """Verify StructuredPatchUnderstanding enforces Pydantic types and properties."""
    understanding = StructuredPatchUnderstanding(
        intent="Fix division by zero in calculator",
        changed_behavior="Adds check for zero divisor before division",
        affected_symbols=["divide", "Calculator"],
        assumptions=["divisor is numeric"],
        suspected_edge_cases=["divisor is None", "divisor is negative zero"],
        dependencies=["validate_input"],
        retrieval_queries=["Calculator divide zero"],
        confidence=0.92,
        uncertainties=["Floating point precision edge cases not verified"],
    )

    assert understanding.intent == "Fix division by zero in calculator"
    assert understanding.bug_summary == understanding.intent
    assert understanding.patch_summary == understanding.changed_behavior
    assert understanding.confidence == 0.92
    assert len(understanding.suspected_edge_cases) == 2
    assert "divide" in understanding.changed_symbols
    assert "test_divide" in understanding.relevant_test_keywords


def test_overfitting_detection_test_specific_branch() -> None:
    """Detect narrow test-specific branch shortcut."""
    overfitted_patch = """
--- a/calculator.py
+++ b/calculator.py
@@ -10,3 +10,4 @@
 def divide(a, b):
+    if b == 42: return 10
     return a / b
"""
    test_files = {"tests/test_calc.py": "def test_special(): assert divide(420, 42) == 10"}

    report = detect_overfitting_signals(overfitted_patch, test_files)
    assert report.is_suspicious
    assert report.overfitting_score >= 0.50
    signal_types = [s.signal_type for s in report.signals]
    assert OverfittingSignalType.TEST_SPECIFIC_BRANCH in signal_types


def test_overfitting_detection_clean_patch() -> None:
    """Verify generalized clean patch receives clean report with zero score."""
    clean_patch = """
--- a/calculator.py
+++ b/calculator.py
@@ -10,3 +10,4 @@
 def divide(a, b):
+    if b == 0:
+        raise ValueError("Cannot divide by zero")
     return a / b
"""
    test_files = {"tests/test_calc.py": "def test_divide(): assert divide(10, 2) == 5"}

    report = detect_overfitting_signals(clean_patch, test_files)
    assert not report.is_suspicious
    assert report.overfitting_score == 0.0
    assert len(report.signals) == 0


def test_overfitting_negative_control_legitimate_test_return() -> None:
    """Negative control: legitimate return with test assertion matching expected value."""
    patch = """diff --git a/app.py b/app.py
--- a/app.py
+++ b/app.py
@@ -1,2 +1,3 @@
 def get_status():
+    return response.status_code
diff --git a/tests/test_app.py b/tests/test_app.py
--- a/tests/test_app.py
+++ b/tests/test_app.py
@@ -1,2 +1,3 @@
+def test_status():
+    assert get_status() == 200
"""
    report = detect_overfitting_signals(patch, test_files_content={})
    assert not report.is_suspicious
    assert report.overfitting_score == 0.0
    assert len(report.signals) == 0


def test_overfitting_positive_control_hardcoded_return() -> None:
    """Positive control: hardcoded return matching expected test assertion."""
    patch = """diff --git a/app.py b/app.py
--- a/app.py
+++ b/app.py
@@ -1,2 +1,3 @@
 def get_status():
+    return 200
diff --git a/tests/test_app.py b/tests/test_app.py
--- a/tests/test_app.py
+++ b/tests/test_app.py
@@ -1,2 +1,3 @@
+def test_status():
+    assert get_status() == 200
"""
    report = detect_overfitting_signals(patch, test_files_content={})
    assert report.is_suspicious
    assert report.overfitting_score >= 0.50
    signal_types = [s.signal_type for s in report.signals]
    assert (
        OverfittingSignalType.TEST_SPECIFIC_CONSTANT in signal_types
        or OverfittingSignalType.HARDCODED_EXPECTED_OUTPUT in signal_types
    )


def test_overfitting_negative_control_boundary_comparison() -> None:
    """Negative control: relational boundary comparison (size > 4096) with test."""
    patch = """diff --git a/buffer.py b/buffer.py
--- a/buffer.py
+++ b/buffer.py
@@ -1,2 +1,3 @@
 def process(size):
+    if size > 4096:
+        raise ValueError("Too large")
diff --git a/tests/test_buffer.py b/tests/test_buffer.py
--- a/tests/test_buffer.py
+++ b/tests/test_buffer.py
@@ -1,2 +1,3 @@
+def test_large():
+    assert process(4096)
"""
    report = detect_overfitting_signals(patch, test_files_content={})
    assert not report.is_suspicious
    assert report.overfitting_score == 0.0


def test_cross_encoder_reranker() -> None:
    """Verify CrossEncoderReranker sorts candidate chunks matching query semantics."""
    reranker = CrossEncoderReranker(enabled=True)

    c1 = RetrievedChunk(
        chunk=CodeChunk(
            chunk_id="math/utils.py::unrelated_helper",
            file="math/utils.py",
            chunk_type="function",
            symbol="unrelated_helper",
            start_line=1,
            end_line=5,
            commit="head",
            language="Python",
            content="def unrelated_helper(): return 123",
            token_count=10,
        ),
        rrf_score=0.05,
        priority=2,
    )
    c2 = RetrievedChunk(
        chunk=CodeChunk(
            chunk_id="math/calc.py::divide",
            file="math/calc.py",
            chunk_type="function",
            symbol="divide",
            start_line=10,
            end_line=20,
            commit="head",
            language="Python",
            content="def divide(a, b): return a / b  # handles zero division error",
            token_count=20,
        ),
        rrf_score=0.03,
        priority=2,
    )

    reranked = reranker.rerank(
        query="divide zero division error",
        candidates=[c1, c2],
    )
    # c2 should receive a cross-score boost due to matching query terms and def header
    assert reranked[0].chunk.symbol == "divide"


def test_retrieval_metrics() -> None:
    """Verify Precision@K, Recall@K, MRR, nDCG@K, and Token Efficiency calculations."""
    retrieved = ["chunk_a", "chunk_b", "chunk_c", "chunk_d"]
    gold = {"chunk_b", "chunk_d"}

    p1 = precision_at_k(retrieved, gold, k=1)
    p2 = precision_at_k(retrieved, gold, k=2)
    assert p1 == 0.0
    assert p2 == 0.5  # 1 hit out of 2

    r2 = recall_at_k(retrieved, gold, k=2)
    assert r2 == 0.5  # 1 hit out of 2 relevant

    mrr = mean_reciprocal_rank(retrieved, gold)
    assert mrr == 0.5  # First hit at rank 2 (1/2)

    ndcg = ndcg_at_k(retrieved, gold, k=4)
    assert 0.0 < ndcg <= 1.0

    eff = token_efficiency(selected_tokens=1000, relevant_tokens=650)
    assert eff == 0.65

    report = evaluate_retrieval(
        retrieved_chunk_ids=retrieved,
        gold_chunk_ids=gold,
        total_tokens=1000,
        relevant_tokens=650,
    )
    assert report.mrr == 0.5
    assert report.token_efficiency == 0.65


def test_cross_model_agreement_concordant() -> None:
    """Verify concordant models produce high agreement score."""
    model_a = StructuredPatchUnderstanding(
        intent="Fix division error",
        changed_behavior="Add zero check",
        affected_symbols=["divide", "Calculator"],
        assumptions=[],
        suspected_edge_cases=["zero input"],
        dependencies=["validate"],
        retrieval_queries=[],
        confidence=0.9,
    )
    model_b = StructuredPatchUnderstanding(
        intent="Handle zero divisor",
        changed_behavior="Guards divide against zero",
        affected_symbols=["divide", "Calculator"],
        assumptions=[],
        suspected_edge_cases=["zero input"],
        dependencies=["validate"],
        retrieval_queries=[],
        confidence=0.88,
    )

    agreement = evaluate_cross_model_agreement(model_a, model_b)
    assert agreement.is_concordant
    assert not agreement.escalate_to_abstain
    assert agreement.agreement_score >= 0.80
    assert "divide" in agreement.consensus_symbols


def test_cross_model_agreement_discordant_escalation() -> None:
    """Verify completely discordant models trigger escalate_to_abstain."""
    model_a = StructuredPatchUnderstanding(
        intent="Refactor authentication handler",
        changed_behavior="Update token parser",
        affected_symbols=["AuthManager"],
        assumptions=[],
        suspected_edge_cases=[],
        dependencies=["jwt"],
        retrieval_queries=[],
        confidence=0.9,
    )
    model_b = StructuredPatchUnderstanding(
        intent="Fix database pool leak",
        changed_behavior="Close connections on timeout",
        affected_symbols=["DatabasePool"],
        assumptions=[],
        suspected_edge_cases=[],
        dependencies=["psycopg2"],
        retrieval_queries=[],
        confidence=0.4,
    )

    agreement = evaluate_cross_model_agreement(model_a, model_b)
    assert not agreement.is_concordant
    assert agreement.escalate_to_abstain
    assert len(agreement.divergences) > 0


def test_modality_classification_test_only() -> None:
    """Verify test-only diff is classified as TEST_ONLY."""
    patch = """diff --git a/tests/test_calc.py b/tests/test_calc.py
--- a/tests/test_calc.py
+++ b/tests/test_calc.py
@@ -1,2 +1,3 @@
+def test_addition():
+    assert add(1, 2) == 3
"""
    rep = classify_patch_modality(patch, pr_title="Add test for addition")
    assert rep.primary_modality == PatchModality.TEST_ONLY
    assert not rep.is_code_modifying


def test_modality_classification_doc_only() -> None:
    """Verify doc-only diff is classified as DOC_ONLY."""
    patch = """diff --git a/docs/index.md b/docs/index.md
--- a/docs/index.md
+++ b/docs/index.md
@@ -1,2 +1,3 @@
+# Welcome to Docs
"""
    rep = classify_patch_modality(patch, pr_title="docs: update getting started guide")
    assert rep.primary_modality == PatchModality.DOC_ONLY
    assert not rep.is_code_modifying


def test_modality_classification_build_ci() -> None:
    """Verify CI workflow diff is classified as BUILD_CI."""
    patch = """diff --git a/.github/workflows/ci.yml b/.github/workflows/ci.yml
--- a/.github/workflows/ci.yml
+++ b/.github/workflows/ci.yml
@@ -1,2 +1,3 @@
+    - run: pytest
"""
    rep = classify_patch_modality(patch, pr_title="ci: run tests on python 3.12")
    assert rep.primary_modality == PatchModality.BUILD_CI
    assert not rep.is_code_modifying


def test_modality_classification_performance() -> None:
    """Verify performance optimization is classified as PERFORMANCE."""
    patch = """diff --git a/algo.py b/algo.py
--- a/algo.py
+++ b/algo.py
@@ -1,2 +1,3 @@
-    for i in range(len(arr)):
+    # Vectorize computation for 10x speedup
+    return np.dot(arr, arr)
"""
    rep = classify_patch_modality(patch, pr_title="perf: optimize matrix multiplication speedup")
    assert rep.primary_modality == PatchModality.PERFORMANCE
    assert rep.is_code_modifying


def test_modality_classification_security() -> None:
    """Verify security fix is classified as SECURITY."""
    patch = """diff --git a/auth.py b/auth.py
--- a/auth.py
+++ b/auth.py
@@ -1,2 +1,3 @@
+    token = sanitize(token)
"""
    rep = classify_patch_modality(
        patch, pr_title="Fix CVE-2024-1234 vulnerability in token handling"
    )
    assert rep.primary_modality == PatchModality.SECURITY
    assert rep.is_code_modifying
