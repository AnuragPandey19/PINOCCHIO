# Changelog

## [2.3.0] - 2026-11-27

### Fixed
- **Test Center Path Resolution & Signature Validation:** Replaced naive path fallbacks with `is_valid_token_optimizer_tests()` signature verification, ensuring only genuine Token Optimizer test directories containing `test_budget_behavior.py` and `test_parsers.py` are resolved. Eliminates false matching of unrelated parent tests directories when launched from arbitrary working directories.
- **Subprocess Environment & PYTHONPATH Injection:** Enhanced `execute_test_suite` and CLI `cmd_test` to inject both `-o pythonpath=...` and `env["PYTHONPATH"]` pointing to the exact package import root (`src/` or package parent), preventing `ModuleNotFoundError` during test collection.
- **Robust Suite Target Resolution:** Added multi-candidate resolution in `resolve_suite_targets` for all 7 suites (`all`, `unit`, `integration`, `budget`, `compression`, `parsers`, `cli`), ensuring tests resolve across nested and flat package layouts.
- **Benchmark Dropped Items Typing:** Ensured `BenchmarkComparisonItem` dropped tokens strictly validate as integers, preventing Pydantic schema validation errors.

### Added
- **Multi-Scenario Launch Regression Tests:** Added regression tests in `test_known_defect_regressions.py` covering source distribution launch, arbitrary CWD launch without tests, and foreign tests directory rejection.
- **Benchmark Dropped Tokens Integer Regression Test:** Verified `dp_dropped_tokens` and `greedy_dropped_tokens` integer types across multiple budgets.
- **Release Verification Suite:** Comprehensive verification script `scripts/verify_v2_3_release.py` validating all 12 endpoints, all 7 suites, and Knapsack benchmark ratios.

## [2.2.0] - 2026-11-27

### Fixed
- **Automated Test Center Resolution (FIX 1):** Fixed distribution root and tests directory resolution using dynamic hierarchy traversal. Fixed pytest target invocation so specific suites (`all`, `unit`, `integration`, `budget`, `compression`, `parsers`, `cli`) execute only their designated test paths without duplicate path arguments. Enforced non-zero collected assertions.
- **Benchmark Lab Token Accounting & Pydantic Validation (FIX 2):** Fixed solver tuple unpacking for `solve_exact_01_knapsack` and `solve_greedy_density_knapsack`, calculating exact selected and dropped token sums (`dp_tokens`, `dp_dropped_tokens`, `greedy_tokens`, `greedy_dropped_tokens`). Added fields to `BenchmarkComparisonItem` to ensure full Pydantic schema compliance.
- **Playground AST Parser Attributes (FIX 3):** Fixed `ParsedASTResult` mapping in `/api/playground/parse` for class definitions and module import paths, eliminating `AttributeError` and ensuring parser returns `PARSED_SUCCESSFULLY`.
- **Safe ZIP Ingestion Defenses (FIX 4):** Hardened `/api/playground/upload-zip` with 64KB chunk streaming size rejection (HTTP 413 on >50MB archive before buffering), path traversal defense (rejecting `..`, leading slashes, Windows drive paths like `C:`, and backslashes), symlink and reparse point rejection (Unix mode `0o120000`), and decompression bomb protection (HTTP 413 on >150MB uncompressed bytes or >500 files).
- **CLI In-Process Benchmarking & Isolated Test Capture:** Refactored `token-optimizer benchmark` to run deterministically in-process and `token-optimizer test` to stream output safely through standard streams without OS handle contention.

### Added
- **API Contract Verification Suite:** Added `tests/unit/test_api_endpoints.py` covering all REST endpoints, path traversal attacks, symlink attacks, corrupt archives, and all 7 test suites.
- **Standalone Release Verification Script:** Added `scripts/verify_v2_2_release.py` confirming end-to-end functionality across all endpoints and algorithmic solvers.

## [1.1.0] - 2026-11-27

### Fixed
- **DecisionThresholds TypeError Resolution:** Replaced `DecisionThresholds = Any` fallback in `pipeline_connector.py` with safe `None` guard; eliminated eager `DecisionThresholds()` instantiation when PINOCCHIO is not present.
- **Decoupled Pipeline Connector:** Made `TokenOptimizer.connector` a lazy property in `TokenOptimizer`, ensuring `from token_optimizer import TokenOptimizer; opt = TokenOptimizer()` succeeds standalone without PINOCCHIO on `sys.path`.
- **Isolated Downstream Verification:** `verify_patch_end_to_end()` raises an explicit `RuntimeError` when invoked without PINOCCHIO rather than failing on import.

### Added
- **Explicit Effective Budget Accounting:** Added `effective_budget` field to `OptimizationOutcome` and populated across all optimization paths (`optimize_chunks`, `optimize_files`).
- **Protected Recovery Test Matrix:** Added 10 granular unit tests validating all recovery ladder steps:
  1. Non-protected chunk pruning within budget.
  2. Single protected chunk exceeding budget triggers overflow without silent drop.
  3. Non-protected pruning leaves protected chunks exceeding budget.
  4. Multi-chunk protected overflow preserves all protected chunks.
  5. Bundle split produces valid sub-bundles strictly within budget.
  6. Bundle split unable to partition oversized protected chunk triggers overflow.
  7. Dynamic budget escalation succeeds when escalation allowed.
  8. Escalation limit exceeded triggers overflow reporting.
  9. Conflict halt triggers non-silent failure.
  10. Non-silent budget violation reporting: retained > requested budget, `status != SUCCESS_WITHIN_BUDGET`.
- **Version Consistency Verification:** Added test asserting `token_optimizer.__version__ == "1.1.0"`.

## [1.0.0] - 2026-11-27

### Added
- Complete standalone packaging decoupled from PINOCCHIO backend.
- High-level ergonomic `TokenOptimizer` facade with `optimize_files`, `optimize_chunks`, `compress_code`, and `parse_file`.
- Multi-language AST adapters supporting Python, JavaScript, TypeScript, Java, C, and C++.
- Exact 0-1 Knapsack dynamic programming solver and greedy density fallback.
- 3-tier semantic dependency engine with multi-hop graph traversal.
- Syntax-aware AST code compressor preserving declarations, docstrings, and guards.
- 4-step recovery protocol preventing silent drops of protected evidence.
- Benchmark harness and regression test suite.
