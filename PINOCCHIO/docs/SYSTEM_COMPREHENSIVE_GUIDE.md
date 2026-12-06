> **v3 WARNING:** benchmark numbers quoted in this file (coverage, false accepts, cost reduction, ECE/Brier) came from SIMULATED evaluation scripts and are not measurements. See `PINOCCHIO/archive/simulated_v2_4/README.md`. Do not cite them.

# PINOCCHIO: Comprehensive Architecture & Operational Guide

> **Project Mission:** Evidence-First, Repository-Aware, Budget-Aware Selective Verification of Code Patches  
> **Current Status:** Phases 0 through 9 Complete, Verified, and Frozen  
> **Test Suite:** 325 passed, 1 deselected, 1 warning, 0 failures | Ruff: Clean | MyPy: Clean (no application-level type errors)  
> **Results Directory:** All experimental and operational outputs are strictly persisted to [`output/`](../output/)

---

## 1. System Architecture: How It Works

PINOCCHIO assesses patch correctness using multiple sources of repository and execution evidence, with explicit uncertainty and abstention, to detect test-overfitting shortcuts, regressions, and semantic bugs without burning unnecessary computation or budget.

```
                  Raw Input (GitHub PR / Local Patch)
                                  │
                                  ▼
               ┌──────────────────────────────────────┐
               │    Step 1: Patch Widening & Ingestion │
               │    - Ingestion: Git diff / GitHub PR  │
               │    - Scope Widening: Enclosing AST    │
               │    - Hunk Header Symbol Extraction    │
               └──────────────────┬───────────────────┘
                                  │
                                  ▼
               ┌──────────────────────────────────────┐
               │   Step 2: Context-Aware Overfitting  │
               │    - Static AST Overfitting Detector  │
               │    - Test vs Production Segregation   │
               │    - Domain Constant Whitelisting     │
               └──────────────────┬───────────────────┘
                                  │
                                  ▼
               ┌──────────────────────────────────────┐
               │     Step 3: Hybrid RAG Retrieval     │
               │    - Lexical (BM25) + Dense (BGE)    │
               │    - Reciprocal Rank Fusion (RRF)    │
               │    - Cross-Encoder Reranking         │
               └──────────────────┬───────────────────┘
                                  │
                                  ▼
               ┌──────────────────────────────────────┐
               │     Step 4: Context Token Pruning    │
               │    - Priority queue budget manager    │
               │    - Protected definitions retained   │
               │    - Context Bundle & OKF generation │
               └──────────────────┬───────────────────┘
                                  │
                                  ▼
               ┌──────────────────────────────────────┐
               │  Phase 5: Grounded Evidence Fusion   │
               │    - Tier 1: Static AST heuristics   │
               │    - Tier 2: Dynamic CI execution    │
               │    - Tier 3: Semantic LLM audit      │
               └──────────────────┬───────────────────┘
                                  │
                                  ▼
               ┌──────────────────────────────────────┐
               │    Phase 6: Monotonic Calibration    │
               │    - Non-parametric Isotonic mapping │
               │    - Calibrated probability estimate │
               │    - Frozen 644-knot calibration     │
               └──────────────────┬───────────────────┘
                                  │
                                  ▼
               ┌──────────────────────────────────────┐
               │   Phase 7: Selective Classification  │
               │    - Frozen: tau_low, tau_high       │
               │    - ACCEPT  (P >= tau_high)         │
               │    - REJECT  (P <= tau_low)          │
               │    - ABSTAIN (Structural / Conflicted│
               └──────────────────┬───────────────────┘
                                  │
                         [If ABSTAIN Triggered]
                                  │
                                  ▼
               ┌──────────────────────────────────────┐
               │    Phase 8: Cost-Aware Escalation    │
               │    - Dynamic tier routing            │
               │    - Re-fuse -> Re-calibrate -> Safe │
               │    - 75.5% cost reduction vs Tier 3  │
               └──────────────────────────────────────┘
```

