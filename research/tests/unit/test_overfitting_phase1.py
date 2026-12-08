"""Unit tests for Phase 1 Overfitting Detection Engine improvements.

Tests:
TEST 1 - Correlated Signal Deduplication & Maximum Severity Pooling
TEST 2 - Defensive Null / Default Guard Contextual Exemption
TEST 3 - Recursion Base Case Contextual Exemption
TEST 4 - Empty Input / Base Condition Contextual Exemption
TEST 5 - Genuine Suspicious Constant Return Detection
TEST 6 - Existing Behavior Regression & Report-Only Semantics
"""

from __future__ import annotations

import math

from pinocchio_research.analysis.overfitting import (
    OverfittingSignalType,
    detect_overfitting_signals,
)


def test_correlated_signal_deduplication() -> None:
    """TEST 1: Correlated signals from a single shortcut construct are pooled via max-severity.

    Verifies:
    1. Multiple raw signals are still preserved for auditability.
    2. Correlated signals share the same evidence group.
    3. The pooled severity equals the maximum severity in that group.
    4. The aggregate score does not multiply correlated severities as independent evidence.
    """
    compound_shortcut_patch = """
--- a/solver.py
+++ b/solver.py
@@ -1,3 +1,5 @@
 def solve(a, b):
+    if a == 1 and b == 2:
+        return 0
     return a + b
"""
    test_files = {"tests/test_solver.py": "def test_solve(): assert solve(1, 2) == 0"}

    report = detect_overfitting_signals(compound_shortcut_patch, test_files)

    # 1. Verify multiple raw signals are emitted and preserved
    signal_types = {s.signal_type for s in report.signals}
    assert OverfittingSignalType.NARROW_EQUALITY_CHECK in signal_types
    assert OverfittingSignalType.TEST_SPECIFIC_BRANCH in signal_types
    assert OverfittingSignalType.HARDCODED_EXPECTED_OUTPUT in signal_types
    assert OverfittingSignalType.BYPASSED_GENERAL_LOGIC in signal_types

    # 2. Verify all 4 correlated signals share the single branch evidence group
    branch_group_key = "branch_shortcut:line_2"
    assert branch_group_key in report.grouped_signals
    assert len(report.grouped_signals[branch_group_key]) == 4

    # 3. Verify pooled severity equals max(0.90, 0.85, 0.60, 0.70) = 0.90
    expected_pooled_sev = 0.90
    assert math.isclose(
        report.pooled_severities[branch_group_key],
        expected_pooled_sev,
        rel_tol=1e-3,
    )

    # 4. Verify aggregate score uses pooled severity (1 - (1 - 0.90 * 0.6) = 0.54)
    # rather than naive independent multiplication (which would equal ~0.916)
    expected_score = 1.0 - (1.0 - (0.90 * 0.6))  # 0.54
    assert math.isclose(report.overfitting_score, expected_score, rel_tol=1e-3)
    assert report.overfitting_score < 0.80  # Demonstrably lower than unpooled 0.916
    assert report.is_suspicious


def test_defensive_null_guard() -> None:
    """TEST 2: Legitimate null/default defensive guard does not trigger false overfitting."""
    # Java null guard returning null
    null_patch_java = """
--- a/UserService.java
+++ b/UserService.java
@@ -10,3 +10,5 @@
 public User findUser(String id) {
+    if (id == null)
+        return null;
     return database.lookup(id);
 }
"""
    # Java null guard returning empty string
    empty_str_patch = """
--- a/StringUtils.java
+++ b/StringUtils.java
@@ -5,3 +5,5 @@
 public static String trim(String str) {
+    if (str == null)
+        return "";
     return str.strip();
 }
"""
    test_files = {"tests/test_service.py": "def test(): pass"}

    report_null = detect_overfitting_signals(null_patch_java, test_files)
    assert not report_null.is_suspicious
    assert report_null.overfitting_score == 0.0
    assert len(report_null.signals) == 0

    report_empty_str = detect_overfitting_signals(empty_str_patch, test_files)
    assert not report_empty_str.is_suspicious
    assert report_empty_str.overfitting_score == 0.0
    assert len(report_empty_str.signals) == 0


def test_recursion_base_case() -> None:
    """TEST 3: Recursion boundary base cases do not trigger false overfitting penalties."""
    recursion_patch = """
--- a/math_utils.py
+++ b/math_utils.py
@@ -1,3 +1,5 @@
 def factorial(n):
+    if n == 0:
+        return 1
     return n * factorial(n - 1)
"""
    java_recursion_patch = """
--- a/Tree.java
+++ b/Tree.java
@@ -1,3 +1,5 @@
 public int countNodes(Node node) {
+    if (node == null)
+        return 0;
     return 1 + countNodes(node.left) + countNodes(node.right);
 }
"""
    test_files = {"tests/test_math.py": "def test_fact(): assert factorial(0) == 1"}

    report = detect_overfitting_signals(recursion_patch, test_files)
    assert not report.is_suspicious
    assert report.overfitting_score == 0.0
    assert len(report.signals) == 0

    report_java = detect_overfitting_signals(java_recursion_patch, test_files)
    assert not report_java.is_suspicious
    assert report_java.overfitting_score == 0.0
    assert len(report_java.signals) == 0


