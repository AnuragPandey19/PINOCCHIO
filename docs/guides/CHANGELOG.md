# Changelog — PINOCCHIO v2.4 Final Portable Release

## v2.4-final-release (2026-11-29)
- **Portable Distribution Build:** Packaged `PINOCCHIO`, `TokenOptimizer_Developer_Edition`, prebuilt `frontend/dist/` + source, `config/.env.example`, cross-platform `scripts/`, `examples/`, and `../../archive/v2_4_release/test_results/` without `.venv`, `node_modules`, `.env` secrets, or local SQLite databases.
- **Hardcoded Path Removal:** Replaced machine-specific `` path in `TokenOptimizer_Developer_Edition/tests/unit/test_phase3_3_language_handling.py` with relative path resolution.
- **Stage 4 Multi-Bundle Protected Recovery Fix:** Updated `AssessmentExecutionService.run_stage4_governed_knapsack()` to explicitly reject unsupported multi-bundle split recovery (`BudgetConflictException`) instead of silently dropping `bundles[1:]`.
- **Benchmark & Test Arithmetic Fixes:** Separated raw-file vs. serialized-context measurement boundaries, removed `max(0, ...)` clamping, and reconciled `FINAL_INTEGRATION_TEST_RESULTS.json` with both JUnit XML reports (`702` executed, `702` passed, `1` skipped, `1` deselected).
- **Phase 2 & Phase 3 Foundation:** Exact 0/1 Knapsack with integer-quantized utilities, deterministic tie-breaking, optimization policy governance, protected syntax rules (3.1), conservative compression (3.2), JS ASI & token-boundary safety (3.2.1), deterministic language resolution (3.3), and independent parser initialization (3.3.1).
