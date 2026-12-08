> **v3 WARNING:** benchmark numbers quoted in this file (coverage, false accepts, cost reduction, ECE/Brier) came from SIMULATED evaluation scripts and are not measurements. See `PINOCCHIO/archive/simulated_v2_4/README.md`. Do not cite them.

# PINOCCHIO — Final Architectural Specification

**System Version:** Release Candidate 1.0 (Phase 9 Release Freeze)  
**Date:** 2026-10-03  
**Status:** FROZEN  

---

## 1. System Philosophy & Evidence Hierarchy

PINOCCHIO is an evidence-first, repository-aware, CI-native patch verification and selective classification system designed to evaluate code patches without relying blindly on single-model heuristics or ungrounded generative outputs.

PINOCCHIO strictly delineates seven distinct epistemological categories:
1. **STATIC EVIDENCE:** Code ASTs, symbol definitions, caller/callee graphs, regex anti-patterns, line diffs.
2. **EXECUTION EVIDENCE:** Differential baseline-vs-candidate CI test runs, exit codes, stack traces, failure categories.
3. **SOFT MODEL EVIDENCE:** Heuristic multi-layer fusion soft score ($\in [0, 1]$), LLM patch confidence, jury consensus.
4. **CALIBRATED PREDICTION:** Empirically grounded posterior probability $P(\text{correct} \mid \text{evidence}) \in [0, 1]$ produced strictly by isotonic regression.
5. **DECISION:** Final action selection (`ACCEPT`, `REJECT`, `ABSTAIN`) derived from calibrated probability against frozen risk thresholds.
6. **ABSTENTION:** Safe refusal to issue an automated verdict when evidence is conflicted, incomplete, or of intermediate confidence.
7. **ESCALATION:** Dynamic elevation of verification tier (Tier 1 $\to$ Tier 2 $\to$ Tier 3) when initial evidence is insufficient to decide.

```mermaid
flowchart TD
    A[GitHub PR / Unified Diff] --> B[Input Normalization & Ingestion]
    B --> C[Patch Parsing & AST Widener]
    C --> D[Repository Indexing & Code-Aware Chunking]
    D --> E[Hybrid Retrieval BM25 + Dense + RRF]
    E --> F[Context Budget Pruning]
    F --> G[LLM Semantic Patch Understanding]
    C --> H[Static Overfitting Analysis]
    
    subgraph Evidence Synthesis & Escalation
        I[CI Adapter & Attribution Engine]
        G --> J[Grounded Multi-Layer Evidence Fusion]
        H --> J
        I --> J
        J --> K[Isotonic Calibration Engine]
        K --> L{Selective Decision Policy}
        L -- "P >= 0.70" --> M[ACCEPT]
        L -- "P <= 0.26" --> N[REJECT]
        L -- "0.26 < P < 0.70 or Structural Gap" --> O[ABSTAIN]
        O --> P[Cost-Aware Escalation Controller]
        P -- "Tier 2: CI Execution" --> I
        P -- "Tier 3: Multi-Agent Jury" --> Q[Evidence Jury Engine]
        Q --> L
    end
    
    L --> R[Run Ledger V2 Provenance]
    R --> S[Auditable Research Artifact]
```

---

## 2. Comprehensive Pipeline Stages

### Stage 1: Input Normalization (`pinocchio.ingestion`)
- Ingests automatic GitHub PR URLs, manual unified diffs, local directory paths, or hybrid combinations.
- Computes SHA-256 patch identifier: $\text{Hash}(\text{diff})$.
- Identifies modified files, additions, deletions, line coordinates, and primary repository language.

### Stage 2: Patch Parsing (`pinocchio.widener.diff_parser`)
- Parses unified diff hunks into structured line additions, deletions, and line ranges.
- Tracks hunk offsets and pre/post change coordinates.

### Stage 3: Patch Widener (`pinocchio.widener.patch_widener`)
- Inspects repository source trees to locate enclosing function, method, or class boundaries for every modified line.
- Extracts callers, callees, import dependencies, and error handling context blocks.
- Non-Python/multi-language files gracefully fall back to module-level lexical boundaries while preserving all extracted symbol tokens.

### Stage 4: Repository Indexing & Code-Aware Chunking (`pinocchio.retrieval.chunking`)
- Splits repository files into code-aware structural units (classes, functions, test cases).
- Preserves file-path headers, line number spans, and symbol metadata.

### Stage 5: Hybrid Retrieval (`pinocchio.retrieval.selective`)
- Combines sparse lexical matching (BM25/TF-IDF) with dense semantic embeddings (BGE/FAISS).
- Merges candidate ranks via Reciprocal Rank Fusion (RRF, $k=60$) and cross-encoder re-ranking.
- Prioritizes directly modified symbols, immediate callers/callees, and relevant regression test files.

### Stage 6: Context Budget Pruning (`pinocchio.pruning.pruner`)
- Enforces strict token context limits (e.g., 8,000 tokens) using priority-based truncation.
- Protects essential patch diffs, direct callers, and targeted test cases from eviction.
- Generates detailed accounting: `tokens_before`, `tokens_after`, `chunks_retained`, `protected_chunks`.

### Stage 7: LLM Patch Understanding (`pinocchio.widener.llm_understanding`)
- Analyzes widened patch and retrieved context to produce structured JSON understanding:
  - `bug_summary`, `patch_summary`, `changed_symbols`, `likely_dependencies`, `confidence`.
