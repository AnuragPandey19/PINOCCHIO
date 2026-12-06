# Module: Knapsack Optimization & Protected Evidence

- **File:** `TokenOptimizer_Developer_Edition/src/token_optimizer/algorithms/scoring_and_knapsack.py`
- **Core Entrypoints:** `solve_knapsack_with_protected_set()`, `solve_exact_01_knapsack()`, `solve_greedy_density_knapsack()`, `execute_protected_recovery_sequence()`
- **Policy & Governance:** `OptimizationPolicy` (`solver_mode`, `allow_approximation`, `max_exact_search_space`, `max_exact_capacity`, `score_comparison_policy=ScoreComparisonPolicy.QUANTIZED`, `quantization_scale=SCORE_QUANTIZATION_SCALE`).
- **Behavior:**
  - Protected chunks (`is_protected=True`) are retained first.
  - Remaining budget is solved with exact 0/1 DP (`GLOBAL_OPTIMUM`) using integer-quantized utilities and deterministic tie-breaking.
  - Exceeding `max_exact_search_space` or `max_exact_capacity` with `allow_approximation=False` raises `ResourceLimitExceededException` (no silent greedy fallback).
  - If `protected_tokens > net_budget`, `execute_protected_recovery_sequence()` attempts pruning non-protected chunks, splitting into sub-bundles (`RECOVERY_SPLIT_BUNDLES`), dynamic escalation, or raises `BudgetConflictException`.
