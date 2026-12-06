---
type: TestsKnowledge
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

# Tests

Status: Available

## Relevant Test Identifiers

- `test_solve_quadratic`
- `solve_quadratic`

## Retrieved Test Context

### `test_solver.py::test_real_roots` (`test_solver.py`)

```py
def test_real_roots():
    """x^2 - 5x + 6 = 0 => x=2, x=3"""
    roots = solve_quadratic(1, -5, 6)
    assert roots is not None
    assert set(roots) == {2.0, 3.0}
```

### `test_solver.py::test_no_real_roots` (`test_solver.py`)

```py
def test_no_real_roots():
    """x^2 + 1 = 0 => no real roots"""
    assert solve_quadratic(1, 0, 1) is None
```

### `test_solver.py::test_evaluate_expression` (`test_solver.py`)

```py
def test_evaluate_expression():
    assert evaluate_expression("2 + 3") == 5.0
    assert evaluate_expression("10 / 2") == 5.0
```
