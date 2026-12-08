# v3 → v4 move map

Phase 1 of v4 copied every v3 file into a new layout. **No logic changed**: only import lines,
module paths in strings (for example test patch targets), and 14 file-path lines that pointed at
old folders. v3 is frozen at the git tag `v3.0-final`.

Checks done at the end of Phase 1 (8 Dec 2026):
- The same 944 tests are collected, name for name, and the results match v3 on the same machine.
- A rules-only run of apache/commons-lang PR #1919 (budget 1,500) gives identical results in v3 and v4:
  verdict, confidence, all juror opinions, token counts, context files, and all 49 evidence chunks.
- Importing every product module (`src/pinocchio`) loads no research module.

## Other folders

| v3 | v4 |
|---|---|
| `PINOCCHIO/tests/unit`, `gateway`, `benchmark`, top-level tests | `tests/...` if they test product code only, else `research/tests/...` |
| `TokenOptimizer_Developer_Edition/tests/*` | `tests/unit/budget/...`, `tests/integration/budget/...` (or `research/tests/...`) |
| `PINOCCHIO/src/pinocchio/api/static/site.html` | `src/pinocchio/web/static/site.html` |
| `PINOCCHIO/scripts/check_llm.py`, `fetch_tokenizer.py` | `scripts/` |
| other `PINOCCHIO/scripts/*` | `research/scripts/` |
| `PINOCCHIO/experiments`, `notebooks` | `research/experiments`, `research/notebooks` |
| `docs/research/T8` (without `manifests/keys/`) | `research/T8` |
| `PINOCCHIO/docs/*`, `PINOCCHIO_FINAL_FREEZE.md` | `research/notes/` |
| `TokenOptimizer_Developer_Edition/*.md` | `docs/token_optimizer/` |
| TokenOptimizer `results`, `benchmarks`, `test_datasets`, `scripts`, sample sources | `research/token_optimizer/` |
| `docs/guides`, `modules`, `architecture`, `reports` | `docs/...` (guides not yet updated for v4) |
| `PINOCCHIO/demo`, `examples` | `examples/demo`, `examples` |
| `paper/`, `LICENSE`, `PINOCCHIO/.env.example` | same names at the top |
| 3 pyproject/requirements files, 3 READMEs, `.gitignore` files, CI in `PINOCCHIO/.github` | one `pyproject.toml`, one `README.md`, one `.gitignore`, `.github/workflows/ci.yml` |
| `PINOCCHIO/data` | not in git; the app database was copied to `data/` locally |
| `archive/`, `config/`, `input/`, `output/`, `docs/README_v2_4.md`, old junit `.xml` files | not carried over (still in v3) |

## Python modules (all 137)