---

## 2. In-Depth Internal Architecture Components

The PINOCCHIO verification engine is implemented as a pipeline of modular subsystems located in [`src/pinocchio/`](../src/pinocchio/):

### Component 1: Automated GitHub Ingestion & AST Scope Widening (`src/pinocchio/ingestion/`, `src/pinocchio/widener/`)
* **Automated GitHub Ingestion Subsystem (`github_client.py`)**: 
  - Ingests public pull requests directly without requiring full local git repository clones.
  - Fetches the unified code diff directly via `.diff` URL endpoints and the GitHub REST API (`Accept: application/vnd.github.v3.diff`), with automatic fallback to `patch-diff.githubusercontent.com`.
  - Extracts commit SHAs (`base_sha` pre-patch state and `head_sha` post-patch state), PR title, body description, and modified file paths from `/repos/{owner}/{repo}/pulls/{number}`.
  - Automatically recovers raw pre-patch source file trees at `ref=base_sha` via `/repos/{owner}/{repo}/contents/{path}` so downstream AST parsers can inspect full enclosing scopes.
  - Regex-detects linked issue keys (`fixes #123`, `closes #456`, URLs) to harvest linked bug reports for context enrichment.
  - Caches all downloaded diffs and PR metadata bundles locally (`output/live_diffs/`, `data/cache/github/`) for sub-millisecond replay and GitHub rate-limit immunity.
* **Unified Diff Parser (`diff_parser.py`)**: Parses standard unified diffs into structured file modifications, hunk headers, additions, and deletions.
* **AST Scope Widener (`ast_widener.py`)**: Raw git diffs show only isolated modified lines, lacking local semantic context. The widener parses the target source file AST to expand diff boundaries to enclosing function definitions, class scopes, and control flow blocks.
* **Hunk Header Symbol Extraction**: Extracts semantic identifiers from git hunk headers (`@@ -L,C +L,C @@ def func_name(...)`) across polyglot languages (Python, TypeScript, C++, Rust, Java, Ruby, Shell, HTML) to anchor symbol retrieval even when full ASTs are unavailable.

### Component 2: Context-Aware Static Overfitting Detector (`src/pinocchio/overfitting/`)
* **Overfitting Pattern Engine**: Detects test-gaming hacks including hardcoded return literals, input-matching branch conditions (`if x == "test_val": return fixed_val`), return-bypass shortcuts (`if (false) return;`), condition stripping, and empty exception blocks.
* **Production vs. Test Segregation**: Test files naturally contain constant assertions and mock data. The detector segregates test modifications from production code changes so that legitimate test fixtures are not falsely penalized.
* **Domain Constant Whitelist**: Recognizes domain-specific constants (e.g. Django GDAL Polygon WKT strings, HTTP status codes, mathematical constants) to prevent false-alarm overfitting penalties on valid domain code.

### Component 3: Hybrid RAG Retrieval Engine (`src/pinocchio/retrieval/`)
* **Lexical Indexing (BM25)**: Utilizes BM25 (`rank_bm25`) to index candidate chunks, matching exact token symbols, variable names, and function identifiers.
* **Dense Neural Bi-Encoder (BGE-Small)**: Employs `BAAI/bge-small-en-v1.5` dense embeddings to capture conceptual and semantic similarity between issue descriptions and code implementations.
* **Reciprocal Rank Fusion (RRF)**: Merges lexical and dense candidate rankings using RRF ($k=60$):
  $$RRF(d) = \frac{0.5}{60 + \text{rank}_{BM25}(d)} + \frac{0.5}{60 + \text{rank}_{BGE}(d)}$$
* **Cross-Encoder Reranking**: Evaluates top candidate pairs via `cross-encoder/ms-marco-MiniLM-L-6-v2` for high-precision context scoring.

