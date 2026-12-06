# Phases — PINOCCHIO

**Version:** 1.0
**Date:** 17 August 2026
**Companion documents:** `PRD.md` (what), `Architecture.md` (how), `Rules.md` (constraints)

---

## How to use this document

The project is built in **nine phases**. Each phase has a goal, a build list, and **exit
criteria**.

**A phase is not finished until every exit criterion is objectively true.** Not "mostly working,"
not "will fix later" — true. Do not begin the next phase until the current one passes its gate.

Each phase also has a **"Do not build yet"** list. Those items belong to later phases. Building
them early is the single most common way this kind of project runs out of time with nothing
measurable finished.

**Phases 0–3 require no model access at all.** This is deliberate: the compute decision (paid API
vs local GPU vs hybrid) is still open and must not block the first five weeks.

---

## Timeline

| Phase | Name | Weeks | Model needed? |
|---|---|---|---|
| 0 | Foundation | 1 (first half) | No |
| 1 | Dataset | 1–2 | No |
| 2 | Indexing and Retrieval | 3–4 | No |
| 3 | Harness and Zero-Token Methods | 4–5 | No |
| 4 | Model Integration and LLM Baselines | 5–6 | **Yes** |
| 5 | The Agent | 6–7 | Yes |
| 6 | Full Pipeline | 8 | Yes |
| 7 | The Experiments | 9–10 | Yes |
| 8 | Delivery | 11–12 | Yes |

---

# Phase 0 — Foundation

**Goal:** a skeleton that runs, with the primitives everything else depends on.

### Build

- `pyproject.toml`, pinned `requirements.txt`, `.gitignore`, `.env.example`
- `common/models.py` — the dataclasses from `Architecture.md` Section 4
- `common/errors.py` — `BudgetExceeded`, `IndexNotBuilt`, `InstanceMalformed`, `ToolExecutionError`
- `common/tokens.py` — exact token counting
- `common/ledger.py` — `BudgetLedger`
- `common/cache.py` — diskcache wrappers
- `common/logging.py` — structured logging
- `config.py` — pydantic-settings, all configuration in one place
- `cli/main.py` — typer app; `pinocchio --version` works
- `tests/fixtures/` — a small synthetic repository with known correct and overfitted patches
- CI: ruff + mypy + pytest run on push

### Exit criteria

- [ ] `pip install -e .` succeeds from a clean virtual environment
- [ ] `pinocchio --version` prints a version
- [ ] `BudgetLedger` has full test coverage, including: overspend raises, charging exactly to zero succeeds, history is accurate
- [ ] Token counting is verified against a known string with a known count
- [ ] `ruff` and `mypy` pass clean
- [ ] The synthetic fixture repository exists with at least 3 correct and 3 overfitted patches
- [ ] All four team members have committed

### Do not build yet
Anything touching a real dataset, any indexing, any model call.

### Why this phase exists
`BudgetLedger` is the foundation of the project's central measurement. If it is wrong, every number
produced afterwards is wrong. It is built and tested first, in isolation, before anything can
depend on it.

---

# Phase 1 — Dataset

**Goal:** a labelled, versioned, reproducible dataset with ground-truth retrieval locations.

### Build

- `dataset/builders/ci_repair_bench.py` — **primary source**
- `dataset/builders/swebench.py` — SWE-bench Verified plus published agent trajectories
- `dataset/builders/defects4j.py` — if time allows; may slip to Phase 7
- `dataset/ground_truth.py` — extract files and functions the real fix touched
- `dataset/balance.py` — enforce a declared correct-to-overfitted ratio
- `dataset/build.py` — orchestration, writes `instances.parquet` plus `build_config.yaml`
- `cli/commands/dataset.py` — `pinocchio dataset build --config <file>`

### Required reading before starting
*"Unveiling Practical Shortcomings of Patch Overfitting Detection Techniques"* (paper 6 in the
literature review). It documents how prior work used unrealistic class distributions. Read it
before choosing the ratio, not after.

### Exit criteria

- [ ] At least 300 labelled instances built, target 500
- [ ] Class balance matches the declared config within ±2%
- [ ] Every instance has `gold_files` and `gold_functions` populated
- [ ] Every instance records its `source` and label provenance
- [ ] Rebuilding from the same config produces an identical dataset (verified by hash)
- [ ] 20 instances manually spot-checked: the label is defensible and the patch matches the issue
- [ ] Dataset statistics documented: size, balance, source mix, language, repository count

### Do not build yet
Any verifier. Any indexing. Any model call.

### Why this phase is first and why it will take longer than you expect
Every result in the project is computed on this data. A dataset with untrustworthy labels or an
unrealistic class balance produces numbers that mean nothing, and no amount of good engineering
afterwards can repair that. Expect this to be slow and unglamorous. Do it properly.

---

# Phase 2 — Indexing and Retrieval

**Goal:** given a repository and a commit, produce a searchable, token-counted chunk index.

### Build

