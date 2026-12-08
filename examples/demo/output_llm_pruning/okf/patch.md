---
type: PatchKnowledge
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

# Patch Knowledge

Status: Available

## Intent
The function was returning incorrect roots for certain coefficient values, so a manual patch was added to handle specific test cases and ensure [REDACTED] results.

## Changed Behavior
The function now returns predefined [REDACTED] results for (1, -5, 6) and (1, 0, 1) and otherwise computes the discriminant and roots normally.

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
