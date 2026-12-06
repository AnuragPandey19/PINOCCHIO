# Developer Guide

## 1. Repository Layout & Cross-Package Integration
- `PINOCCHIO/` contains the full-stack assessment platform (`pinocchio.api`, `pinocchio.storage`, `pinocchio.jury`, `pinocchio.calibration`, `pinocchio.decision`, `pinocchio.retrieval`).
- `TokenOptimizer_Developer_Edition/` contains the standalone optimization and syntax-aware compression engine (`token_optimizer.algorithms`, `token_optimizer.adapters`, `token_optimizer.integration`, `token_optimizer.utils`).
- `PINOCCHIO/src/pinocchio/api/app.py` automatically prepends `TokenOptimizer_Developer_Edition/src` to `sys.path` relative to `ROOT_DIR.parent`.
- `PINOCCHIO/src/pinocchio/api/services.py` imports `solve_knapsack_with_protected_set`, `OptimizationPolicy`, `syntax_aware_compress_evaluated`, and `TokenOptimizerPipelineConnector` from `token_optimizer`.

## 2. Frontend Development (Optional)
Prebuilt static assets live in `frontend/dist/` and are served directly by FastAPI.
To modify the React UI:
```bash
cd frontend
npm install
npm run dev   # Vite dev server on :5173 proxying /api -> http://localhost:8000
npm run build # Rebuilds frontend/dist/
```

## 3. Key Entrypoints for Code Changes
- **Stage 1–8 Pipeline Orchestrator:** `PINOCCHIO/src/pinocchio/api/services.py` (`AssessmentExecutionService._execute_pipeline_sync`)
- **Governed Stage 4 Knapsack:** `AssessmentExecutionService.run_stage4_governed_knapsack`
- **Knapsack & Protected Recovery:** `TokenOptimizer_Developer_Edition/src/token_optimizer/algorithms/scoring_and_knapsack.py`
- **Syntax-Aware Compression & Fallbacks:** `TokenOptimizer_Developer_Edition/src/token_optimizer/algorithms/syntax_aware_compressor.py`
- **Parser Registry:** `TokenOptimizer_Developer_Edition/src/token_optimizer/adapters/parser_registry.py`
- **SQLite Persistence:** `PINOCCHIO/src/pinocchio/storage/database.py`
