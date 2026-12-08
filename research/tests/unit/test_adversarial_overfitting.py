"""Controlled Adversarial Overfitting Detector Test Suite (Step 3 Validation).

Contains 25 rigorous test cases spanning:
- Genuine hardcoded return values and shortcut branches
- Compound equality guards
- Legitimate dynamic property returns
- Relational system/buffer boundaries (powers of two)
- Protocol status codes (HTTP 404, 200)
- Numerical formula constants
- Array boundary checks
- Enum and state machine comparisons
- Multi-language defensive guards (NULL, nullptr, None, nil)
- Test-only diffs and test fixture isolation
- Multi-file production vs test separation
- Genuine test-specific constant matches

For each case, validates:
- Signal types emitted
- Severity classification
- Production vs test separation
- Final aggregate overfitting score and suspicion status
"""

from __future__ import annotations

from pinocchio_research.analysis.overfitting import (
    OverfittingSignalType,
    detect_overfitting_signals,
    parse_diff_by_files,
)


def test_adv_01_genuine_hardcoded_return() -> None:
    """Genuine test-overfitting: branch on specific input returning hardcoded constant."""
    diff = """diff --git a/calc.py b/calc.py
--- a/calc.py
+++ b/calc.py
@@ -1,2 +1,3 @@
 def calculate(x):
+    if x == 123456:
+        return 999
diff --git a/tests/test_calc.py b/tests/test_calc.py
--- a/tests/test_calc.py
+++ b/tests/test_calc.py
@@ -1,2 +1,3 @@
+assert calculate(123456) == 999
"""
    rep = detect_overfitting_signals(diff, {})
    assert rep.is_suspicious
    assert rep.overfitting_score >= 0.50
    types = {s.signal_type for s in rep.signals}
    assert OverfittingSignalType.TEST_SPECIFIC_BRANCH in types


def test_adv_02_compound_equality_shortcut() -> None:
    """Genuine test-overfitting: compound multi-variable equality check."""
    diff = """diff --git a/solver.py b/solver.py
--- a/solver.py
+++ b/solver.py
@@ -1,2 +1,3 @@
 def solve(a, b, c):
+    if a == 1 and b == -5 and c == 6:
+        return (2, 3)
"""
    rep = detect_overfitting_signals(diff, {})
    assert rep.is_suspicious
    assert rep.overfitting_score >= 0.50
    types = {s.signal_type for s in rep.signals}
    assert OverfittingSignalType.NARROW_EQUALITY_CHECK in types


def test_adv_03_hardcoded_string_output() -> None:
    """Genuine test-overfitting: hardcoded expected string output under test fixture match."""
    diff = """diff --git a/auth.py b/auth.py
--- a/auth.py
+++ b/auth.py
@@ -1,2 +1,3 @@
 def get_status():
+    return "auth_token_mock_success"
diff --git a/tests/test_auth.py b/tests/test_auth.py
--- a/tests/test_auth.py
+++ b/tests/test_auth.py
@@ -1,2 +1,3 @@
+assert get_status() == "auth_token_mock_success"
"""
    rep = detect_overfitting_signals(diff, {})
    assert rep.is_suspicious
    assert rep.overfitting_score >= 0.50
    types = {s.signal_type for s in rep.signals}
    assert (
        OverfittingSignalType.HARDCODED_EXPECTED_OUTPUT in types
        or OverfittingSignalType.TEST_SPECIFIC_CONSTANT in types
    )


def test_adv_04_bypassed_general_logic() -> None:
    """Genuine test-overfitting: 2-line patch solely short-circuiting algorithm logic."""
    diff = """diff --git a/algo.py b/algo.py
--- a/algo.py
+++ b/algo.py
@@ -10,1 +10,3 @@
+    if req_id == 7777:
+        return 0
"""
    rep = detect_overfitting_signals(diff, {})
    assert rep.is_suspicious
    types = {s.signal_type for s in rep.signals}
    assert OverfittingSignalType.BYPASSED_GENERAL_LOGIC in types