def test_empty_input_base_condition() -> None:
    """TEST 4: Empty container checks do not receive penalties merely for constant return."""
    python_empty_patch = """
--- a/aggregator.py
+++ b/aggregator.py
@@ -1,3 +1,5 @@
 def calculate_sum(items):
+    if not items:
+        return 0
     return sum(items)
"""
    java_empty_patch = """
--- a/Processor.java
+++ b/Processor.java
@@ -10,3 +10,5 @@
 public int process(List<String> items) {
+    if (items.isEmpty())
+        return 0;
     return items.size();
 }
"""
    test_files = {"tests/test_agg.py": "def test_empty(): assert calculate_sum([]) == 0"}

    report_py = detect_overfitting_signals(python_empty_patch, test_files)
    assert not report_py.is_suspicious
    assert report_py.overfitting_score == 0.0
    assert len(report_py.signals) == 0

    report_java = detect_overfitting_signals(java_empty_patch, test_files)
    assert not report_java.is_suspicious
    assert report_java.overfitting_score == 0.0
    assert len(report_java.signals) == 0


def test_genuine_suspicious_constant_return() -> None:
    """TEST 5: Genuine shortcut constant returns that bypass general logic remain detectable."""
    suspicious_patch = """
--- a/auth.py
+++ b/auth.py
@@ -1,3 +1,5 @@
 def authenticate(user_token):
+    if user_token == "special_test_secret":
+        return True
     return verify_signature(user_token)
"""
    test_files = {
        "tests/test_auth.py": "def test_auth(): assert authenticate('special_test_secret') is True"
    }

    report = detect_overfitting_signals(suspicious_patch, test_files)
    assert report.is_suspicious
    assert report.overfitting_score >= 0.50

    signal_types = {s.signal_type for s in report.signals}
    assert OverfittingSignalType.TEST_SPECIFIC_BRANCH in signal_types
    assert OverfittingSignalType.HARDCODED_EXPECTED_OUTPUT in signal_types

    # Verify signals are pooled under the branch shortcut evidence group
    branch_grp = "branch_shortcut:line_2"
    assert branch_grp in report.pooled_severities
    assert report.pooled_severities[branch_grp] == 0.85


def test_existing_behavior_regression_and_report_only_semantics() -> None:
    """TEST 6: Regression verification of existing behavior and report-only semantics.

    Verifies:
    1. Classic divide-by-zero fix (defensive raise) remains clean (score == 0.0).
    2. Classic superficial branch (if b == 42: return 10) remains flagged (is_suspicious is True).
    3. Score satisfies 0.0 <= score <= 1.0.
    4. Report preserves to_dict serialization with evidence grouping and pooled severities.
    """
    clean_patch = """
--- a/calculator.py
+++ b/calculator.py
@@ -10,3 +10,4 @@
 def divide(a, b):
+    if b == 0:
+        raise ValueError("Cannot divide by zero")
     return a / b
"""
    suspicious_patch = """
--- a/calculator.py
+++ b/calculator.py
@@ -10,3 +10,4 @@
 def divide(a, b):
+    if b == 42: return 10
     return a / b
"""
    test_files = {"tests/test_calc.py": "def test_special(): assert divide(420, 42) == 10"}

    # 1. Clean patch
    clean_report = detect_overfitting_signals(clean_patch, test_files)
    assert not clean_report.is_suspicious
    assert clean_report.overfitting_score == 0.0

    # 2. Suspicious patch
    suspicious_report = detect_overfitting_signals(suspicious_patch, test_files)
    assert suspicious_report.is_suspicious
    assert suspicious_report.overfitting_score >= 0.50

    # 3. Report-only bounds and structure
    d = suspicious_report.to_dict()
    assert 0.0 <= d["overfitting_score"] <= 1.0
    assert "grouped_signals" in d
    assert "pooled_severities" in d
    assert isinstance(d["is_suspicious"], bool)


def test_suspicious_boundary_condition_not_exempt() -> None:
    """Negative control: n == 0 with arbitrary constant (999) remains detectable.

    Verifies that boundary checks (n == 0) are only exempt when returning standard
    mathematical/base-case values (0, 1, -1, None, False, etc.). An arbitrary magic
    constant like 999 or 123456 must NOT be exempt and must trigger overfitting detection.
    """
    suspicious_boundary_patch = """
--- a/processor.py
+++ b/processor.py
@@ -1,3 +1,5 @@
 def process(n):
+    if n == 0:
+        return 999
     return expensive_general_logic(n)
"""
    test_files = {"tests/test_proc.py": "def test(): assert process(0) == 999"}

    report = detect_overfitting_signals(suspicious_boundary_patch, test_files)
    assert report.is_suspicious
    assert report.overfitting_score >= 0.50

    signal_types = {s.signal_type for s in report.signals}
    assert OverfittingSignalType.TEST_SPECIFIC_BRANCH in signal_types
    assert OverfittingSignalType.HARDCODED_EXPECTED_OUTPUT in signal_types
    assert OverfittingSignalType.BYPASSED_GENERAL_LOGIC in signal_types

    branch_grp = "branch_shortcut:line_2"
    assert branch_grp in report.pooled_severities
    assert report.pooled_severities[branch_grp] == 0.85