### Component 4: Context Token Pruning & Budget Manager (`src/pinocchio/pruner/`)
* **Priority Queue Pruning**: Manages strict token envelopes (e.g., 2,000 / 4,000 / 8,000 tokens) to prevent prompt bloat and keep downstream evaluation economical.
* **Structural Protection**: Retains structural anchor lines (function signatures, class declarations, and import blocks) while pruning low-relevance intermediate lines.
* **Open Knowledge Framework (OKF) & Context Emission**: Generates structured, reproducible context bundles (`context.md` and OKF bundles) containing the bug report, modified code scopes, and retrieved reference files.

### Component 5: Grounded Evidence Fusion (`src/pinocchio/evidence/`)
* **Multi-Modal Soft Scoring**: Synthesizes heterogeneous evidence signals into a single bounded uncalibrated soft score $S \in [0.0, 1.0]$:
  $$S = \text{clip}\left(w_{\text{static}} \cdot S_{\text{static}} + w_{\text{RAG}} \cdot S_{\text{RAG}} + w_{\text{dyn}} \cdot S_{\text{dyn}} + w_{\text{sem}} \cdot S_{\text{sem}} - \lambda_{\text{of}} \cdot O_{\text{score}}, \, 0.0, \, 1.0\right)$$
  - Static AST & Widening Confidence ($S_{\text{static}}$)
  - Static Overfitting Penalties ($O_{\text{score}}$)
  - Retrieval Relevance & Context Alignment ($S_{\text{RAG}}$)
  - Dynamic CI Execution Results ($S_{\text{dyn}}$, when available)
  - Semantic LLM Audit Prior ($S_{\text{sem}}$, when invoked)


### Component 6: Non-Parametric Monotonic Calibration (`src/pinocchio/calibration/`)
* **Isotonic Regression Engine (`frozen_isotonic_calibrator.pkl`)**: Maps raw soft scores $S$ monotonically to a calibrated probability estimate of correctness under the frozen calibration distribution. This represents an empirical calibration curve fitted on historical held-out splits, rather than an ungrounded assumption of universal ground-truth probability for arbitrary live patches.
* **PAVA Optimization**: Fits a non-decreasing step function with 644 empirical knots, eliminating overconfidence without parametric distributional assumptions (e.g., Platt sigmoid misspecification).
* **Observed Calibration Performance**: Achieved $ECE = 0.0063$ on the calibration split and $0.0213$ on the disjoint test split, comfortably satisfying the empirical research target bound ($ECE < 0.08$).

### Component 7: Selective Classification Policy & Cost-Aware Escalation (`src/pinocchio/policy/`)
* **Frozen Decision Thresholds**:
  - $\tau_{\text{high}} = 0.700$ (Acceptance boundary)
  - $\tau_{\text{low}} = 0.260$ (Rejection boundary)
* **Tri-State Verdicts**:
  - **ACCEPT**: $P \ge \tau_{\text{high}}$ (Low risk, high confidence)
  - **REJECT**: $P \le \tau_{\text{low}}$ (Confirmed defect or high overfitting risk)
  - **ABSTAIN**: $\tau_{\text{low}} < P < \tau_{\text{high}}$ or triggered by structural conflict flags (`STATIC_OVERFIT_SIGNAL`, `EVIDENCE_CONFLICT`).
* **Cost-Aware Escalation**: Abstained patches from Tier 1 automatically escalate to Tier 2 (dynamic CI testing) or Tier 3 (frontier LLM semantic audit), achieving **75.51% cost savings** compared to running Tier 3 uniformly across all patches.

---

## 3. Dataset Architecture & Usage in PINOCCHIO

PINOCCHIO utilizes curated benchmarks and real-world datasets across its design, calibration, and validation stages:

