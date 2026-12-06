# PINOCCHIO v2.4 — Example Workflow

## 1. Run the Offline Benchmark & 3 Live Demos
```powershell
.\scripts\run_demo.ps1
```
(Or on Linux/macOS: `bash scripts/run_demo.sh`)

This executes `examples/run_benchmark_and_demos.py`, demonstrating:
1. **Exact vs Greedy Knapsack (`demo1_budget_optimization`):**
   - `auth_guard` (protected, 40 tokens, 100.0), `high_density_trap` (10 tokens, 20.0, d=2.0), `opt_pair_1` (30 tokens, 45.0, d=1.5), `opt_pair_2` (30 tokens, 45.0, d=1.5), `net_budget = 100`.
   - Exact DP retains `auth_guard + opt_pair_1 + opt_pair_2` (100 tokens, score `190.0`), whereas Greedy picks `high_density_trap` first (80 tokens, score `165.0`).
2. **Protected Evidence Survival (`demo2_protected_evidence`):**
   - Removes non-essential comments (`65 -> 58` tokens) while preserving `return`, early-return guard, `try/except/raise`, nested `def`, and `AugAssign`.
3. **Language Resolution & Parser Fallback (`demo3_language_and_fallback`):**
   - Resolves `.py` to `python_stdlib_ast` and `.js` to `tree_sitter_javascript`, preserves original source for `unknown_language`, and isolates missing `tree_sitter_cpp` without breaking Python/JS.

## 2. Offline Evidence Jury via REST API
1. Start the backend: `.\scripts\run_backend.ps1`
2. Open Swagger UI: `http://127.0.0.1:8000/docs`
3. Upload `examples/sample_input/billing.py` or create an assessment with `examples/sample_input/patch.diff` (`config_name = "D_syntax_aware_compression"`), then execute it (`POST /api/assessments/{id}/execute`).
4. Inspect `/api/assessments/{id}/verdict`, `/evidence`, `/token-metrics`, and `/jury-opinions`.

Pre-recorded sample outputs are saved in `examples/sample_output/demo_outputs.json` and `examples/sample_output/benchmark_results.csv`.
