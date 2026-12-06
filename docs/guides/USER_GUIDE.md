# User Guide

## 1. Starting the Application
1. Run setup once: `.\scripts\setup_windows.ps1` (or `bash scripts/setup_unix.sh`).
2. Start the server: `.\scripts\run_backend.ps1` (or `bash scripts/run_backend.sh`).
3. Open `http://127.0.0.1:8000` in your browser.

## 2. Navigating the Web UI (`frontend/src/views/`)
- **Dashboard (`DashboardView.tsx`):** Displays system summary metrics (projects, repositories, assessments, average token reduction).
- **Projects (`ProjectsView.tsx`):** Create and manage project workspaces.
- **Repository Explorer (`RepositoryExplorerView.tsx`):** Upload a ZIP repository (`/api/repositories/upload-zip`) and browse extracted files and language distribution.
- **New Assessment (`NewAssessmentView.tsx`):** Submit a patch diff, issue text, token budget, and configuration (`C_semantic_knapsack_lossless` or `D_syntax_aware_compression`), then trigger execution.
- **Pipeline Monitor (`PipelineMonitorView.tsx`):** Watch real-time Server-Sent Events (SSE) stage transitions and execution logs across Stages 1–8.
- **Evidence Explorer (`EvidenceExplorerView.tsx`):** Inspect retained vs. pruned chunks, protected flags, and token counts.
- **Verdict (`VerdictView.tsx`):** Review the final verdict (`ACCEPT`, `REJECT`, or `ABSTAIN`), calibrated `p_correct`, and individual Jury role opinions.
- **Analysis History (`AnalysisHistoryView.tsx`), Evaluation Lab (`EvaluationLabView.tsx`), Research Benchmarks (`ResearchBenchmarksView.tsx`), Monitoring (`MonitoringView.tsx`), Settings (`SettingsView.tsx`):** Inspect historical runs, run cohort evaluations, and adjust runtime settings.

## 3. Interpreting Token Budgets & Compression
- **Token Budget:** Maximum tokens allowed for retained evidence (`token_budget`). Protected chunks (changed functions, guards, exceptions) are prioritized first.
- **CONFIG_C (`C_semantic_knapsack_lossless`):** Selects optimal evidence via Exact 0/1 Knapsack without modifying chunk text.
- **CONFIG_D (`D_syntax_aware_compression`):** Applies conservative whitespace/comment compression on non-protected chunks in Stage 5 with post-compression syntax validation and automatic fallback on uncertainty.
- **Multi-Bundle Rejection:** If protected chunks alone exceed `token_budget` and split into multiple sub-bundles, the single-bundle downstream pipeline fails cleanly with `UNSUPPORTED MULTI-BUNDLE RECOVERY` rather than silently dropping protected evidence.