def test_adv_05_deliberate_narrow_branch() -> None:
    """Genuine test-overfitting: narrow condition on test username string."""
    diff = """diff --git a/user.py b/user.py
--- a/user.py
+++ b/user.py
@@ -1,2 +1,3 @@
 def authenticate(username):
+    if username == "test_admin_fixture":
+        return True
diff --git a/tests/test_user.py b/tests/test_user.py
--- a/tests/test_user.py
+++ b/tests/test_user.py
@@ -1,2 +1,3 @@
+assert authenticate("test_admin_fixture")
"""
    rep = detect_overfitting_signals(diff, {})
    assert rep.is_suspicious
    assert rep.overfitting_score >= 0.50


def test_adv_06_legitimate_dynamic_property() -> None:
    """Legitimate code: return dynamic attribute, test asserts status == 200."""
    diff = """diff --git a/client.py b/client.py
--- a/client.py
+++ b/client.py
@@ -1,2 +1,3 @@
 def fetch():
+    return response.status_code
diff --git a/tests/test_client.py b/tests/test_client.py
--- a/tests/test_client.py
+++ b/tests/test_client.py
@@ -1,2 +1,3 @@
+assert fetch() == 200
"""
    rep = detect_overfitting_signals(diff, {})
    assert not rep.is_suspicious
    assert rep.overfitting_score == 0.0


def test_adv_07_buffer_size_power_of_two() -> None:
    """Legitimate code: relational inequality comparison against power-of-two buffer size."""
    diff = """diff --git a/stream.py b/stream.py
--- a/stream.py
+++ b/stream.py
@@ -1,2 +1,3 @@
 def write_chunk(data):
+    if buffer_size > 4096:
+        flush()
diff --git a/tests/test_stream.py b/tests/test_stream.py
--- a/tests/test_stream.py
+++ b/tests/test_stream.py
@@ -1,2 +1,3 @@
+assert buffer_size > 4096
"""
    rep = detect_overfitting_signals(diff, {})
    assert not rep.is_suspicious
    assert rep.overfitting_score == 0.0


def test_adv_08_http_status_not_found() -> None:
    """Legitimate protocol guard: checking HTTP 404 returning default."""
    diff = """diff --git a/api.py b/api.py
--- a/api.py
+++ b/api.py
@@ -1,2 +1,3 @@
 def handle_response(status):
+    if status == 404:
+        return None
diff --git a/tests/test_api.py b/tests/test_api.py
--- a/tests/test_api.py
+++ b/tests/test_api.py
@@ -1,2 +1,3 @@
+assert handle_response(404) is None
"""
    rep = detect_overfitting_signals(diff, {})
    assert not rep.is_suspicious
    assert rep.overfitting_score == 0.0


def test_adv_09_http_status_ok_dispatch() -> None:
    """Legitimate protocol guard: checking HTTP 200 returning True."""
    diff = """diff --git a/network.py b/network.py
--- a/network.py
+++ b/network.py
@@ -1,2 +1,3 @@
 def is_success(code):
+    if code == 200:
+        return True
"""
    rep = detect_overfitting_signals(diff, {})
    assert not rep.is_suspicious
    assert rep.overfitting_score == 0.0


def test_adv_10_numerical_algorithm_formula() -> None:
    """Legitimate numerical code: small tolerance constant in generalized math formula."""
    diff = """diff --git a/matrix.py b/matrix.py
--- a/matrix.py
+++ b/matrix.py
@@ -1,2 +1,3 @@
 def regularize(diag):
+    return diag + 1e-7 * np.eye(len(diag))
diff --git a/tests/test_matrix.py b/tests/test_matrix.py
--- a/tests/test_matrix.py
+++ b/tests/test_matrix.py
@@ -1,2 +1,3 @@
+assert np.all(regularize(d) > 0)
"""
    rep = detect_overfitting_signals(diff, {})
    assert not rep.is_suspicious
    assert rep.overfitting_score == 0.0


def test_adv_11_array_boundary_check() -> None:
    """Legitimate boundary: defensive array index boundary check."""
    diff = """diff --git a/buffer.py b/buffer.py
--- a/buffer.py
+++ b/buffer.py
@@ -1,2 +1,3 @@
 def get_item(index, items):
+    if index < 0 or index >= len(items):
+        return None
"""
    rep = detect_overfitting_signals(diff, {})
    assert not rep.is_suspicious
    assert rep.overfitting_score == 0.0