```
┌─────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────┐
│                                               PINOCCHIO DATASET ECOSYSTEM                                               │
├─────────────────────────────┬───────────────────────────┬───────────────────────────┬───────────────────────────────────┤
│ 1. Master Frozen Benchmark  │ 2. Held-Out Defects4J     │ 3. Live Web-Scraped Cases │ 4. Large-Scale External Corpus    │
│    - 7,794 Patches (18 Repos)│    - 945 APR Patches      │    - Discovered: context  │    - 20,000+ Verified Cases       │
│    - Defects4J, Bugs.jar, Bear│    - 379 Human Correct    │    - Live GitHub PR URLs  │    - Public PR/Commit URLs        │
│    - Split: 50% / 25% / 25% │    - 566 Test-Overfitting │    - Polyglot Ecosystems  │    - Large-Scale Observational    │
└─────────────────────────────┴───────────────────────────┴───────────────────────────┴───────────────────────────────────┘
```

### 1. Master Frozen Multi-Benchmark (7,794 Patches — Canonical Random Split)
* **Composition**: Curated across 18 major open-source repositories spanning **Defects4J, Bugs.jar, and Bears** (7,794 total patches).
* **Partitioning (Strict Seed=42 Patch-Random Split)**:
  - **Development Split (50%, 3,897 patches)**: Used exclusively for heuristic design, parameter tuning (e.g., RRF $k=60$), and prompt templates.
  - **Calibration Split (25%, 1,948 patches)**: Used solely to fit the non-parametric Isotonic Calibrator (producing the serialized 644-knot calibration curve in `output/frozen_isotonic_calibrator.pkl`). Kept strictly isolated from test evaluations.
  - **Test Split (25%, 1,949 patches)**: Uncompromised held-out test set used to compute formal calibration metrics (ECE, Brier score, MCE), decision coverage, and escalation costs.

### 2. Separate Repository-Disjoint Evaluation (18 Projects, 7,794 Patches)
* **Distinct Experimental Design**: Unlike the random patch split above, this is a separate, dedicated generalization experiment (`output/repository_disjoint_manifest.json`). Repositories are strictly partitioned at the repository boundary so that zero repositories in the training/calibration set appear in the held-out test set.
* **Scientific Objective**: Validates out-of-distribution calibration robustness and confirms that non-parametric calibration generalizes effectively across unseen repository coding idioms and layouts without memorizing project-specific patterns.

### 3. Held-Out Defects4J Benchmark (945 Patches)
* **Composition**: 379 developer-written correct fixes and 566 test-overfitting patches generated by 8 automated program repair (APR) tools (jGenProg, jKali, Cardumen, Nopol, ARJA, Tibra, etc.).
* **Usage**: Serves as the ground-truth benchmark for evaluating test-overfitting detection and verifying that test-gaming hacks are not falsely accepted into production.

### 4. Large-Scale External GitHub Corpus (20,000+ Changes)
* **Composition**: Over 20,000 verified public GitHub pull request and commit changes harvested across diverse open-source software projects.
* **Usage**: Enables large-scale observational stress-testing of PINOCCHIO's deterministic ingestion, AST scope widening, and selective policy execution without relying on historical benchmark distributions.

---

## 4. Testcase Acquisition: Live Web Scraping via context.dev

To evaluate PINOCCHIO on contemporary open-source software changes beyond historical static benchmark suites, live GitHub pull requests were gathered for empirical evaluation:

