# Work Breakdown — PINOCCHIO

**Version:** 1.0
**Date:** 5 September 2026
**Companion documents:** `PRD.md` (what), `Architecture.md` (how), `Phases.md` (when),
`Rules.md` (constraints), `Memory.md` (current state)

This document says **who owns what**, **when each person is on the critical path**, and **what one
person must hand another before that person can start**. It does not change the phase plan in
`Phases.md`; it maps four people onto it.

---

## 1. Ownership

| Owner | Modules | Phases where they are on the critical path |
|---|---|---|
| **Anurag** | `agent/`, `verifiers/` | 4, 5, 6 |
| **Harshita** | `indexing/`, `retrieval/` | 2, 6 (packing) |
| **Pankaj** | `evaluation/`, `cli/` | 3, 7 |
| **Manasvi** | `dataset/`, `tests/fixtures/` | 0 (fixtures), 1 |

### 1.1 Two modules had no owner

| Module | Why it cannot stay unowned | Recommendation |
|---|---|---|
| **`common/` + `config.py`** | `BudgetLedger` lives here. `Rules.md` R0.2 and every cost number in the project rest on it. All four members import from it. | **Anurag.** He owns `agent/` and `verifiers/`, the heaviest consumers, and is the person who would notice first if the ledger were under-charging. |
| **`filter/`** (features, sklearn model, calibration) | A complete Phase 3 deliverable, and Phase 6 escalation depends on its calibration being real. | **Pankaj.** It is evaluated by the harness he owns, and its Phase 3 decision gate is a measurement call. |

Both assignments are recommendations, not decisions. Anurag rules on them.

`adapters/` (Phase 8) is unassigned deliberately — it is the first thing cut if the schedule slips.

### 1.2 What "ownership" means here

The owner is the person who can **explain and defend that module in the viva** without help. Not
the only person allowed to edit it. Concretely, the owner:

- decides its internal design, within `Architecture.md`
- reviews every change to it, including changes written by Claude
- can answer "why is it built this way and what did you reject" from memory
- is responsible for its exit criteria in `Phases.md` being *objectively* true

If code arrives in your module that you cannot explain, that is a problem to raise, not to merge.

---

## 2. Phase × owner

| Phase | Weeks | Lead | Supporting | Model needed |
|---|---|---|---|---|
| 0 Foundation | 3 | Anurag (`common/`, `config.py`) | Manasvi (`tests/fixtures/`), Pankaj (CI) | No |
| 1 Dataset | 3–4 | **Manasvi** | — | No |
| 2 Indexing & Retrieval | 4–5 | **Harshita** | — | No |
| 3 Harness & zero-token methods | 5–6 | **Pankaj** (`evaluation/`, `filter/`) | Manasvi (fixtures for metric checks) | No |
| 4 Model integration & LLM baselines | 6–7 | **Anurag** (`common/llm.py`, B2–B4) | Pankaj (harness runs them) | **Yes** |
| 5 The agent | 7–8 | **Anurag** | Harshita (tools sit on her retrieval) | Yes |
| 6 Full pipeline | 9 | Anurag (escalation) | **Harshita** (`retrieval/packer.py`) | Yes |
| 7 The experiments | 10–11 | **Pankaj** (sweep, ablation, plots) | everyone reads results | Yes |
| 8 Delivery | 11–12 | split — see §5 | | Yes |

Week numbers are shifted from `Phases.md` to reflect actual elapsed time: the plan was written
17 August and nothing was built before 5 September. See `Memory.md` § Schedule reality check.

---

## 3. The load problem — read this before planning your week

**The phases are sequential. The ownership is parallel. Those two facts fight each other.**

Taken literally, this plan has Manasvi working flat out in weeks 3–4 and then idle, Pankaj idle
until week 5, and Anurag idle until week 6 and then carrying weeks 6–9 alone. That is how a
four-person team delivers at the pace of one person and then misses the deadline in the last
fortnight.

Three overlaps fix most of it. Each is real, not busywork:

**3.1 Indexing does not depend on the dataset.**
Harshita's Phase 2 work needs *repositories*, not labelled instances. She can build and test the
chunker against any real Python repository while Manasvi is still deciding class balance. The only
hard dependency is `Chunk` in `common/models.py`, which lands in Phase 0.

**3.2 Metrics can be verified against fixtures, not the real dataset.**
`Rules.md` R6.1 requires metrics verified against **hand-computed values on a small fixture**. That
fixture is independent of Phase 1's output. Pankaj can build and verify `evaluation/metrics.py`
before a single real instance exists — and should, because verifying metrics against real data you
do not yet understand is how a metrics bug survives to week 10.

**3.3 The agent loop can be written before the model provider is chosen.**
`Rules.md` R6.3 says **no test may call a live model** — model calls are mocked. That means the
entire agent loop, its termination properties, its budget arithmetic and its evidence trail are
testable against a mock `LLMClient` with zero provider access. The compute decision (B1) gates
*running experiments*, not *writing the agent*.

