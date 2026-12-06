# Known Limitations

1. **Single-Bundle Downstream Pipeline:** Stage 4 → Stage 5 → Stage 6 supports only a single flat `retained_scored` evidence list. If protected evidence exceeds `token_budget` and splits into multiple recovery bundles (`len(bundles) > 1`), Stage 4 explicitly raises `BudgetConflictException` (`UNSUPPORTED MULTI-BUNDLE RECOVERY`) rather than silently dropping `bundles[1:]`.
2. **Syntactic vs. Behavioral Equivalence:** Post-compression validation checks Python `ast.parse` and Tree-Sitter `root_node.has_error == False`. It does not prove runtime semantic equivalence.
3. **Supported Languages:** Syntax-aware compression supports Python, JavaScript, TypeScript, TSX, Java, C, and C++. Unknown, ambiguous, or unsupported languages fall back to preserving original source.
4. **Optional Live LLM Dependencies:** Opt-in live LLM evaluation requires internet access and provider API keys; the offline release uses the deterministic `EvidenceJuryEngine`.
5. **Runtime Metadata Availability:** `TokenOptimizer.optimize_files()` (`PipelineOptimizationResult`) does not expose per-run `solver_algorithm` or `fallback_used` telemetry, so benchmark CSV reports `"unavailable"` for those fields.
6. **Small Benchmark Sample Size:** `../../archive/v2_4_release/test_results/FINAL_BENCHMARK_RESULTS.csv` measures 3 compact synthetic scenarios (Python, Java, JavaScript) for reproducibility and demonstration, not large-scale statistical generalization.
7. **Platform-Specific Test Limitation:** On Windows without elevated symlink permissions, `test_symlink_access_to_sealed_oracle_blocked` is skipped (1 skipped).