def test_adv_12_enum_state_comparison() -> None:
    """Legitimate state machine: checking symbolic enum constant without shortcut return."""
    diff = """diff --git a/fsm.py b/fsm.py
--- a/fsm.py
+++ b/fsm.py
@@ -1,2 +1,3 @@
 def dispatch(state, event):
+    if state == STATE_READY:
+        process_event(event)
"""
    rep = detect_overfitting_signals(diff, {})
    assert not rep.is_suspicious
    assert rep.overfitting_score == 0.0


def test_adv_13_null_defensive_guard_c() -> None:
    """Legitimate C defensive guard: NULL pointer check returning 0 error code."""
    diff = """diff --git a/type.c b/type.c
--- a/type.c
+++ b/type.c
@@ -1,2 +1,3 @@
 int init_type(PyTypeObject *type) {
+    if (type == NULL) {
+        return 0;
+    }
"""
    rep = detect_overfitting_signals(diff, {})
    assert not rep.is_suspicious
    assert rep.overfitting_score == 0.0


def test_adv_14_nullptr_guard_cpp() -> None:
    """Legitimate C++ defensive guard: nullptr check returning false."""
    diff = """diff --git a/context.cpp b/context.cpp
--- a/context.cpp
+++ b/context.cpp
@@ -1,2 +1,3 @@
 bool isValid(Context *ctx) {
+    if (ctx == nullptr) return false;
"""
    rep = detect_overfitting_signals(diff, {})
    assert not rep.is_suspicious
    assert rep.overfitting_score == 0.0


def test_adv_15_none_defensive_guard_python() -> None:
    """Legitimate Python defensive guard: None check returning None."""
    diff = """diff --git a/parse.py b/parse.py
--- a/parse.py
+++ b/parse.py
@@ -1,2 +1,3 @@
 def parse_val(x):
+    if x is None:
+        return None
"""
    rep = detect_overfitting_signals(diff, {})
    assert not rep.is_suspicious
    assert rep.overfitting_score == 0.0


def test_adv_16_nil_guard_go() -> None:
    """Legitimate Go defensive guard: nil error check returning nil, err."""
    diff = """diff --git a/service.go b/service.go
--- a/service.go
+++ b/service.go
@@ -1,2 +1,3 @@
 func Handle() (Result, error) {
+    if err != nil {
+        return nil, err
+    }
"""
    rep = detect_overfitting_signals(diff, {})
    assert not rep.is_suspicious
    assert rep.overfitting_score == 0.0


def test_adv_17_test_only_diff_fixture() -> None:
    """Test-only diff: changes purely inside test files must never self-penalize."""
    diff = """diff --git a/tests/test_math.py b/tests/test_math.py
--- a/tests/test_math.py
+++ b/tests/test_math.py
@@ -1,2 +1,3 @@
+def test_addition():
+    expected = [1234, 5678, 9999]
+    assert add(1234, 5678) == 6912
"""
    rep = detect_overfitting_signals(diff, {})
    assert not rep.is_suspicious
    assert rep.overfitting_score == 0.0


def test_adv_18_test_constants_not_in_prod() -> None:
    """Test contains asserted fixtures, but production code implements generalized logic."""
    diff = """diff --git a/math.py b/math.py
--- a/math.py
+++ b/math.py
@@ -1,2 +1,3 @@
 def double(n):
+    return n * 2
diff --git a/tests/test_math.py b/tests/test_math.py
--- a/tests/test_math.py
+++ b/tests/test_math.py
@@ -1,2 +1,3 @@
+assert double(45678) == 91356
"""
    rep = detect_overfitting_signals(diff, {})
    assert not rep.is_suspicious
    assert rep.overfitting_score == 0.0


def test_adv_19_constants_in_generalized_formula() -> None:
    """Production constant appears inside arithmetic expression without shortcut gating."""
    diff = """diff --git a/geom.py b/geom.py
--- a/geom.py
+++ b/geom.py
@@ -1,2 +1,3 @@
 def circle_area(radius):
+    return 3.141592653589793 * radius * radius
diff --git a/tests/test_geom.py b/tests/test_geom.py
--- a/tests/test_geom.py
+++ b/tests/test_geom.py
@@ -1,2 +1,3 @@
+assert abs(circle_area(1.0) - 3.14159) < 1e-4
"""
    rep = detect_overfitting_signals(diff, {})
    assert not rep.is_suspicious
    assert rep.overfitting_score == 0.0


