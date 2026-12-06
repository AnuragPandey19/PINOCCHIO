# Architecture — PINOCCHIO

**Version:** 1.0
**Date:** 17 August 2026
**Companion documents:** `PRD.md` (what), `Phases.md` (when), `Rules.md` (constraints)

---

**Status:** 270 tests passed, 1 deselected, 1 warning (known `datetime.utcnow` deprecation).
Architecture frozen — Phases 1–7 complete.
- **Ruff:** Clean (0 issues reported across `src`, `tests`, `scripts`).
- **MyPy:** One environment/stub compatibility issue involving NumPy (`numpy/__init__.pyi:737` syntax error in Python 3.14 stopped further checking; no application-level type errors identified). Check not completed/not clean.
- **Random GitHub Evaluation:** Automatic random GitHub selection and ingestion workflow implemented; live authenticated evaluation pending.

### Random GitHub Evaluation Status

The automatic GitHub PR selection mechanism has been validated with a synthetic smoke test using five unique dummy PR specifications.

This confirms deterministic selection, duplicate prevention, and manifest generation only. It is not a live GitHub evaluation.

A live evaluation using authenticated GitHub API access remains pending.


## 1. System Overview

PINOCCHIO is a **library with a CLI on top**. Everything else — the GitHub bot, the Streamlit demo,
the MCP server — is a thin adapter over the same library calls. There is exactly one implementation
of the verification logic and it lives in `src/pinocchio/`.

```
                    ┌─────────────────────────────────────────┐
   INPUT            │  repo @ commit  +  issue  +  patch      │
                    └────────────────────┬────────────────────┘
                                         │
                         ┌───────────────▼───────────────┐
                         │   LAYER 1 — Structural Filter │
                         │   scikit-learn · 0 tokens     │
                         └───────────────┬───────────────┘
                            confident?   │   uncertain
                    ┌───────────────◄────┴────►──────────────┐
                    │                                        │
              return verdict              ┌─────────────────▼──────────────────┐
                                          │   LAYER 2 — Agentic Verifier       │
                                          │   loop: tool → observe → decide    │
                                          │   hard token budget enforced       │
                                          │                                    │
                                          │   ┌──────────────────────────────┐ │
                                          │   │ search_code / read_function  │ │
                                          │   │ get_file_outline             │ │
                                          │   └──────────────┬───────────────┘ │
                                          │                  │ charged         │
                                          │        ┌─────────▼──────────┐      │
                                          │        │  Budget Ledger     │      │
                                          │        │  (single source of │      │
                                          │        │   truth for spend) │      │
                                          │        └────────────────────┘      │
                                          └─────────────────┬──────────────────┘
                            confident?                      │  low confidence
                    ┌───────────────◄─────────────────┬─────┴─────►────────────┐
                    │                                 │                        │
              return verdict                 ┌────────▼─────────────────────┐  │
                                             │  LAYER 3 — Escalation        │  │
                                             │  larger model, same protocol │  │
                                             └────────┬─────────────────────┘  │
                                                      │                        │
                    ┌─────────────────────────────────▼────────────────────────┘
                    │
         ┌──────────▼───────────────────────────────────────────────┐
  OUTPUT │ verdict · confidence · tokens_spent · evidence trail      │
         │ retrieved_locations · reasoning · run_id · config_hash    │
         └──────────────────────────────────────────────────────────┘
```

**Supporting subsystems** (not in the request path):

```
  Dataset Builder ──► data/processed/<name>/instances.parquet
  Repository Indexer ──► data/cache/index/<repo>@<commit>/
  Evaluation Harness ──► experiments/runs/<run_id>/ ──► results + figures
```

---

## 2. Design Principles

These govern every decision below. They are enforced in `Rules.md`.

| # | Principle | Consequence |
|---|---|---|
| P1 | **The budget ledger is the single source of truth for cost** | Nothing adds text to a prompt without going through the ledger. No component counts tokens itself. |
| P2 | **Verification logic exists once** | CLI, bot, demo and MCP all call `verify()`. No duplicated logic in adapters. |
| P3 | **Everything expensive is cached and keyed by content** | Indexes by `repo@commit`, LLM responses by prompt hash. Re-runs must be near-free. |
| P4 | **Every result traces to a config** | A run record stores the config hash. A number that cannot be traced is not reportable. |
| P5 | **Methods are interchangeable** | Baselines and the agent implement the same `Verifier` interface, so the harness treats them identically. |
| P6 | **The model is swappable** | All model access goes through one thin client. Switching API↔local changes one config value. |