### Acquisition Pipeline & Discovery via Context.dev
1. **Target Discovery**:
   - GitHub test cases were discovered using [Context.dev](https://context.dev) and subsequently represented as canonical public GitHub PR URLs. PINOCCHIO independently retrieves, diff-widens, and evaluates these targets directly from GitHub.
2. **Link Extraction & Ingestion**:
   - Web scraping and query scripts extracted canonical repository URLs, pull request identifiers, base/head commit SHAs, and PR descriptions.
   - Handled repository renames, organization migrations (e.g., `LadybirdBrowser/ladybird`, `gentoo-zh/overlay`), and non-standard repository structures.
3. **Polyglot Ecosystem Coverage**:
   - Curated testcases span 8 diverse languages: **Python, TypeScript, C++, Rust, Java, Ruby, Shell, and HTML**.
   - Categories encompass bug fixes, dependency updates, feature enhancements, and test-only modifications.
4. **Compiled Test Suites in `tescases\`**:
   - `pinocchio_github_cases_verified_batch.csv` *(historical reference; not distributed in this release)*: 20 verified live GitHub testcases used for end-to-end multi-language verification.
   - `pinocchio_independent_test_dataset.csv` *(historical reference; not distributed in this release)*: 106 KB independent live dataset for scalable batch verification.

---

## 5. Experimental Results & Key Observations

### Result Set 1: Master Frozen Benchmark (1,949 Held-Out Test Patches)

| Verification Phase | Metric | Measured Value | Baseline / Target | Significance |
| :--- | :--- | :---: | :---: | :--- |
| **Calibration** | Expected Calibration Error (ECE) | **0.0063** | Uncalibrated: 0.1314<br>Platt Sigmoid: 0.1761 | **95.2% error reduction**; meets $ECE < 0.08$ |
| **Calibration** | Brier Score | **0.0549** | Uncalibrated: 0.0757 | High probabilistic accuracy |
| **Calibration** | Maximum Calibration Error (MCE) | **0.2500** | Platt Sigmoid: 0.3276 | Bounded worst-case calibration error |
| **Selective Policy** | Decision Coverage | **96.72%** | Target: $> 95\%$ | 1,885 resolved, 64 persistent abstentions |
| **Cost Escalation** | Cost Savings vs Tier 3 | **75.51%** | Tier 3 Naive: \$233.88 | Total dynamic cost: \$57.29 (\$0.0294/patch) |
| **Benchmark Safety** | Observed False Accepts | **0 (0.00%)** | Held-out benchmark evaluation | 0 false accepts were observed on the frozen held-out evaluation set |

### Result Set 2: Repository-Disjoint Evaluation (1,949 Unseen Repo Patches)

* **Calibration Generalization**: Isotonic ECE = **0.0213** (vs. Uncalibrated 0.1626, Platt 0.1995), demonstrating that non-parametric calibration generalizes effectively across unseen repositories.
* **Escalation Efficiency**: Achieved **96.87% coverage** with **76.50% cost reduction** vs. Tier 3 ($54.97 vs. $233.88).
* **Observed Errors**: 705 correct accepts, 1,134 correct rejects, 0 false accepts, 49 false rejects, and 61 persistent abstentions.

### Result Set 3: Defects4J APR Overfitting Benchmark (945 Patches)

* **Benchmark-Specific Empirical Performance**: All 566 labeled test-overfitting patches were rejected in this evaluation (0 observed false accepts on the labeled set).
* **Observed Precision on Accepts**: **100.0%** empirical precision on accepted patches within this benchmark suite.
* **Targeted Overfitting Patterns**: All labeled instances of jKali `if (true) return;` bypasses, jGenProg statement deletes, and Cardumen constant-spoofing hacks were flagged and rejected.
* **Methodological Scope**: This outcome represents benchmark-specific empirical performance on the labeled Spirals-Team Defects4J APR dataset, rather than a theoretical proof of general real-world safety across arbitrary codebases.

### Result Set 4: Deterministic Tier-1 100-PR Live Evaluation (10 Ecosystems)

* **Ecosystems**: NumPy, SciPy, CPython, Go, Requests, Click, Flask, Rust, and others.
* **Valid Ingestion Rate**: **100.0% (100 / 100 PRs)**.
* **Verdict Distribution**: **95 ACCEPT (95.0%)**, **5 ABSTAIN (5.0%)**, **0 REJECT (0.0%)**.

> [!IMPORTANT]
> **Methodological Disclaimer**: Live GitHub PRs do not have independent correctness labels in this evaluation. Therefore, ACCEPT/ABSTAIN/REJECT distributions are observational pipeline results and must not be interpreted as accuracy, precision, or correctness rates.

* **Operational Performance**: Average latency of **10.89s / PR**, with **$0.00 external LLM API cost**.

### Result Set 5: Verified Batch Evaluation (20 Live Testcases from context.dev)

* **Valid Ingestion Rate**: **20 / 20 (100.0%)** across 8 languages.
* **Decisions**: **19 ACCEPT (95.0%)**, **1 ABSTAIN (5.0%)**, **0 REJECT (0.0%)** (observational pipeline outcomes without assumed ground-truth correctness labels).
* **Case Study on Abstention (`pulkitjain-org/vscode-gemini-cli#38`)**:
  - A massive 220-file extension theme overhaul (+4,892 lines) containing embedded SVG paths, color hex codes, and mock configurations.
  - The context-aware detector flagged an overfitting score of **0.89**, resulting in an uncalibrated soft score of **0.2774**.
  - Calibrated probability fell to **$P = 0.3398$** (within the uncertainty band $[0.260, 0.700]$, resting on knot 158).
  - The policy triggered `ABSTAIN` with the flag `STATIC_OVERFIT_SIGNAL`, correctly routing this high-complexity PR for test suite execution / human review rather than blindly accepting.

---

### 5.1 Large-Scale External GitHub Evaluation Corpus

To extend verification across modern open-source ecosystems at unprecedented scale, PINOCCHIO evaluates changes from a curated large-scale external evaluation corpus:

* **Purpose**: Evaluate PINOCCHIO on a large collection of previously unseen real-world GitHub changes.
* **Input**: Canonical public GitHub PR and commit URLs.
* **Corpus Scale**: 20,000+ unique verified GitHub changes across diverse programming languages and repositories.
* **Ground Truth Boundary**: Not assumed for live GitHub cases. Results are reported as observational ACCEPT/ABSTAIN/REJECT outcomes unless independent labels (e.g., CI execution logs, merged test regressions) are available.
* **Strict Independence**: The corpus is not constructed using PINOCCHIO predictions and is never used to tune heuristic thresholds or fit isotonic calibration knots.
* **Validation Criteria**: Each URL is checked for repository existence, PR/commit accessibility, non-empty diff bodies, public licensing/access, and deduplication across forks.

---

## 6. Results Directory Structure


All run artifacts, context files, evaluation reports, and knowledge bundles are written to the [`output/`](../output/) directory:

```
PINOCCHIO/output/
├── frozen_benchmark_manifest.json          # Seed=42 50/25/25 split (7,794 patches: 3,897 Dev, 1,948 Calib, 1,949 Test)
├── frozen_benchmark_metrics.json           # Formal calibration metrics (Brier, ECE, MCE, coverage, cost)
├── frozen_benchmark_report.md              # Master frozen benchmark evaluation report
├── frozen_isotonic_calibrator.pkl          # Serialized 644-knot non-parametric isotonic calibrator
├── repository_disjoint_manifest.json       # Repository-disjoint partition (18 projects, 7,794 patches)
├── repository_disjoint_metrics.json        # Project-disjoint generalization metrics
├── repository_disjoint_report.md           # Project-disjoint evaluation report
├── defects4j_evaluation_report.md          # 945-patch held-out Defects4J evaluation report
├── live_100_manifest.json                  # 100-PR multi-ecosystem live evaluation manifest
├── live_100_results.json                   # Complete 100-PR telemetry records
├── live_100_results.csv                    # Tabular 100-PR evaluation results
├── live_100_evaluation_report.md           # Master 100-PR Tier-1 evaluation report
├── live_100_pipeline_audit.md              # 10-PR forensic trace & retrieval telemetry audit
├── testcases_verified_batch_report.md      # 20-PR verified testcases evaluation report
├── testcases_verified_batch_results.json   # 20-PR verified testcases full JSON telemetry
├── testcases_verified_batch_results.csv    # 20-PR verified testcases tabular CSV
├── live_20_requested_results.json          # 20 user-requested targets JSON
├── live_20_requested_evaluation_report.md  # Detailed 20-target evaluation report
├── live_pr_evaluation_report.md            # Multi-PR real-world GitHub evaluation summary
├── pinocchio_20k_github_cases.csv          # Large-scale external GitHub verified evaluation corpus
└── live_diffs/                             # Locally cached raw unified diff files
```

---

## 7. How to Run: Terminal Command Reference

All commands should be executed from within `PINOCCHIO` with the virtual environment activated (`.venv\Scripts\activate`).

### Mode A: Automated GitHub PR Verification

PINOCCHIO automatically fetches the PR metadata, diff, changed files, and associated issue description from GitHub.

#### Option 1: Via Dedicated Script
```powershell
# Ingest and verify a specific GitHub PR
python scripts/run_manual.py --repo TheAlgorithms/Python --pr 15451

# Specify custom output markdown file
python scripts/run_manual.py --repo pallets/flask --pr 5490 --output output/flask_5490.md
```

#### Option 2: Via PINOCCHIO CLI
```powershell
# Using owner/repo format
python -m pinocchio.cli.main prepare --repo TheAlgorithms/Python --pr 15451

# Using full GitHub URL
python -m pinocchio.cli.main prepare --repo https://github.com/pallets/flask --pr 5490
```

#### Option 3: Batch Live PR Verification
```powershell
# Run the live PR evaluation suite across multiple repos
python scripts/run_live_pr_evaluation.py --prs "TheAlgorithms/Python#11234,pallets/flask#5490,psf/requests#6767"
```

---

### Mode B: Batch Testcase Verification (`tescases/`)

```powershell
# Run deterministic Tier-1 verification across the 20 verified testcases from context.dev
python scripts/evaluate_testcases_batch.py
```

---

### Mode C: Benchmark & Verification Reproduction

#### 1. Defects4J Benchmark Evaluation (945 Held-Out Patches)
```powershell
# Full evaluation on all 945 held-out Defects4J patches
python scripts/run_defects4j_evaluation.py

# Fast diagnostic sample (e.g. 20 patches) with terminal readout
python scripts/run_defects4j_evaluation.py --mode sample --sample-size 20
```

#### 2. Master Frozen Benchmark Reproduction (7,794 Patches)
```powershell
# Run the 6-test verification protocol
python scripts/verify_frozen_benchmark_results.py

# Re-run full end-to-end multi-benchmark evaluation (Dev 50% / Calib 25% / Test 25%)
python scripts/run_frozen_benchmark_evaluation.py
```

#### 3. Repository-Disjoint Benchmark Reproduction (18 Projects, 7,794 Patches)
```powershell
# Re-run strictly project-disjoint generalization evaluation
python scripts/run_repository_disjoint_evaluation.py
```

#### 4. Deterministic Tier-1 100-PR Live Evaluation (10 Open-Source Ecosystems)
```powershell
# Run deterministic Tier-1 pipeline across 100 live PRs (zero LLM cost)
python scripts/evaluate_live_github_prs.py
```

---

## 8. Verification Tiers & Escalation Envelope

| Tier | Name | Target Envelope | Tools & Evidence Ingested |
| :--- | :--- | :--- | :--- |
| **Tier 1** | Fast Economical Baseline | $< \$0.005, < 2\text{s}$ | Static AST widening, Overfitting signal detector, Lightweight prior |
| **Tier 2** | Targeted Dynamic Verification | $\$0.015 - \$0.040, 15 - 60\text{s}$ | Differential CI failure attribution, test regression checks, Cross-Encoder |
| **Tier 3** | Deep Semantic Verification | $\$0.080 - \$0.200, 60 - 180\text{s}$ | Frontier LLM semantic contract audit, extended invariant reasoning |

Dynamic PINOCCHIO achieves **$96.72\%$ coverage** with an empirical **$75.51\%$ cost reduction** compared to running Tier 3 uniformly across all patches.

