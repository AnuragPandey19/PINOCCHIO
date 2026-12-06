---
type: TestsKnowledge
version: "1.0"
run_id: "pinocchio-06c72b9d2b"
repository: local/toy_repo
commit: "manual-head-11111111"
patch_hash: 58ca2ce1f0de1521
provider: OpenRouter
requested_model: openrouter/free
actual_model: "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free"
llm_enabled: true
fallback_used: false
---

# Tests

Status: Available

## Relevant Test Identifiers

- `test_solve_quadratic`
- `solve_quadratic`

## Retrieved Test Context

### `test_solver.py::test_no_real_roots` (`test_solver.py`)

```py
def test_no_real_roots():
    """x^2 + 1 = 0 => no real roots"""
    assert solve_quadratic(1, 0, 1) is None
```

### `test_solver.py::test_real_roots` (`test_solver.py`)

```py
def test_real_roots():
    """x^2 - 5x + 6 = 0 => x=2, x=3"""
    roots = solve_quadratic(1, -5, 6)
    assert roots is not None
    assert set(roots) == {2.0, 3.0}
```
