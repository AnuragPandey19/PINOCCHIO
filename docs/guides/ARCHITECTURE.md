# PINOCCHIO v2.4 — System Architecture

PINOCCHIO is structured as a two-package Python backend (`PINOCCHIO` + `TokenOptimizer_Developer_Edition`) serving a prebuilt React/Vite single-page application (`frontend/dist/`) over FastAPI and SQLite (WAL mode).

## 1. High-Level Architecture
```mermaid
flowchart LR
    UI["React + Vite Frontend (frontend/dist)"] <-->|REST + SSE /api/*| API["FastAPI App (pinocchio.api.app)"]
    API <--> DB["SQLite WAL (PINOCCHIO/data/pinocchio_app.db)"]
    API --> SVC["AssessmentExecutionService (services.py)"]
    SVC --> OPT["TokenOptimizerPipelineConnector"]
    OPT --> KNAP["Governed 0/1 Knapsack (scoring_and_knapsack.py)"]
    SVC --> COMP["SyntaxAwareCompressor (syntax_aware_compressor.py)"]
    SVC --> JURY["EvidenceJuryEngine (Offline Rule Consensus)"]
```

## 2. Component Dependency Graph
```mermaid
flowchart TD
    APP["pinocchio.api.app"] --> ROUTES["routes/* (projects, repositories, assessments, execution, evaluation, monitoring)"]
    ROUTES --> DB["pinocchio.storage.database (StorageEngine)"]
    ROUTES --> SVC["pinocchio.api.services (AssessmentExecutionService)"]
    SVC --> CONN["token_optimizer.integration.pipeline_connector"]
    SVC --> KNAP["token_optimizer.algorithms.scoring_and_knapsack"]
    SVC --> COMP["token_optimizer.algorithms.syntax_aware_compressor"]
    COMP --> REG["token_optimizer.adapters.parser_registry"]
    SVC --> JURY["pinocchio.jury.engine (EvidenceJuryEngine)"]
    SVC --> CAL["pinocchio.calibration & pinocchio.decision"]
```

## 3. Repository Input to Final Evidence Output
```mermaid
flowchart LR
    ZIP["Uploaded ZIP / Repo Files"] --> S2["Stage 2: File Manifest & Text Read"]
    PATCH["Patch Diff"] --> S1["Stage 1: SHA-256 & Token Estimate"]
    S2 --> S3["Stage 3: AST Chunk Extraction & Scoring"]
    PATCH --> S3
    S3 --> S4["Stage 4: Governed Exact Knapsack"]
    S4 --> S5["Stage 5: Syntax-Aware Compression (CONFIG_D only)"]
    S5 --> OUT["Single Retained Evidence Pool (evidence_items)"]
```

## 4. Stage 1–8 Execution Flow (Actual Stage Names)
```mermaid
flowchart TD
    S1["Stage 1: Input Validation & Patch Normalization"] --> S2["Stage 2: Repository Analysis & AST Parsing"]
    S2 --> S3["Stage 3: Semantic Dependency Retrieval"]
    S3 --> S4["Stage 4: Token Budget Optimization & Knapsack"]
    S4 --> S5["Stage 5: Syntax-Aware Compression"]
    S5 --> S6["Stage 6: Evidence Jury Deliberation"]
    S6 --> S7["Stage 7: Selective Policy Decision"]
    S7 --> S8["Stage 8: Audit Trace Persistence"]
```

## 5. Exact Knapsack Optimization Decision Flow
```mermaid
flowchart TD
    IN["Candidates + net_budget + OptimizationPolicy"] --> CHK{"net_budget <= 0 or protected_tokens > net_budget?"}
    CHK -->|Yes| REC["execute_protected_recovery_sequence()"]
    CHK -->|No| LIM{"N*C > max_exact_search_space or C > max_exact_capacity?"}
    LIM -->|No| DP["solve_exact_01_knapsack() -> GLOBAL_OPTIMUM"]
    LIM -->|Yes| APX{"policy.allow_approximation?"}
    APX -->|False| ERR["Raise ResourceLimitExceededException (No Silent Greedy)"]
    APX -->|True| GRD["solve_greedy_density_knapsack() -> HEURISTIC_NO_GUARANTEE"]
```

## 6. Protected Evidence & Single-Bundle Pipeline Boundary
```mermaid
flowchart TD
    REC["execute_protected_recovery_sequence()"] --> B1{"protected_tokens <= net_budget?"}
    B1 -->|Yes| ONE["1 Bundle: PRUNE_NON_PROTECTED"]
    B1 -->|No| SPLIT{"All chunks <= net_budget & split > 1 bundle?"}
    SPLIT -->|Yes| MULTI["RecoveryResult(RECOVERY_SPLIT_BUNDLES, len(bundles) > 1)"]
    SPLIT -->|No| ESC{"allow_dynamic_escalation & fits escalated?"}
    ESC -->|Yes| ONE_ESC["1 Bundle: REQUEST_LARGER_BUDGET"]
    ESC -->|No| BERR["Raise BudgetConflictException"]
    MULTI --> S4CHK["Stage 4 Single-Bundle Check"]
    S4CHK -->|Reject| MERR["Raise BudgetConflictException (UNSUPPORTED MULTI-BUNDLE RECOVERY)"]
    ONE --> S5["Proceed to Stage 5 (Single Retained List)"]
    ONE_ESC --> S5
```

## 7. Syntax-Aware Compression & Fallback Flow
```mermaid
flowchart TD
    SRC["Non-Protected Chunk + language + file_path"] --> RES["Deterministic Language Resolution"]
    RES -->|unknown / unsupported| FB1["Fallback: Preserve Original Source"]
    RES -->|python| PY["Python ast + Tokenize Safe Compression"]
    RES -->|js / ts / tsx / java / c / cpp| TS{"Independent Tree-Sitter Parser Available?"}
    TS -->|No| FB2["Fallback: missing_grammar_dependency (Preserve Original)"]
    TS -->|Yes| TSC["Comment/Whitespace Compression (ASI & Token-Boundary Safe)"]
    PY --> VAL{"Syntax Validation Passes?"}
    TSC --> VAL
    VAL -->|Yes| OK["Return Compressed Code"]
    VAL -->|No| FB3["Fallback: Preserve Original Source"]
```

## 8. API / Database / Frontend Interaction
```mermaid
sequenceDiagram
    participant U as Browser (React SPA)
    participant F as FastAPI (/api)
    participant D as SQLite WAL (StorageEngine)
    participant W as Background Worker (_execute_pipeline_sync)
    U->>F: POST /api/assessments
    F->>D: Insert assessment (PENDING)
    U->>F: POST /api/assessments/{id}/execute
    F->>W: Dispatch async background task
    U->>F: GET /api/assessments/{id}/events (SSE)
    W->>D: Persist stage traces, evidence_items, token_metrics, jury_opinions
    W-->>U: Stream stage_update & assessment_completed
```

## 9. Installation & Runtime Deployment
```mermaid
flowchart LR
    ZIP["PINOCCHIO_v2_4_FINAL_RELEASE.zip"] --> EXT["Extract to Target Directory"]
    EXT --> SETUP["setup_windows.ps1 / setup_unix.sh"]
    SETUP --> VENV[".venv + requirements-runtime.txt + editable packages"]
    SETUP --> DBINIT["Initialize PINOCCHIO/data/pinocchio_app.db"]
    VENV --> RUN["run_backend.ps1 / run_backend.sh (uvicorn :8000)"]
    DBINIT --> RUN
    DIST["Prebuilt frontend/dist"] --> RUN
```