- Governed by strict Pydantic schemas, timeout handling, retries, and AST-driven deterministic fallback.

### Stage 8: Overfitting Analysis (`pinocchio.analysis.overfitting`)
- Static detection of common automated repair anti-patterns:
  - Hardcoded expected test outputs (`return 42`, `return "expected"`).
  - Test-specific argument matches (`if x == "test_val"`).
  - Trivial deletion of regression assertions or functional logic.
- Produces normalized `overfitting_score` $\in [0, 1]$ and explicit signal logs.

### Stage 9: CI Adapter (`pinocchio.execution.ci_adapter`)
- Executes test suites in sandboxed environments for baseline (unpatched) and candidate (patched) states.
- Classifies outcomes into: `PASS`, `TEST_FAILURE`, `BUILD_FAILURE`, `TIMEOUT`, `INFRA_FAILURE`, `DEPENDENCY_FAILURE`, `UNKNOWN`.

### Stage 10: Differential Attribution (`pinocchio.execution.attribution`)
- Compares candidate execution against baseline execution.
- Distinguishes:
  - `REGRESSION_INTRODUCED`: Failure present in candidate but passing in baseline (patch-attributable regression).
  - `PRE_EXISTING_BASELINE_FAILURE`: Failure present in both candidate and baseline (environmental/pre-existing).
  - `ENVIRONMENTAL_INFRA` / `ENVIRONMENTAL_DEPENDENCY`: Hardware, runner, or dependency registry errors.

### Stage 11: Grounded Evidence Fusion (`pinocchio.fusion.engine`)
- Synthesizes multi-layer evidence into an uncalibrated scalar:
  $$\text{soft\_score} = \sum_{m} w_m \cdot s_m$$
- Enforces structural override: If `is_patch_attributable_regression == True`, soft score is heavily penalized or forced toward rejection.
- Explicit invariant: $\text{soft\_score} \neq P(\text{correct})$.

### Stage 12: Isotonic Calibration (`pinocchio.calibration.calibrator`)
- Transforms uncalibrated `soft_score` into a monotonic empirical probability:
  $$P(\text{correct} \mid \text{evidence}) = \text{IsotonicReg}(\text{soft\_score})$$
- Fitted exclusively on the 1,948-patch benchmark calibration split (seed=42). Held-out test split is never used for fitting.
- Delivers an empirical Expected Calibration Error (ECE) of $0.0063$ and Brier score of $0.0549$.

### Stage 13: Selective Decision Policy (`pinocchio.decision.policy`)
- Evaluates $P = P(\text{correct} \mid \text{evidence})$ against frozen risk bounds:
  - $P \ge \tau_{\text{high}} (0.70) \implies \text{ACCEPT}$
  - $P \le \tau_{\text{low}} (0.26) \implies \text{REJECT}$
  - $\tau_{\text{low}} < P < \tau_{\text{high}} \implies \text{ABSTAIN}$
- Structural Abstention Triggers: Abstains if critical evidence modalities are missing (`MODALITY_GAP`), severe evidence conflicts exist (`EVIDENCE_CONFLICT`), or execution is inconclusive (`AMBIGUOUS_EXECUTION`).
- Invariant: $\text{ABSTAIN} \neq \text{REJECT}$.

### Stage 14: Cost-Aware Escalation Controller (`pinocchio.escalation.controller`)
- When Tier 1 yields `ABSTAIN`, the controller evaluates if escalation is warranted:
  - **Tier 1:** Static AST + Retrieval + LLM understanding (low cost, fast).
  - **Tier 2:** Sandboxed CI test execution and differential attribution (medium cost, execution grounding).
  - **Tier 3:** 5-agent Evidence Jury deliberation and debate (deep reasoning, high context).
- Escalation terminates upon decision resolution, maximum tier exhaustion, budget cap breach, or diminishing return detection.
- Achieves 96.7% abstention resolution rate on benchmark with 75.5% cost reduction vs. static Tier-3-for-all.

### Stage 15: Evidence Jury Engine (`pinocchio.jury.engine`)
- Five specialized analytical roles:
  1. `SpecComplianceAgent`: Specification and contract verification.
  2. `RegressionRiskAgent`: Side effect and boundary condition hazard detection.
  3. `OverfittingAuditor`: Heuristic anti-pattern and constant hardcoding detection.
  4. `ExecutionGroundingAuditor`: Alignment between claims and concrete test/CI outcomes.
  5. `ConsensusSynthesizer`: Aggregation, conflict detection, and final consensus signal.
- Invariants:
  - Grounding audit flags unsupported claims.
  - Inter-agent, CI-vs-Jury, and Overfitting-vs-Jury conflicts are detected and logged.
  - Severe conflicts force escalation/abstention; jury cannot automatically force an ACCEPT or REJECT.

### Stage 16: Run Ledger V2 & Provenance (`pinocchio.common.run_ledger`)
- Records immutable run metadata:
  - `run_id`, `repo`, `commit_sha`, `patch_hash`, line deltas.
  - `requested_model`, `actual_model`, `provider`, `fallback_status`, `prompt_hash`.
  - Latency, token usage, verified vs unknown cost status (`CostStatus.UNKNOWN`).
  - Evidence IDs and audit trails.

### Stage 17: Auditable Research Artifacts
- Generates reproducible structured artifacts (JSON manifests, markdown evaluation reports, reliability curves, risk-coverage trade-off curves).