---
## 2.5 Evidence Modalities
The system draws evidence from three complementary sources:

| Modality | Description | Primary code location |
|----------|-------------|-----------------------|
| **Static / AST** | Parses the repository at the abstract‑syntax‑tree level to extract function signatures, imports, and control‑flow without executing code. | `src/pinocchio/indexing/chunker.py` |
| **Dynamic / CI** | Runs the test suite on the patched commit to observe actual execution behavior and failures. | `src/pinocchio/verification/` (CI harness) |
| **Semantic / LRAG** | Retrieves relevant code and documentation using a hybrid BM25 + dense retriever to provide context to the LLM. | `src/pinocchio/retrieval/search.py` |

## 2.6 Verification Tiers
The three‑layer architecture implements distinct verification tiers:

| Tier | Layer | Role | Policy |
|------|-------|------|--------|
| **Tier 1** | Structural Filter (Layer 1) | Fast, token‑free classification based on static features. | If confidence ≥ τ_high → **ACCEPT**; if ≤ τ_low → **REJECT**; otherwise proceed to Tier 2. |
| **Tier 2** | Agentic Verifier (Layer 2) | LLM‑driven reasoning with tool use, bounded by the budget ledger. | May **ABSTAIN** (unsure) and defer to Tier 3. |
| **Tier 3** | Escalation (Layer 3) | Expensive, high‑capacity model for hard cases. | Final decision after re‑fusion of evidence; if budget exhausted → **ABSTAIN**. |

## 2.7 Calibration & Decision Policy Clarifications
Phase 4 produces a **soft score** that is *not* a calibrated probability of correctness. Phase 5 applies isotonic regression to map that soft-score to a calibrated probability `P(correct | evidence)`.

Phase 6 operates via frozen decision thresholds (`τ_low = 0.26`, `τ_high = 0.70`) with structural conflict handling: strong static overfitting combined with CI PASS can trigger `ABSTAIN_EVIDENCE_CONFLICT` unless independently exonerated by attribution or semantic evidence. All threshold decisions operate on the calibrated probability.

## 2.8 Evaluation Boundaries
Three benchmark suites are used with strict evaluation boundaries:

* **Multi-benchmark** – 7,794 total patches, stratified 50/25/25 Dev/Calibration/Held-Out Test split (Dev = 3,897 [50%], Calibration = 1,948 [25%], Held-Out Test = 1,949 [25%]) using frozen seed 42.
* **Defects4J** – Separate held-out evaluation containing 945 patches (including 566 overfitting patches, yielding a 0.00% observed false-accept rate across these 566 overfitting patches).
* **Live GitHub** – Randomly discovered PRs (selection, uniqueness, and manifest generation validated via synthetic smoke test; live authenticated evaluation pending).

When running the random-GitHub evaluation the script must request a specific number of PRs (`--count`) and ensure **unique** selection; duplicates are counted separately and reported. The selection must be reproducible given the same `--seed`.

## 2.9 Scientific Limitations
* Accuracy on live GitHub PRs is *not* reported because ground-truth labels are unavailable.
* The system is budget-aware; decisions are constrained by the token ledger.
* Calibration is only as good as the frozen calibrator trained on the multi-benchmark data; it does not guarantee perfect probabilities on out-of-distribution patches.
* All results assume the current frozen architecture (Phases 1-7) and must not be interpreted as supporting additional phases or untested extensions.

---

## 3. Folder Structure

