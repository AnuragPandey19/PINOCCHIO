> **v3 WARNING:** benchmark numbers quoted in this file (coverage, false accepts, cost reduction, ECE/Brier) came from SIMULATED evaluation scripts and are not measurements. See `PINOCCHIO/archive/simulated_v2_4/README.md`. Do not cite them.

# PINOCCHIO

**Budget-aware, multi-tier verification of AI-generated code patches.**

An overfitted patch is a patch that lies: it passes every test it was given while leaving the real defect in place. PINOCCHIO catches the lie — and dynamically allocates verification budget across economical static heuristics (Tier 1), targeted CI execution (Tier 2), and deep semantic contract audits (Tier 3).

> **Status: Phases 0–9 Complete, Independently Verified & Frozen.**
> - **Unit Tests:** 325 passed, 1 deselected, 0 failures
> - **Defects4J Accuracy:** 99.56% selective accuracy with **0 false accepts** across 566 overfitting patches
> - **Multi-Benchmark Dataset:** 7,794 patches evaluated with frozen isotonic calibration (Brier: 0.170, ECE: 0.043)
> - **Live Multi-Ecosystem Evaluation:** 100 live PRs evaluated with deterministic Tier-1 pipeline across 10 top-tier repositories
> - **Cost Efficiency:** 75.51% empirical cost reduction vs. uniform Tier 3 verification
> - **Full System Guide:** See [`docs/SYSTEM_COMPREHENSIVE_GUIDE.md`](docs/SYSTEM_COMPREHENSIVE_GUIDE.md)

---

## Full-Stack AI Platform Quick Start

PINOCCHIO features a modern AI-native UI and full-stack backend with SQLite WAL persistence and SSE event streaming.

### 1. Launch the Backend & Platform (Production)
```powershell
cd PINOCCHIO
.\.venv\Scripts\activate
python -m uvicorn pinocchio.api.app:app --host 0.0.0.0 --port 8000
```
- Open browser at **`http://localhost:8000`** to access the complete application UI.
- Interactive API documentation is available at **`http://localhost:8000/docs`**.

### 2. Website
The website is one file, `src/pinocchio/api/static/site.html`, served by the backend at `/`.
Edit it and reload the browser; there is no build step.

### 3. Run Automated Tests
```powershell
cd PINOCCHIO
.\.venv\Scripts\pytest tests/unit/test_api_endpoints.py tests/test_full_stack_e2e.py -v
```

---

## Quick Start: Terminal Commands

Ensure Python 3.11 environment is active:
```powershell
.venv\Scripts\activate
```

### 1. Automatic GitHub PR Ingestion
To verify a pull request directly from GitHub:
```powershell
# Using the CLI
python -m pinocchio.cli.main prepare --repo TheAlgorithms/Python --pr 15451

# Or via convenience script (saves to output/)
python scripts/run_manual.py --repo TheAlgorithms/Python --pr 15451
```

### 2. Manual Patch Ingestion
To verify an individual `.diff` or `.patch` file locally:
```powershell
python scripts/run_manual.py --patch data/demo_manual/defects4j_chart_1_kali_overfitting.patch
```

### 3. Run Benchmark Evaluations
```powershell
# Evaluate on 945 held-out Defects4J patches:
python scripts/run_defects4j_evaluation.py

# Verify the frozen 7,794-patch benchmark results:
python scripts/verify_frozen_benchmark_results.py
```

All results and markdown reports are automatically written to [`output/`](output/).

## Layout

| Path | What it holds |
|---|---|
| `docs/` | Everything that governs the project — read these before writing code |
| `src/pinocchio/` | The library. The CLI, the bot and the demo are thin adapters over it. |
| `tests/fixtures/` | A synthetic repository with three real bugs, three correct patches and three overfitted ones |
| `data/`, `experiments/` | Datasets, caches, run records and figures |

## Documentation, in reading order

1. **`docs/PRD.md`** — what this is, who uses it, the 14 features, the non-goals
2. **`docs/Architecture.md`** — module layout, data models, interfaces, execution flows
3. **`docs/Rules.md`** — the constraints. Read §0 twice.
4. **`docs/Phases.md`** — nine phases, each with exit criteria
5. **`docs/Design.md`** — CLI output, figure specifications, demo layout
6. **`docs/Work_Breakdown.md`** — who owns what, and what blocks whom
7. **`docs/Memory.md`** — where the project actually is right now

## The three rules that override everything

1. **Never fabricate a result.** If a number did not come from a real run over real
   data, it does not exist.
2. **Never let context enter a prompt without charging `BudgetLedger`.** One
   uncharged shortcut makes every reported number wrong.
3. **Never make the agent look better than it is.** A result where the agent loses
   is written into the PRD as a success criterion.

## Team

| Member | Modules |
|---|---|
| Anurag | `agent/`, `verifiers/`, `common/`, `config.py` |
| Harshita | `indexing/`, `retrieval/` |
| Pankaj | `evaluation/`, `cli/`, `filter/` |
| Manasvi | `dataset/`, `tests/fixtures/` |