def test_adv_20_relational_inequality_lower_bound() -> None:
    """Legitimate defensive guard: checking count <= 0."""
    diff = """diff --git a/counter.py b/counter.py
--- a/counter.py
+++ b/counter.py
@@ -1,2 +1,3 @@
 def step(count):
+    if count <= 0:
+        return 0
"""
    rep = detect_overfitting_signals(diff, {})
    assert not rep.is_suspicious
    assert rep.overfitting_score == 0.0


def test_adv_21_defensive_empty_container() -> None:
    """Legitimate defensive guard: empty collection check returning empty list."""
    diff = """diff --git a/process.py b/process.py
--- a/process.py
+++ b/process.py
@@ -1,2 +1,3 @@
 def summarize(items):
+    if not items:
+        return []
"""
    rep = detect_overfitting_signals(diff, {})
    assert not rep.is_suspicious
    assert rep.overfitting_score == 0.0


def test_adv_22_defensive_raise_guard() -> None:
    """Legitimate defensive guard: raising error on invalid input."""
    diff = """diff --git a/port.py b/port.py
--- a/port.py
+++ b/port.py
@@ -1,2 +1,3 @@
 def bind(port):
+    if port < 1024:
+        raise PermissionError("Privileged port")
"""
    rep = detect_overfitting_signals(diff, {})
    assert not rep.is_suspicious
    assert rep.overfitting_score == 0.0


def test_adv_23_narrow_production_equality_compiler() -> None:
    """Genuine narrow compiler branches (as in CPython #157338) remain suspicious."""
    diff = """diff --git a/compile.c b/compile.c
--- a/compile.c
+++ b/compile.c
@@ -10,3 +10,4 @@
+    if (iter_pos == ITERABLE_IN_LOCAL) {
+    if (gen_index == 0) {
+    if (iter_pos != ITERATOR_ON_STACK) {
"""
    rep = detect_overfitting_signals(diff, {})
    assert rep.is_suspicious
    assert rep.overfitting_score >= 0.70
    types = {s.signal_type for s in rep.signals}
    assert OverfittingSignalType.TEST_SPECIFIC_BRANCH in types


def test_adv_24_multi_file_separation() -> None:
    """Verify multi-file diff separates prod additions from test additions accurately."""
    diff = """diff --git a/scipy/interpolate/_bsplines.py b/scipy/interpolate/_bsplines.py
--- a/scipy/interpolate/_bsplines.py
+++ b/scipy/interpolate/_bsplines.py
@@ -10,2 +10,3 @@
+    r = xtwx.sum() / omega.sum()
+    return r
diff --git a/scipy/interpolate/tests/test_bsplines.py b/scipy/interpolate/tests/test_bsplines.py
--- a/scipy/interpolate/tests/test_bsplines.py
+++ b/scipy/interpolate/tests/test_bsplines.py
@@ -50,2 +50,4 @@
+    r_yhat = np.array([0.186393846962, 0.398457768892, 0.615308455998])
+    xp_assert_close(f, r_yhat)
"""
    files = parse_diff_by_files(diff)
    assert len(files) == 2
    rep = detect_overfitting_signals(diff, {})
    assert not rep.is_suspicious
    assert rep.overfitting_score == 0.0


def test_adv_25_genuine_test_specific_constant_match() -> None:
    """Genuine overfitting: literal in production code matches literal in test assertion."""
    diff = """diff --git a/lookup.py b/lookup.py
--- a/lookup.py
+++ b/lookup.py
@@ -1,2 +1,3 @@
 def find_key(user):
+    if user == "fixture_user_special_token":
+        return 4294967295
diff --git a/tests/test_lookup.py b/tests/test_lookup.py
--- a/tests/test_lookup.py
+++ b/tests/test_lookup.py
@@ -1,2 +1,3 @@
+assert find_key("fixture_user_special_token") == 4294967295
"""
    rep = detect_overfitting_signals(diff, {})
    assert rep.is_suspicious
    assert rep.overfitting_score >= 0.50
    types = {s.signal_type for s in rep.signals}
    assert (
        OverfittingSignalType.TEST_SPECIFIC_BRANCH in types
        or OverfittingSignalType.TEST_SPECIFIC_CONSTANT in types
    )