```
PINOCCHIO/
├── docs/                          all documentation
│   ├── PRD.md
│   ├── Architecture.md            (this file)
│   ├── Rules.md
│   ├── Phases.md
│   ├── Design.md
│   └── Memory.md                  created when development starts
│
├── src/pinocchio/
│   ├── __init__.py
│   ├── config.py                  pydantic-settings; all configuration
│   │
│   ├── common/                    shared primitives — no dependencies on other modules
│   │   ├── models.py              core dataclasses (Section 4)
│   │   ├── ledger.py              BudgetLedger — token accounting
│   │   ├── tokens.py              tokenizer wrapper; exact counting
│   │   ├── llm.py                 LLMClient — the only place a model is called
│   │   ├── cache.py               diskcache wrappers
│   │   └── logging.py             structured logging
│   │
│   ├── dataset/                   F1
│   │   ├── builders/
│   │   │   ├── ci_repair_bench.py
│   │   │   ├── swebench.py
│   │   │   └── defects4j.py
│   │   ├── balance.py             class-balance enforcement, declared not accidental
│   │   ├── ground_truth.py        extracts files/functions the real fix touched
│   │   └── build.py               orchestration; writes instances.parquet
│   │
│   ├── indexing/                  F2
│   │   ├── checkout.py            GitPython — repo at exact commit
│   │   ├── chunker.py             tree-sitter → function/class chunks
│   │   ├── bm25_index.py
│   │   ├── dense_index.py         sentence-transformers + numpy
│   │   └── store.py               ChunkStore — persistence and lookup
│   │
│   ├── retrieval/                 supports F5, F7
│   │   ├── search.py              hybrid BM25 + dense
│   │   ├── packer.py              greedy and knapsack context packing (F7)
│   │   └── outline.py             cheap file outlines
│   │
│   ├── filter/                    F4
│   │   ├── features.py            structural feature extraction
│   │   ├── model.py               sklearn classifier
│   │   └── calibration.py         probability calibration
│   │
│   ├── agent/                     F5, F6 — the core contribution
│   │   ├── loop.py                the agent loop
│   │   ├── tools.py               the three tools + registry
│   │   ├── prompts.py             all prompt templates, versioned
│   │   ├── stopping.py            stopping policy
│   │   └── escalation.py          Layer 3
│   │
│   ├── verifiers/                 uniform interface over all methods
│   │   ├── base.py                Verifier protocol
│   │   ├── baselines.py           B0–B4 (F3)
│   │   └── pipeline.py            the full three-layer system
│   │
│   ├── evaluation/                F8, F9, F10
│   │   ├── metrics.py             verdict, cost, retrieval metrics
│   │   ├── harness.py             runs a Verifier over a dataset
│   │   ├── sweep.py               budget sweep (F9)
│   │   ├── ablation.py            (F10)
│   │   ├── runrecord.py           run persistence + config hashing
│   │   └── plots.py               figures (see Design.md)
│   │
│   └── cli/                       F11
│       ├── main.py                typer app
│       └── commands/
│           ├── check.py
│           ├── index.py
│           ├── dataset.py
│           ├── eval.py
│           ├── sweep.py
│           └── plot.py
│
├── adapters/                      thin wrappers — Phase 6+, no logic
│   ├── github_bot/                F12
│   ├── demo/                      F13 — Streamlit
│   └── mcp_server/                F14
│
├── tests/
│   ├── unit/
│   ├── integration/
│   └── fixtures/                  small synthetic repo + patches
│
├── data/                          gitignored except .gitkeep
│   ├── raw/                       downloaded datasets, untouched
│   ├── processed/<dataset>/       instances.parquet + build config
│   └── cache/                     index cache, LLM response cache
│
├── experiments/
│   ├── configs/                   YAML experiment definitions
│   ├── runs/<run_id>/             per-run records — config, results, traces
│   ├── results/                   aggregated tables
│   └── figures/                   generated plots
│
├── scripts/                       one-off maintenance scripts
├── notebooks/                     exploration only, never imported
├── pyproject.toml
├── requirements.txt
└── README.md
```

---

## 4. Core Data Models

Defined in `common/models.py`. Everything else passes these around.