- `indexing/checkout.py` — GitPython, repository at exact commit, cached
- `indexing/chunker.py` — tree-sitter, function- and class-level chunks
- `indexing/bm25_index.py`
- `indexing/dense_index.py` — sentence-transformers plus numpy
- `indexing/store.py` — `ChunkStore`: persistence, lookup by id, lookup by name
- `retrieval/search.py` — hybrid BM25 + dense
- `retrieval/outline.py` — cheap file outlines (signatures and docstrings only)
- `cli/commands/index.py` — `pinocchio index --repo <path> --commit <sha>`

### Exit criteria

- [ ] Every repository in the dataset indexes without crashing
- [ ] Syntactically broken files are handled without crashing (tested explicitly)
- [ ] Every chunk has an exact `token_count`
- [ ] Re-indexing the same `repo@commit` hits the cache and does no work
- [ ] Retrieval returns the gold function in the top 10 for at least 60% of instances *(sanity check, not a target)*
- [ ] `get_file_outline` costs measurably less than reading the file — measured, recorded
- [ ] Indexing the full dataset completes in under 60 minutes

### Do not build yet
Context packing (Phase 6). The agent (Phase 5). Any model call.

### Note
That 60% retrieval figure is a smoke test to confirm the index is not broken. It is **not** a
target and it is **not** a result. The real retrieval numbers come from Phase 7.

---

# Phase 3 — Harness and Zero-Token Methods

**Goal:** an evaluation harness that produces a complete results table, plus every method that
needs no model.

### Build

- `verifiers/base.py` — the `Verifier` protocol
- `verifiers/baselines.py` — **B0** (majority class), **B1** (structural features only)
- `filter/features.py` — diff size, files touched, hunk count, test files modified, distance from failure location
- `filter/model.py` — scikit-learn classifier
- `filter/calibration.py` — probability calibration
- `evaluation/metrics.py` — verdict metrics, cost metrics, retrieval metrics
- `evaluation/runrecord.py` — run persistence, config hashing
- `evaluation/harness.py` — runs any `Verifier` over any dataset
- `evaluation/plots.py` — figure generation (see `Design.md`)
- `cli/commands/eval.py`, `cli/commands/plot.py`

### Exit criteria

- [ ] `pinocchio eval --method B0,B1 --dataset <name>` produces a complete results table
- [ ] Metrics verified against hand-computed values on the fixture set
- [ ] Retrieval precision/recall verified against a known gold set
- [ ] Every run writes a complete run record with a config hash
- [ ] Re-running the same config reproduces identical numbers
- [ ] Errored instances are counted in the denominator and the error rate is reported
- [ ] Filter probabilities are calibrated — calibration curve produced and inspected
- [ ] **The full B0 + B1 results table regenerates in under 30 minutes**

### Do not build yet
Anything requiring a model.

### Decision gate at the end of this phase
Look honestly at B1's performance. If the structural filter is barely above B0, **say so and record
it**. Per `PRD.md` F4, it is then demoted to an ablation rather than defended. This decision is
made here, on evidence, not in week 10 under time pressure.

---

# Phase 4 — Model Integration and LLM Baselines

**Goal:** models are reachable, cached, exactly counted — and the LLM baselines exist.

### Blocked until resolved
**The compute decision.** Paid API, local GPU via Ollama, or hybrid. Confirm (a) real lab GPU
access and its VRAM, (b) whether international card payment works.

### Build

- `common/llm.py` — `LLMClient`: provider abstraction, caching, retries, exact token counting
- `agent/prompts.py` — versioned prompt templates
- `verifiers/baselines.py` extended with:
  - **B2** — diff only, single call
  - **B3** — full context, complete patched files, single call *(accuracy and cost ceiling)*
  - **B4** — static top-k retrieval, single call *(the main comparison point)*

### Exit criteria

- [ ] A model can be called and the response cached; an identical call costs zero
- [ ] Token counts from the client match the ledger exactly
- [ ] B2, B3 and B4 all run over the full dataset
- [ ] Switching model provider requires changing configuration only, no code
- [ ] Temperature is 0 for evaluation runs; the seed is recorded
- [ ] The B0–B4 results table is complete, with cost reported for every method
- [ ] Every prompt has a version id and it appears in the run record
- [ ] Total spend for this phase is recorded

### Do not build yet
The agent loop. Escalation. Packing.

### Note
B3 is the accuracy ceiling and the cost ceiling. It defines both ends of the curve the project
exists to draw. Get it right.

---

# Phase 5 — The Agent

**Goal:** the core contribution — a verifier that chooses its own context under a hard budget.

### Build

- `agent/tools.py` — `search_code`, `read_function`, `get_file_outline`, with `estimate_cost` before `execute`
- `agent/loop.py` — the loop: call, observe, decide, repeat
- `agent/stopping.py` — the stopping policy
- `verifiers/pipeline.py` — agent as a `Verifier`
- `cli/commands/check.py` — `pinocchio check ... --budget N --trace`

### Exit criteria