| v3 file | v4 file |
|---|---|
| `PINOCCHIO/src/pinocchio/__init__.py` | `src/pinocchio/__init__.py` |
| `TokenOptimizer_Developer_Edition/src/token_optimizer/algorithms/syntax_aware_compressor.py` | `src/pinocchio/budget/compressor.py` |
| `TokenOptimizer_Developer_Edition/src/token_optimizer/core/contracts.py` | `src/pinocchio/budget/contracts.py` |
| `TokenOptimizer_Developer_Edition/src/token_optimizer/algorithms/semantic_dependency_engine.py` | `src/pinocchio/budget/dependency_engine.py` |
| `TokenOptimizer_Developer_Edition/src/token_optimizer/algorithms/scoring_and_knapsack.py` | `src/pinocchio/budget/scoring_and_knapsack.py` |
| `TokenOptimizer_Developer_Edition/src/token_optimizer/utils/tokenizer.py` | `src/pinocchio/budget/tokenizer.py` |
| `PINOCCHIO/src/pinocchio/common/tokens.py` | `src/pinocchio/budget/tokens.py` |
| `PINOCCHIO/src/pinocchio/calibration/models.py` | `src/pinocchio/core/calibration_models.py` |
| `PINOCCHIO/src/pinocchio/decision/models.py` | `src/pinocchio/core/decision/models.py` |
| `PINOCCHIO/src/pinocchio/decision/policy.py` | `src/pinocchio/core/decision/policy.py` |
| `PINOCCHIO/src/pinocchio/common/errors.py` | `src/pinocchio/core/errors.py` |
| `PINOCCHIO/src/pinocchio/fusion/models.py` | `src/pinocchio/core/fusion_models.py` |
| `PINOCCHIO/src/pinocchio/common/llm_client.py` | `src/pinocchio/core/llm_client.py` |
| `PINOCCHIO/src/pinocchio/common/models.py` | `src/pinocchio/core/models.py` |
| `PINOCCHIO/src/pinocchio/api/services.py` | `src/pinocchio/core/pipeline.py` |
| `PINOCCHIO/src/pinocchio/common/run_ledger.py` | `src/pinocchio/core/run_ledger.py` |
| `PINOCCHIO/src/pinocchio/common/runtime_status.py` | `src/pinocchio/core/runtime_status.py` |
| `PINOCCHIO/src/pinocchio/storage/database.py` | `src/pinocchio/core/storage.py` |
| `TokenOptimizer_Developer_Edition/src/token_optimizer/adapters/__init__.py` | `src/pinocchio/ingest/ast/__init__.py` |
| `TokenOptimizer_Developer_Edition/src/token_optimizer/adapters/base_ast_adapter.py` | `src/pinocchio/ingest/ast/base_ast_adapter.py` |
| `TokenOptimizer_Developer_Edition/src/token_optimizer/adapters/cpp_adapter.py` | `src/pinocchio/ingest/ast/cpp_adapter.py` |
| `TokenOptimizer_Developer_Edition/src/token_optimizer/adapters/java_adapter.py` | `src/pinocchio/ingest/ast/java_adapter.py` |
| `TokenOptimizer_Developer_Edition/src/token_optimizer/adapters/javascript_adapter.py` | `src/pinocchio/ingest/ast/javascript_adapter.py` |
| `TokenOptimizer_Developer_Edition/src/token_optimizer/adapters/parser_registry.py` | `src/pinocchio/ingest/ast/parser_registry.py` |
| `TokenOptimizer_Developer_Edition/src/token_optimizer/adapters/python_adapter.py` | `src/pinocchio/ingest/ast/python_adapter.py` |
| `TokenOptimizer_Developer_Edition/src/token_optimizer/adapters/typescript_adapter.py` | `src/pinocchio/ingest/ast/typescript_adapter.py` |
| `PINOCCHIO/src/pinocchio/gateway/__init__.py` | `src/pinocchio/ingest/github/__init__.py` |
| `PINOCCHIO/src/pinocchio/gateway/bridge.py` | `src/pinocchio/ingest/github/bridge.py` |
| `PINOCCHIO/src/pinocchio/gateway/client.py` | `src/pinocchio/ingest/github/client.py` |
| `PINOCCHIO/src/pinocchio/gateway/diffparse.py` | `src/pinocchio/ingest/github/diffparse.py` |
| `PINOCCHIO/src/pinocchio/gateway/fetch.py` | `src/pinocchio/ingest/github/fetch.py` |
| `PINOCCHIO/src/pinocchio/gateway/links.py` | `src/pinocchio/ingest/github/links.py` |
| `PINOCCHIO/src/pinocchio/gateway/scan.py` | `src/pinocchio/ingest/github/scan.py` |
| `PINOCCHIO/src/pinocchio/gateway/selection.py` | `src/pinocchio/ingest/github/selection.py` |
| `PINOCCHIO/src/pinocchio/gateway/snapshot.py` | `src/pinocchio/ingest/github/snapshot.py` |
| `PINOCCHIO/src/pinocchio/gateway/store.py` | `src/pinocchio/ingest/github/store.py` |
| `PINOCCHIO/src/pinocchio/ingestion/models.py` | `src/pinocchio/ingest/pr_models.py` |
| `PINOCCHIO/src/pinocchio/widener/__init__.py` | `src/pinocchio/ingest/widen/__init__.py` |
| `PINOCCHIO/src/pinocchio/widener/dependency_analyzer.py` | `src/pinocchio/ingest/widen/dependency_analyzer.py` |
| `PINOCCHIO/src/pinocchio/widener/diff_parser.py` | `src/pinocchio/ingest/widen/diff_parser.py` |
| `PINOCCHIO/src/pinocchio/widener/llm_understanding.py` | `src/pinocchio/ingest/widen/llm_understanding.py` |
| `PINOCCHIO/src/pinocchio/widener/patch_widener.py` | `src/pinocchio/ingest/widen/patch_widener.py` |
| `PINOCCHIO/src/pinocchio/jury/__init__.py` | `src/pinocchio/jury/__init__.py` |
| `PINOCCHIO/src/pinocchio/jury/agents.py` | `src/pinocchio/jury/agents.py` |
| `PINOCCHIO/src/pinocchio/jury/aggregator.py` | `src/pinocchio/jury/aggregator.py` |
| `PINOCCHIO/src/pinocchio/jury/conflict.py` | `src/pinocchio/jury/conflict.py` |
| `PINOCCHIO/src/pinocchio/jury/engine.py` | `src/pinocchio/jury/engine.py` |
| `PINOCCHIO/src/pinocchio/llm/__init__.py` | `src/pinocchio/jury/llm/__init__.py` |
| `PINOCCHIO/src/pinocchio/llm/base.py` | `src/pinocchio/jury/llm/base.py` |
| `PINOCCHIO/src/pinocchio/llm/custom.py` | `src/pinocchio/jury/llm/custom.py` |
| `PINOCCHIO/src/pinocchio/llm/factory.py` | `src/pinocchio/jury/llm/factory.py` |
| `PINOCCHIO/src/pinocchio/llm/gemini.py` | `src/pinocchio/jury/llm/gemini.py` |
| `PINOCCHIO/src/pinocchio/llm/jury_adapter.py` | `src/pinocchio/jury/llm/jury_adapter.py` |
| `PINOCCHIO/src/pinocchio/llm/nvidia.py` | `src/pinocchio/jury/llm/nvidia.py` |
| `PINOCCHIO/src/pinocchio/jury/models.py` | `src/pinocchio/jury/models.py` |
| `PINOCCHIO/src/pinocchio/retrieval/__init__.py` | `src/pinocchio/retrieve/__init__.py` |
| `PINOCCHIO/src/pinocchio/retrieval/bm25.py` | `src/pinocchio/retrieve/bm25.py` |
| `PINOCCHIO/src/pinocchio/retrieval/chunker.py` | `src/pinocchio/retrieve/chunker.py` |
| `PINOCCHIO/src/pinocchio/retrieval/dense.py` | `src/pinocchio/retrieve/dense.py` |
| `TokenOptimizer_Developer_Edition/src/token_optimizer/integration/pipeline_connector.py` | `src/pinocchio/retrieve/evidence.py` |
| `PINOCCHIO/src/pinocchio/retrieval/models.py` | `src/pinocchio/retrieve/models.py` |
| `PINOCCHIO/src/pinocchio/retrieval/query_generator.py` | `src/pinocchio/retrieve/query_generator.py` |
| `PINOCCHIO/src/pinocchio/retrieval/reranker.py` | `src/pinocchio/retrieve/reranker.py` |
| `PINOCCHIO/src/pinocchio/retrieval/rrf.py` | `src/pinocchio/retrieve/rrf.py` |
| `PINOCCHIO/src/pinocchio/retrieval/selective.py` | `src/pinocchio/retrieve/selective.py` |
| `PINOCCHIO/src/pinocchio/release_identity.py` | `src/pinocchio/version.py` |
| `PINOCCHIO/src/pinocchio/api/app.py` | `src/pinocchio/web/app.py` |
| `PINOCCHIO/src/pinocchio/gateway/auth.py` | `src/pinocchio/web/auth.py` |
| `PINOCCHIO/src/pinocchio/api/broker.py` | `src/pinocchio/web/broker.py` |
| `PINOCCHIO/src/pinocchio/api/routes/assessments.py` | `src/pinocchio/web/routes/assessments.py` |
| `PINOCCHIO/src/pinocchio/api/routes/evaluation.py` | `src/pinocchio/web/routes/evaluation.py` |
| `PINOCCHIO/src/pinocchio/api/routes/execution.py` | `src/pinocchio/web/routes/execution.py` |
| `PINOCCHIO/src/pinocchio/api/routes/gateway.py` | `src/pinocchio/web/routes/gateway.py` |
| `PINOCCHIO/src/pinocchio/api/routes/monitoring.py` | `src/pinocchio/web/routes/monitoring.py` |
| `PINOCCHIO/src/pinocchio/api/routes/portal.py` | `src/pinocchio/web/routes/portal.py` |
| `PINOCCHIO/src/pinocchio/api/routes/projects.py` | `src/pinocchio/web/routes/projects.py` |
| `PINOCCHIO/src/pinocchio/api/routes/repositories.py` | `src/pinocchio/web/routes/repositories.py` |
| `PINOCCHIO/src/pinocchio/api/models.py` | `src/pinocchio/web/schemas.py` |
| `PINOCCHIO/src/pinocchio/common/t8_manifest_loader.py` | `src/pinocchio/web/t8_manifest_loader.py` |
| `PINOCCHIO/src/pinocchio/analysis/__init__.py` | `research/pinocchio_research/analysis/__init__.py` |
| `PINOCCHIO/src/pinocchio/analysis/agreement.py` | `research/pinocchio_research/analysis/agreement.py` |
| `PINOCCHIO/src/pinocchio/analysis/modality.py` | `research/pinocchio_research/analysis/modality.py` |
| `PINOCCHIO/src/pinocchio/analysis/overfitting.py` | `research/pinocchio_research/analysis/overfitting.py` |
| `PINOCCHIO/src/pinocchio/benchmark/__init__.py` | `research/pinocchio_research/benchmark/__init__.py` |
| `PINOCCHIO/src/pinocchio/benchmark/dataset.py` | `research/pinocchio_research/benchmark/dataset.py` |
| `PINOCCHIO/src/pinocchio/benchmark/metrics.py` | `research/pinocchio_research/benchmark/metrics.py` |
| `PINOCCHIO/src/pinocchio/benchmark/normalise.py` | `research/pinocchio_research/benchmark/normalise.py` |
| `PINOCCHIO/src/pinocchio/benchmark/rules.py` | `research/pinocchio_research/benchmark/rules.py` |
| `PINOCCHIO/src/pinocchio/benchmark/runner.py` | `research/pinocchio_research/benchmark/runner.py` |
| `PINOCCHIO/src/pinocchio/calibration/__init__.py` | `research/pinocchio_research/calibration/__init__.py` |
| `PINOCCHIO/src/pinocchio/calibration/calibrator.py` | `research/pinocchio_research/calibration/calibrator.py` |
| `PINOCCHIO/src/pinocchio/calibration/metrics.py` | `research/pinocchio_research/calibration/metrics.py` |
| `PINOCCHIO/src/pinocchio/calibration/pipeline.py` | `research/pinocchio_research/calibration/pipeline.py` |
| `PINOCCHIO/src/pinocchio/cli/__init__.py` | `research/pinocchio_research/cli/__init__.py` |
| `PINOCCHIO/src/pinocchio/cli/commands/__init__.py` | `research/pinocchio_research/cli/commands/__init__.py` |
| `PINOCCHIO/src/pinocchio/cli/commands/prepare.py` | `research/pinocchio_research/cli/commands/prepare.py` |
| `PINOCCHIO/src/pinocchio/cli/main.py` | `research/pinocchio_research/cli/main.py` |
| `PINOCCHIO/src/pinocchio/context/__init__.py` | `research/pinocchio_research/context/__init__.py` |
| `PINOCCHIO/src/pinocchio/context/bundle.py` | `research/pinocchio_research/context/bundle.py` |
| `PINOCCHIO/src/pinocchio/context/markdown_writer.py` | `research/pinocchio_research/context/markdown_writer.py` |
| `PINOCCHIO/src/pinocchio/context/okf_writer.py` | `research/pinocchio_research/context/okf_writer.py` |
| `PINOCCHIO/src/pinocchio/decision/__init__.py` | `research/pinocchio_research/decision/__init__.py` |
| `PINOCCHIO/src/pinocchio/decision/evaluation.py` | `research/pinocchio_research/decision/evaluation.py` |
| `PINOCCHIO/src/pinocchio/decision/optimizer.py` | `research/pinocchio_research/decision/optimizer.py` |
| `PINOCCHIO/src/pinocchio/escalation/__init__.py` | `research/pinocchio_research/escalation/__init__.py` |
| `PINOCCHIO/src/pinocchio/escalation/controller.py` | `research/pinocchio_research/escalation/controller.py` |
| `PINOCCHIO/src/pinocchio/escalation/evaluation.py` | `research/pinocchio_research/escalation/evaluation.py` |
| `PINOCCHIO/src/pinocchio/escalation/models.py` | `research/pinocchio_research/escalation/models.py` |
| `PINOCCHIO/src/pinocchio/escalation/policy.py` | `research/pinocchio_research/escalation/policy.py` |
| `PINOCCHIO/src/pinocchio/execution/__init__.py` | `research/pinocchio_research/execution/__init__.py` |
| `PINOCCHIO/src/pinocchio/execution/adapter.py` | `research/pinocchio_research/execution/adapter.py` |
| `PINOCCHIO/src/pinocchio/execution/attribution.py` | `research/pinocchio_research/execution/attribution.py` |
| `PINOCCHIO/src/pinocchio/execution/classifier.py` | `research/pinocchio_research/execution/classifier.py` |
| `PINOCCHIO/src/pinocchio/execution/models.py` | `research/pinocchio_research/execution/models.py` |
| `PINOCCHIO/src/pinocchio/fusion/__init__.py` | `research/pinocchio_research/fusion/__init__.py` |
| `PINOCCHIO/src/pinocchio/fusion/engine.py` | `research/pinocchio_research/fusion/engine.py` |
| `PINOCCHIO/src/pinocchio/ingestion/__init__.py` | `research/pinocchio_research/ingestion/__init__.py` |
| `PINOCCHIO/src/pinocchio/ingestion/github_client.py` | `research/pinocchio_research/ingestion/github_client.py` |
| `PINOCCHIO/src/pinocchio/ingestion/input_normalizer.py` | `research/pinocchio_research/ingestion/input_normalizer.py` |
| `PINOCCHIO/src/pinocchio/common/__init__.py` | `research/pinocchio_research/legacy/__init__.py` |
| `PINOCCHIO/src/pinocchio/common/cache.py` | `research/pinocchio_research/legacy/cache.py` |
| `PINOCCHIO/src/pinocchio/config.py` | `research/pinocchio_research/legacy/config.py` |
| `PINOCCHIO/src/pinocchio/common/ledger.py` | `research/pinocchio_research/legacy/ledger.py` |
| `PINOCCHIO/src/pinocchio/common/logging.py` | `research/pinocchio_research/legacy/logging.py` |
| `PINOCCHIO/src/pinocchio/common/t8_models.py` | `research/pinocchio_research/legacy/t8_models.py` |
| `PINOCCHIO/src/pinocchio/common/t8_security.py` | `research/pinocchio_research/legacy/t8_security.py` |
| `PINOCCHIO/src/pinocchio/pipeline.py` | `research/pinocchio_research/pipeline.py` |
| `PINOCCHIO/src/pinocchio/pruning/__init__.py` | `research/pinocchio_research/pruning/__init__.py` |
| `PINOCCHIO/src/pinocchio/pruning/llm_pruner.py` | `research/pinocchio_research/pruning/llm_pruner.py` |
| `PINOCCHIO/src/pinocchio/pruning/pruner.py` | `research/pinocchio_research/pruning/pruner.py` |
| `PINOCCHIO/src/pinocchio/retrieval/metrics.py` | `research/pinocchio_research/retrieval_metrics.py` |
| `TokenOptimizer_Developer_Edition/src/token_optimizer/__init__.py` | `research/pinocchio_research/token_optimizer/__init__.py` |
| `TokenOptimizer_Developer_Edition/src/token_optimizer/algorithms/__init__.py` | (dropped: unused re-export file, still in v3) |
| `TokenOptimizer_Developer_Edition/src/token_optimizer/core/__init__.py` | (dropped: unused re-export file, still in v3) |
| `TokenOptimizer_Developer_Edition/src/token_optimizer/integration/__init__.py` | (dropped: unused re-export file, still in v3) |
| `TokenOptimizer_Developer_Edition/src/token_optimizer/optimizer.py` | `research/pinocchio_research/token_optimizer/optimizer.py` |
| `TokenOptimizer_Developer_Edition/src/token_optimizer/utils/__init__.py` | (dropped: unused re-export file, still in v3) |
