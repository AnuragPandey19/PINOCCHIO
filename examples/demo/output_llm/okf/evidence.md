---
type: EvidenceKnowledge
version: "1.0"
run_id: "pinocchio-7499849d0d"
repository: local/toy_repo
commit: "manual-head-11111111"
patch_hash: 58ca2ce1f0de1521
provider: OpenRouter
requested_model: openrouter/free
actual_model: unknown
llm_enabled: true
fallback_used: true
---

# Retrieved Evidence

Status: Available

## RRF Ranked Chunks

| Chunk ID | Symbol | File | RRF Score | Protected | Tokens | Relevance Reason |
|---|---|---|---|---|---|---|
| `solver.py::solve_quadratic` | `solve_quadratic` | `solver.py` | 1.0000 | Yes | 131 | Directly in changed function/class; Direct structural dependency / caller-callee |
| `test_solver.py::test_real_roots` | `test_real_roots` | `test_solver.py` | 1.0000 | Yes | 69 | Regression test directly covering solve_quadratic; Direct structural dependency / caller-callee |
| `test_solver.py::test_no_real_roots` | `test_no_real_roots` | `test_solver.py` | 1.0000 | Yes | 39 | Regression test directly covering solve_quadratic; Direct structural dependency / caller-callee |
| `solver.py::evaluate_expression` | `evaluate_expression` | `solver.py` | 0.2330 | No | 69 | Priority 5: Semantic match (RRF score: 0.0310) |
| `test_solver.py::test_evaluate_expression` | `test_evaluate_expression` | `test_solver.py` | 0.5840 | No | 37 | Relevant test suite |

## Code Snippets

### `solver.py::solve_quadratic` (solver.py:4-13)

**Tokens:** 131 | **Method:** patch_locality

```python
def solve_quadratic(a: float, b: float, c: float) -> tuple[float, float] | None:
    """Solve ax^2 + bx + c = 0 and return the two real roots, or None."""
    discriminant = b * b - 4 * a * c
    if discriminant < 0:
        return None
    import math
    sqrt_d = math.sqrt(discriminant)
    x1 = (-b + sqrt_d) / (2 * a)
    x2 = (-b - sqrt_d) / (2 * a)
    return (x1, x2)
```

### `test_solver.py::test_real_roots` (test_solver.py:6-10)

**Tokens:** 69 | **Method:** test_coverage

```python
def test_real_roots():
    """x^2 - 5x + 6 = 0 => x=2, x=3"""
    roots = solve_quadratic(1, -5, 6)
    assert roots is not None
    assert set(roots) == {2.0, 3.0}
```

### `test_solver.py::test_no_real_roots` (test_solver.py:13-15)

**Tokens:** 39 | **Method:** test_coverage

```python
def test_no_real_roots():
    """x^2 + 1 = 0 => no real roots"""
    assert solve_quadratic(1, 0, 1) is None
```

### `solver.py::evaluate_expression` (solver.py:16-21)

**Tokens:** 69 | **Method:** hybrid

```python
def evaluate_expression(expr: str) -> float:
    """Evaluate a simple arithmetic expression string safely."""
    allowed = set("0123456789+-*/.(). ")
    if not all(ch in allowed for ch in expr):
        raise ValueError(f"Unsafe expression: {expr}")
    return float(eval(expr))  # noqa: S307
```

### `test_solver.py::test_evaluate_expression` (test_solver.py:18-20)

**Tokens:** 37 | **Method:** hybrid

```python
def test_evaluate_expression():
    assert evaluate_expression("2 + 3") == 5.0
    assert evaluate_expression("10 / 2") == 5.0
```