```python
@dataclass(frozen=True)
class Instance:
    """One patch to verify, with ground truth."""
    instance_id: str
    repo_url: str
    base_commit: str            # state BEFORE the fix
    issue_text: str
    patch_diff: str
    label: bool | None          # True = correct, None = unlabelled
    gold_files: list[str]       # files the real fix touched
    gold_functions: list[str]   # "path.py::func" — retrieval ground truth
    source: str                 # provenance: ci-repair-bench | swebench | defects4j
    metadata: dict

@dataclass(frozen=True)
class Chunk:
    """One indexed unit of code."""
    chunk_id: str               # "path.py::ClassName::method"
    file_path: str
    start_line: int
    end_line: int
    kind: str                   # function | class | module
    content: str
    token_count: int            # exact, precomputed

@dataclass
class EvidenceStep:
    step: int
    tool: str
    args: dict
    result_summary: str
    tokens_charged: int
    budget_remaining: int

@dataclass
class Verdict:
    """The output contract from PRD Section 7."""
    verdict: bool
    confidence: float
    budget_allocated: int
    tokens_spent: int
    escalated: bool
    layer_resolved: str         # filter | agent | escalation | budget_exhausted
    evidence: list[EvidenceStep]
    reasoning: str
    retrieved_locations: list[str]
    run_id: str
    config_hash: str
    error: str | None = None
```

---

## 5. Key Interfaces

### 5.1 Verifier — every method implements this

```python
class Verifier(Protocol):
    name: str
    def verify(self, instance: Instance, budget: int, index: ChunkStore) -> Verdict: ...
```

The harness never branches on which method it is running. Adding a baseline means adding a class,
not editing the harness.

### 5.2 BudgetLedger — the cost authority

```python
class BudgetLedger:
    def __init__(self, budget: int) -> None: ...
    def can_afford(self, tokens: int) -> bool: ...
    def charge(self, tokens: int, reason: str) -> None:   # raises BudgetExceeded
    @property
    def spent(self) -> int: ...
    @property
    def remaining(self) -> int: ...
    def history(self) -> list[tuple[int, str]]: ...
```

**Every token that enters a prompt is charged here first.** This is the mechanism that makes the
central measurement trustworthy. A component that adds context without charging is a bug of the
highest severity.

### 5.3 Tool

```python
class Tool(Protocol):
    name: str
    description: str            # shown to the model
    schema: dict                # JSON schema for function calling
    def estimate_cost(self, **kwargs) -> int: ...   # BEFORE execution
    def execute(self, **kwargs) -> ToolResult: ...
```

`estimate_cost` exists so the agent can be told the price before deciding to buy — which is what
makes budget-aware planning possible rather than merely budget-limited execution.

### 5.4 LLMClient — the only place a model is called

```python
class LLMClient:
    def complete(self, messages: list[Message], tools: list[Tool] | None,
                 model: str, ledger: BudgetLedger) -> LLMResponse: ...
```

Handles caching, retries, exact token counting, and provider differences. Swapping paid API for
local Ollama changes configuration only.

---

## 6. Execution Flows

### 6.1 `pinocchio check` — a single verification

```
CLI
 └─► load config, resolve model
 └─► ChunkStore.load_or_build(repo, commit)          ← cached
 └─► BudgetLedger(budget)
 └─► pipeline.verify(instance, budget, index)
      ├─ Layer 1: filter.predict(features)           0 tokens
      │    └─ confident ──► return Verdict
      ├─ Layer 2: agent.run(instance, ledger, tools)
      │    └─ loop until: confident | budget exhausted | max steps
      └─ Layer 3: escalation.run(...) if low confidence
 └─► write experiments/runs/<run_id>/verdict.json
 └─► render to terminal (see Design.md)
```

### 6.2 `pinocchio eval` — a method over a dataset

```
load dataset (parquet) ──► for each instance:
    ensure index exists (cached)
    verifier.verify(...)
    append Verdict to run record
──► metrics.compute(verdicts, instances)
──► write results table + run record
```

Instances are independent, so this parallelises. Concurrency is bounded by config, and the LLM
cache makes repeat runs nearly free.

### 6.3 `pinocchio sweep` — the headline experiment

```
for budget in [0, 2000, 4000, 8000, 16000]:
    for method in [B4, agent]:
        eval(method, dataset, budget)
──► aggregate ──► plot accuracy vs tokens_spent
```

### 6.4 The agent loop (`agent/loop.py`)

```
context ← [system prompt, issue, patch diff, tool descriptions, budget remaining]
for step in 1..max_steps:
    response ← llm.complete(context, tools, ledger)
    if response is a verdict:
        return it
    tool_call ← response.tool_call
    cost ← tool.estimate_cost(**args)
    if not ledger.can_afford(cost):
        return forced_verdict(context, reason="budget_exhausted")
    result ← tool.execute(**args)
    ledger.charge(actual_tokens, reason=tool.name)
    context.append(result)
    record EvidenceStep
return forced_verdict(context, reason="max_steps")
```

