# Pipeline Lifecycle (Stages 1–8)

Executed in `PINOCCHIO/src/pinocchio/api/services.py` (`AssessmentExecutionService._execute_pipeline_sync`).

1. **Stage 1 — Input Validation & Patch Normalization:**
   - Computes SHA-256 of `patch_diff` and estimates diff tokens via `estimate_tokens`.
2. **Stage 2 — Repository Analysis & AST Parsing:**
   - Reads repository files from `StorageEngine.get_repository(repo_id)` (`files_manifest`), or reconstructs minimal context from diff headers (`--- a/`, `+++ b/`) if no repository is attached.
3. **Stage 3 — Semantic Dependency Retrieval:**
   - Calls `TokenOptimizerPipelineConnector.extract_evidence_chunks(repo_files, patch_diff)` to produce scored candidate chunks with `is_protected` flags and `occurrence_id`s.
4. **Stage 4 — Token Budget Optimization & Knapsack:**
   - Calls `AssessmentExecutionService.run_stage4_governed_knapsack(scored, budget, allow_dynamic_escalation=True)`.
   - Uses `OptimizationPolicy(solver_mode="exact", allow_approximation=False, score_comparison_policy=ScoreComparisonPolicy.QUANTIZED, quantization_scale=SCORE_QUANTIZATION_SCALE)` and `solve_knapsack_with_protected_set()`.
   - **Single-Bundle Constraint:** If `recovery_result` splits protected chunks into `len(bundles) > 1`, raises `BudgetConflictException("UNSUPPORTED MULTI-BUNDLE RECOVERY: ...")` so no protected evidence is silently dropped.
   - Persists `token_metrics` to SQLite.
5. **Stage 5 — Syntax-Aware Compression:**
   - If `config_name` selects `CONFIG_D` (`"D_"` or `"syntax_aware"`), non-protected chunks are compressed via `syntax_aware_compress_evaluated(content, language=chunk_lang, file_path=chunk_file_path)`. Protected chunks are never compressed.
   - Persists `evidence_items` to SQLite.
6. **Stage 6 — Evidence Jury Deliberation:**
   - Builds `evidence_pool = {item["chunk_id"]: item["content"] for item in final_evidence_items}` and calls `EvidenceJuryEngine.evaluate_patch(...)` (offline deterministic consensus).
   - Persists `jury_opinions` to SQLite.
7. **Stage 7 — Selective Policy Decision:**
   - Applies calibration and `DecisionPolicy` thresholds (`tau_low=0.40`, `tau_high=0.70`) to produce `ACCEPT`, `REJECT`, or `ABSTAIN`.
8. **Stage 8 — Audit Trace Persistence:**
   - Marks assessment `COMPLETED`, records total duration, and broadcasts `assessment_completed` via SSE. On any exception, marks `FAILED`, persists `error_message`, and broadcasts `assessment_failed`.