This is the single largest schedule unlock available, and it directly de-risks B1: if the compute
decision slips, the agent still exists and only the runs wait.

**It also conflicts with `Phases.md`,** which lists the agent loop under "do not build yet" for
Phases 0–4. That is a deliberate rule and it exists for a good reason — building ahead is how
projects arrive at week 10 with four half-finished modules and no measurement. **Anurag decides.**
The recommendation is to permit exactly one exception, tightly scoped:

> Anurag may write `agent/loop.py` and its mock-backed tests during Phase 4, in parallel with his
> own `common/llm.py` work. Nothing else moves earlier. `agent/tools.py` still waits for Phase 5,
> because it depends on Harshita's retrieval being finished.

If that exception is not granted, the fallback is that Anurag takes `common/` and `filter/` work
in weeks 3–5 to stay loaded, and the agent starts on schedule.

---

## 4. Handoff contracts

What one person must hand another before that person can start. **A handoff is done when the
receiving person says it is done, not when the sending person says so.**

| From → To | Handoff | Contains | Blocks |
|---|---|---|---|
| Anurag → everyone | **`common/` frozen** | `Instance`, `Chunk`, `EvidenceStep`, `Verdict`, `BudgetLedger`, `TokenCounter`, errors, config | Everything. Nobody writes production code against an imagined data model. |
| Manasvi → Harshita | **Repository list** | Every `repo_url` + `base_commit` in the dataset, with repo sizes | Phase 2 indexing at real scale |
| Manasvi → Pankaj | **`instances.parquet` + `build_config.yaml`** | Labelled instances, declared class balance, `gold_files`, `gold_functions` | Phase 3 evaluation on real data |
| Manasvi → Anurag | **`tests/fixtures/`** | Synthetic repo, real pytest suite, ≥3 correct + ≥3 overfitted patches that genuinely pass it | Phase 5 agent development |
| Harshita → Anurag | **`ChunkStore` + `retrieval/search.py`** | Working index, lookup by id and by name, exact `token_count` per chunk | Phase 5 tools (`search_code`, `read_function`, `get_file_outline`) |
| Harshita → Pankaj | **Retrieval output format** | What `retrieved_locations` looks like, so it is comparable to `gold_functions` | Phase 3 retrieval metrics |
| Pankaj → everyone | **`harness.py` + `runrecord.py`** | Any `Verifier` runnable over any dataset, run records written | Every measurement in the project |
| Anurag → Pankaj | **`Verifier` implementations** | Baselines B2–B4 and the pipeline, all satisfying the same protocol | Phase 7 experiments |

**The critical path runs:** `common/` → dataset → indexing → harness → model client → agent →
experiments. Anything not on that line is cuttable.

---

## 5. Phase 8 split

| Deliverable | Owner | Cut order |
|---|---|---|
| Results, run records, reproducible headline figure | Pankaj | **Never cut** |
| Paper draft (IEEE template) | Anurag + Manasvi | Never cut — submission is a course requirement |
| README, clean-clone reproduction check | Harshita | Never cut |
| Viva presentation | all four, each presents their own module | Never cut |
| Streamlit demo | Harshita | Cut 3rd |
| GitHub bot | Pankaj | Cut 2nd |
| MCP server | — | **Cut 1st** |

---

## 6. Definition of done — applies to every module, every phase

A module is done when **all** of these are true. Not most.

1. Its phase's exit criteria in `Phases.md` are objectively true — checks run, output shown.
2. `ruff` and `mypy` pass clean (`Rules.md` R5.2, R5.1).
3. Its `Rules.md` R6.1 test requirements exist and pass.
4. Every public function is typed and its docstring explains **why** it exists (R5.5).
5. No number it produces is fabricated, estimated, or hardcoded (R0.1).
6. If it puts context into a prompt, that context is charged to `BudgetLedger` first (R0.2).
7. Its owner can explain it, and what they rejected, without reading the code.
8. `docs/Memory.md` records what was decided and why (R9.2, R9.3).

---

## 7. Standing rules for four people working in parallel

- **Do not invent a shared type.** If you need a field on `Instance` or `Chunk` that does not
  exist, raise it — do not add it locally. Two people adding the same field differently is a day
  lost.
- **Do not import upward** (`Rules.md` R5.7). `common/` imports nothing from the project.
- **Small commits, meaningful messages** (R8.2). Four people rebasing over each other's
  thousand-line commits is avoidable pain.
- **Everyone commits from week 1** (R8.1). Commit history is the evidence of work distribution,
  and it is looked at.
- **Ask when ambiguous** (R1.4). A wrong assumption found in week 9 costs more than a question
  answered in week 3.
