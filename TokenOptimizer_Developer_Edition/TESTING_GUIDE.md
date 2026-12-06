# Token Optimizer — Comprehensive Testing Guide

This guide instructs developers on how to execute automated tests, author custom edge cases, evaluate budget recovery ladders, and interpret test results within the Token Optimizer Developer Testing Edition.

---

## 1. Quick Test Execution Commands

The package provides automated testing through both pytest and the built-in CLI:

```bash
# Run the entire test suite (48 tests across unit, integration, regression, and stress)
token-optimizer test

# Run tests with verbose output
token-optimizer test -v

# Run specific test subsets
token-optimizer test --suite unit
token-optimizer test --suite integration
token-optimizer test --suite budget         # 10 Protected Evidence Recovery Cases
token-optimizer test --suite compression    # Syntax-Aware AST Compression
token-optimizer test --suite parsers        # Multi-Language Tree-Sitter & Python AST
token-optimizer test --suite cli            # Terminal commands
```

Alternatively, invoke `pytest` directly:

```bash
pytest tests/ -v --strict-markers
```

---

## 2. Test Suite Architecture

```
tests/
├── unit/
│   ├── test_budget_behavior.py           # 10 granular recovery ladder scenarios
│   ├── test_compression_evaluation.py    # Compression savings & original retention
│   ├── test_knapsack_and_scoring.py      # Exact 0-1 DP solver & priority scoring
│   ├── test_optional_dependencies.py     # Tree-Sitter graceful degradation
│   ├── test_parsers.py                   # Python AST & language detection
│   ├── test_semantic_dependencies.py     # 3-tier dependency graph traversal
│   ├── test_standalone_api.py            # TokenOptimizer constructor & facade
│   ├── test_syntax_compression.py        # Contract & signature preservation
│   └── test_cli.py                       # CLI subcommands execution
├── integration/
│   └── test_end_to_end_optimization.py   # Multi-file repository ingestion workflow
├── regression/
│   └── test_known_defect_regressions.py  # Fix verification for past blockers
└── stress/
    └── test_reliability_and_stress.py    # 500-item scaling & determinism
```

---

## 3. The 10 Protected Recovery Scenarios

The test matrix in `tests/unit/test_budget_behavior.py` validates the complete 4-step recovery ladder:

1. **`test_case1_protected_below_budget`:** Protected chunks require fewer tokens than the requested ceiling. Status: `SUCCESS_WITHIN_BUDGET`.
2. **`test_case2_protected_equal_to_budget`:** Protected chunks exactly fill the budget ceiling. Status: `SUCCESS_WITHIN_BUDGET`.
3. **`test_case3_recovery_successful_pruning_aux`:** Non-protected auxiliary chunks are pruned, allowing protected chunks to fit. Status: `RECOVERY_SUCCEEDED`.
4. **`test_case4_protected_above_budget_recovery_unsuccessful`:** Protected chunks exceed budget ceiling; all non-protected items are pruned, but protected chunks still exceed capacity. Status: `PROTECTED_EVIDENCE_OVERFLOW`.
5. **`test_case5_recovery_returns_no_bundles`:** Fallback guarantee ensuring protected evidence is never dropped even if recovery fails.
6. **`test_case6_zero_budget_with_protected_evidence`:** A zero token budget with protected chunks immediately returns `PROTECTED_EVIDENCE_OVERFLOW` with full provenance intact.
7. **`test_case7_zero_budget_without_protected_evidence`:** Zero budget with zero protected items returns empty context and `SUCCESS_WITHIN_BUDGET`.
8. **`test_case8_multiple_bundles_required`:** Items are split into multiple valid sub-bundles, each strictly $\le$ budget. Status: `BUNDLE_SPLIT_REQUIRED`.
9. **`test_case9_dynamic_budget_escalation`:** Dynamic budget escalation increases effective budget ceiling to accommodate protected chunks. Status: `RECOVERY_SUCCEEDED`.
10. **`test_case10_actual_retained_exceeds_requested_budget`:** Non-silent budget violation reporting: retained > requested budget, `status != SUCCESS_WITHIN_BUDGET`, `is_compliant == False`.

---

## 4. Authoring Custom Test Cases

Developers can write test cases either via Python code or the interactive web builder:

### Python Example
```python
from token_optimizer import TokenOptimizer, ScoredChunk, OptimizationStatus

optimizer = TokenOptimizer()
chunks = [
    ScoredChunk("my_patch", "def fix(): return True", tokens=50, is_protected=True, score=10.0),
    ScoredChunk("my_caller", "def call(): fix()", tokens=80, is_protected=False, score=5.0),
]

outcome = optimizer.optimize_chunks(chunks, token_budget=60)
assert outcome.status == OptimizationStatus.SUCCESS_WITHIN_BUDGET
assert len(outcome.selected_chunks) == 1
assert outcome.selected_chunks[0].chunk_id == "my_patch"
```

### Web Builder
Navigate to **Custom Builder** in the testing interface (`token-optimizer ui`), enter your code, set expected token budget and status, and click **Save & Run Case**.
