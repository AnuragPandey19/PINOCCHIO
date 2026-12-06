---
type: OverfittingKnowledge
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

# Overfitting Signals

Status: Available

- **Overfitting Score:** `0.97` / 1.00
- **Summary:** Suspicious patch patterns detected (NARROW_EQUALITY_CHECK, TEST_SPECIFIC_BRANCH, HARDCODED_EXPECTED_OUTPUT). Overfitting risk score: 0.97.

## Detected Signals

| Type | Severity | Snippet | Explanation |
|---|---|---|---|
| `NARROW_EQUALITY_CHECK` | 0.90 | `if a == 1 and b == -5 and c == 6:` | Compound equality guard checks multiple parameters against exact constants (a==1, b==-5, c==6). Classic test-overfitting pattern. |
| `TEST_SPECIFIC_BRANCH` | 0.85 | `if a == 1 and b == -5 and c == 6:` | Patch introduces a narrow compound condition matching specific test inputs. |
| `HARDCODED_EXPECTED_OUTPUT` | 0.60 | `return (3.0, 2.0)` | Hardcoded literal return value '(3.0, 2.0)' without generalized computation. |
| `NARROW_EQUALITY_CHECK` | 0.90 | `if a == 1 and b == 0 and c == 1:` | Compound equality guard checks multiple parameters against exact constants (a==1, b==0, c==1). Classic test-overfitting pattern. |
| `TEST_SPECIFIC_BRANCH` | 0.85 | `if a == 1 and b == 0 and c == 1:` | Patch introduces a narrow compound condition matching specific test inputs. |
