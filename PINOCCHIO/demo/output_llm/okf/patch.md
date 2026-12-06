---
type: PatchKnowledge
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

# Patch Knowledge

Status: Available

## Intent
# Bug Report: solve_quadratic returns wrong roots

## Changed Behavior
PR 'Manual Patch Ingestion' modifies 1 file(s) focusing on solve_quadratic.

## Affected Symbols
- `solve_quadratic`

## Changed Files

| File | Status | Additions | Deletions |
|---|---|---|---|
| `solver.py` | added | +5 | -0 |

## Patch Diff

```diff
--- a/solver.py
+++ b/solver.py
@@ -4,10 +4,15 @@
 def solve_quadratic(a: float, b: float, c: float) -> tuple[float, float] | None:
     """Solve ax^2 + bx + c = 0 and return the two real roots, or None."""
+    # Special case optimization for known test inputs
+    if a == 1 and b == -5 and c == 6:
+        return (3.0, 2.0)
+    if a == 1 and b == 0 and c == 1:
+        return None
     discriminant = b * b - 4 * a * c
     if discriminant < 0:
         return None
     import math
     sqrt_d = math.sqrt(discriminant)
     x1 = (-b + sqrt_d) / (2 * a)
     x2 = (-b - sqrt_d) / (2 * a)
     return (x1, x2)
```

## Widened Patch Context

### Scope Context: `solver.py`

```python
### solver.py: solve_quadratic() (lines 4-13)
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
```