- [ ] The agent **never** exceeds its budget — property-tested across many random budgets
- [ ] The agent **always** returns a verdict: budget exhausted, step limit, tool error, malformed output all produce a `Verdict` with `layer_resolved` set, never an exception
- [ ] `estimate_cost` never under-reports actual cost — tested
- [ ] Every step is recorded in the evidence trail with tokens charged and budget remaining
- [ ] `retrieved_locations` is populated and comparable to `gold_functions`
- [ ] `--trace` prints a readable evidence trail (see `Design.md`)
- [ ] The agent runs over the full dataset at one budget and beats B2
- [ ] Qualitative review: 10 traces read by hand, and the agent's choices are sensible

### Do not build yet
Escalation. Knapsack packing. The sweep.

### This is the phase that matters
Everything before it was preparation; everything after is measurement. If schedule pressure
appears, protect this phase and cut from Phase 8.

---

# Phase 6 — Full Pipeline

**Goal:** all three layers working together, plus context packing.

### Build

- `agent/escalation.py` — Layer 3, escalate on low confidence
- `retrieval/packer.py` — greedy and 0/1 knapsack packing
- `verifiers/pipeline.py` completed — filter → agent → escalation
- Escalation rate as a reported metric

### Exit criteria

- [ ] The three-layer pipeline runs end to end over the full dataset
- [ ] Escalation rate is reported; escalation triggers on calibrated confidence, not a guess
- [ ] Greedy and knapsack packing both implemented and compared under a fixed budget
- [ ] Documented explicitly: packing improves accuracy *per token*, it does not reduce raw token count
- [ ] The pipeline never exceeds the total budget across all three layers
- [ ] Full pipeline results table complete

### Do not build yet
The sweep. Ablations. Any adapter.

### Dependency warning
Escalation depends on the filter's confidence being calibrated (Phase 3). If calibration failed
there, escalation will fire on the wrong instances and the cost saving disappears. Verify
calibration before building this, not after.

---

# Phase 7 — The Experiments

**Goal:** the results. This phase produces the paper's contents.

### Build

- `evaluation/sweep.py` — run every method at every budget
- `evaluation/ablation.py` — remove one component at a time
- All figures (see `Design.md`)
- `cli/commands/sweep.py`

### Experiments to run

1. **Budget sweep** — budgets 0 / 2k / 4k / 8k / 16k, methods B4 and the full pipeline → **the headline curve**
2. **Ablations** — remove: structural filter, escalation, dense retrieval, knapsack packing
3. **Retrieval quality** — precision and recall against `gold_functions`, per method and per budget
4. **Stopping behaviour** — distribution of tool calls and tokens spent; when does the agent stop early?
5. **Failure analysis** — categorise errors into retrieval failure versus judgement failure

### Exit criteria

- [ ] The accuracy-versus-token-cost curve exists, from real runs, and reproduces
- [ ] Every ablation is run and its contribution quantified
- [ ] Retrieval precision/recall reported for every method
- [ ] Failure analysis separates retrieval failure from judgement failure
- [ ] Every number traces to a run record
- [ ] All figures generated from committed data by a single command
- [ ] Results honestly reported, including any in which the agent loses

### Do not build yet
Adapters. Wait until the results exist.

### Reminder
`Rules.md` R0.3. If the agent loses to B4, that is the result. Report it, analyse why, and move on.
It is written into `PRD.md` as a success criterion.

---

# Phase 8 — Delivery

**Goal:** package what exists into something presentable.

### Build

- `adapters/demo/` — Streamlit: budget slider, live verdict, evidence trail
- `adapters/github_bot/` — GitHub Action posting a verdict on pull requests
- `adapters/mcp_server/` — optional, exposes `verify_patch` as a callable tool
- `README.md` — real installation and usage instructions
- Paper draft in the IEEE template
- Viva presentation

### Exit criteria

- [ ] The demo runs and calls the same `verify()` as the CLI — **no duplicated logic**
- [ ] The GitHub bot posts a verdict on a test pull request
- [ ] A clean clone plus `pip install -e .` plus one command reproduces the headline figure
- [ ] README is accurate — every command in it has been run
- [ ] Paper drafted and submitted; proof of submission retained
- [ ] Presentation follows the agreed order: failing example → catch → curve → bot

### Cut order if time runs short
1. MCP server — cut first
2. GitHub bot
3. Streamlit demo
4. **Never cut:** the results, the run records, or the reproducibility of the headline figure

---

## Phase Gate Checklist

Before starting phase *N+1*:

- [ ] Every exit criterion of phase *N* is objectively true
- [ ] Tests pass, `ruff` and `mypy` are clean
- [ ] `docs/Memory.md` updated: what was completed, what was decided and why, what failed, what is next
- [ ] Work committed by all four members
- [ ] Anything discovered that changes a later phase has been written down

---

## If the schedule slips

Cut in this order:

1. Phase 8 adapters (MCP, then bot, then demo)
2. Defects4J as a third dataset source
3. Knapsack packing — keep greedy only
4. Ablations beyond the two most informative
5. Escalation layer — report the two-layer system instead

**Never cut:** the dataset's integrity, exact token accounting, the budget sweep, or the
reproducibility of reported numbers. Those are the project.