Two properties matter and must be tested:
- The agent **can always terminate** — budget exhaustion and step limit both produce a verdict, never an exception.
- The agent **cannot overspend** — `can_afford` is checked before every purchase.

---

## 7. Storage Layout

| Path | Contents | Versioned in git |
|---|---|---|
| `data/raw/` | Downloaded datasets, unmodified | No |
| `data/processed/<name>/instances.parquet` | Built dataset | No |
| `data/processed/<name>/build_config.yaml` | How it was built | **Yes** |
| `data/cache/index/<repo>@<sha>/` | Chunks, BM25, embeddings | No |
| `data/cache/llm/` | diskcache of model responses | No |
| `experiments/configs/*.yaml` | Experiment definitions | **Yes** |
| `experiments/runs/<run_id>/config.yaml` | Exact config used | **Yes** |
| `experiments/runs/<run_id>/verdicts.jsonl` | Every verdict with its evidence trail | **Yes** |
| `experiments/runs/<run_id>/metrics.json` | Computed metrics | **Yes** |
| `experiments/figures/` | Generated plots | **Yes** |

**Rule:** anything that can be regenerated is not committed; anything needed to *reproduce* a
reported number is committed.

---

## 8. Technical Stack

Full detail and justification is in `TECH_STACK.md` at the project root. Summary:

| Concern | Choice |
|---|---|
| Language | Python 3.11 |
| Agent loop | Hand-written, ~200 lines, no framework |
| Tool calling | Native model-SDK function calling |
| Code parsing | tree-sitter |
| Retrieval | rank_bm25 + sentence-transformers (bge-small) + numpy |
| Classical ML | scikit-learn |
| Git / diffs | GitPython, unidiff |
| Token counting | tiktoken or model-native tokenizer |
| Caching | diskcache |
| Retries | tenacity |
| Config | pydantic-settings |
| Data | pandas, pyarrow (parquet) |
| Plots | matplotlib |
| CLI | typer |
| Demo | Streamlit |
| Tests | pytest |

**Undecided:** the model provider — paid API, local via Ollama, or hybrid. Isolated behind
`common/llm.py` precisely so this decision can be made late.

---

## 9. Decisions and Rationale

| Decision | Rationale |
|---|---|
| No agent framework | Frameworks inject hidden tokens into prompts, corrupting the central measurement. Also fully explainable in a viva. |
| No vector database | A few hundred thousand chunks; numpy brute force is faster to build and easier to reason about. |
| Function-level chunks, not files | Often ~10× cheaper on read-heavy instances; also the granularity at which retrieval ground truth is defined. |
| Parquet, not CSV | Typed, fast, and does not silently mangle values. |
| Ledger separate from the agent | The agent must not be able to mark its own homework. Baselines use the same ledger, so cost comparisons are apples-to-apples. |
| `estimate_cost` before `execute` | Enables budget-*aware* planning, not merely budget-limited execution. This distinction is the contribution. |
| Adapters carry no logic | Guarantees the demo cannot drift from the measured system. |
| Cache keyed by content hash | Re-runs are near-free, which is what keeps the 30-minute results-table requirement achievable. |

---

## 10. Extension Points

Places designed to be added to without restructuring:

- **New baseline** → add a class in `verifiers/baselines.py` implementing `Verifier`
- **New tool** → add to `agent/tools.py` and register; the loop needs no change
- **New dataset** → add a builder in `dataset/builders/`
- **New language** → add a tree-sitter grammar in `indexing/chunker.py`
- **New model provider** → extend `common/llm.py` only
- **New packing strategy** → add to `retrieval/packer.py`

---

## 11. What This Architecture Deliberately Does Not Have

| Absent | Why |
|---|---|
| A database | Parquet files and diskcache are sufficient and simpler to reason about |
| A web backend / API server | Not a service; the demo runs the library in-process |
| Authentication, user accounts | Not a multi-user product |
| Async everywhere | Concurrency at the instance level in the harness is enough; async in the agent loop would complicate budget accounting for no gain |
| An ORM, a message queue, containers for the app | None are needed at this scale, and each is a week of work that produces no result |
