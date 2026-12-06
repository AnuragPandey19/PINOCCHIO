# Week 1 Tasks — PINOCCHIO

**Issued:** Saturday 5 September 2026
**Due:** Saturday 12 September 2026
**For:** Manasvi, Harshita, Pankaj
**Read first:** `docs/PRD.md`, `docs/Rules.md` (§0 twice), and the section of `docs/Phases.md`
covering your phase. `docs/Work_Breakdown.md` says why your task is the one you got.

---

## Ground rules for this week

**1. Nobody writes production code this week.** `src/pinocchio/common/` — the shared data models,
the budget ledger, the token counter — does not exist yet. It is being built now. If three people
spend a week writing modules against three different guesses at what `Instance` and `Chunk` look
like, we spend the following week undoing it. So this week's work is deliberately the work that
does **not** depend on the foundation.

**2. Scratch code is fine. Scratch code goes in `notebooks/` or `scripts/`.** It will be thrown
away and rewritten properly in your phase. Do not put anything in `src/pinocchio/` this week.

**3. Do not invent a shared type.** If your investigation says `Instance` needs a field that
`Architecture.md` §4 does not list, write that down and raise it. Do not add it.

**4. Every number you report is measured.** Not estimated, not from a paper's abstract, not
"about". If you did not run it and see it, say so. This is `Rules.md` R0.1 and it starts now, not
when the experiments start.

**5. Your real deliverable is that you become the person who understands your area best.** Claude
can write code faster than any of us. It cannot sit in your viva. Each of these tasks was chosen
because it makes you the person in the room who actually knows the answer.

**How to hand back:** commit your files to the repo on a branch named `week1/<yourname>`, and send
Anurag a short message saying what you found and what surprised you. The surprises matter more
than the deliverable.

---

# Manasvi — `dataset/`, `tests/fixtures/`

**You are on the critical path. Phase 1 cannot start until this is answered, and every number the
project ever reports is computed on the data you build.**

Two open questions in `PRD.md` §10 are yours: **Q2** (is CI-Repair-Bench usable directly?) and
**Q3** (what is a realistic correct-to-overfitted ratio?). Neither is answerable by reading the
plan. Both block Phase 1.

### Task 1 — The class balance memo

`Phases.md` Phase 1 has required reading: **"Unveiling Practical Shortcomings of Patch Overfitting
Detection Techniques"** — paper `06_2026_Williams_...pdf` in `literature/Research Papers/`. It
documents how prior work in this area used unrealistic correct-to-overfitting ratios and what that
did to their reported accuracy.

Read it and write a one-page memo answering:

- What ratios did prior APCA work actually use?
- Why does an unrealistic ratio inflate reported accuracy? Explain the mechanism, not the
  conclusion.
- What ratio should PINOCCHIO declare, and **what evidence supports that number**?
- What happens to our headline result if we chose wrong?

This memo is what `Rules.md` R3.5 ("class balance is declared, never incidental") points at. The
declared ratio gets quoted in every results table and every figure caption for the rest of the
project. It needs a defensible reason behind it, and you are the person who will be asked for it.

### Task 2 — The CI-Repair-Bench survey

Download it into `data/raw/`. Leave it untouched — `Architecture.md` §7 says `data/raw/` is
unmodified downloads.

Then answer, with evidence from the actual files, not the paper:

| Question | Why it matters |
|---|---|
| How many instances are actually there? | The paper claims 567 CI-verified instances. Verify it. Papers and releases disagree more often than you would expect. |
| What is the exact schema? Every field, with one real example row printed out. | `dataset/builders/ci_repair_bench.py` is written against this. |
| **Does it contain incorrect/overfitted patches, or only correct ones?** | **This is the highest-risk question in the project.** If it only has correct patches, we have no negative class, and Phase 1 changes shape completely. Find out this week. |
| Can `gold_files` and `gold_functions` be derived from it? How exactly? | `Architecture.md` §4 requires both on every `Instance`. They are the ground truth for the retrieval metric (`PRD.md` G5). If they cannot be derived, that is a blocker. |
| How many instances are Python? How many distinct repositories? | Non-Python is out of scope (`PRD.md` N4). This tells us the real usable size. |
| What is the natural class balance in the raw data? | Compare against your Task 1 answer. If they disagree, that gap is a decision for Anurag. |

### Hand back

- `docs/dataset_survey.md` — the answers above, with real example rows pasted in
- `docs/class_balance_memo.md` — Task 1
- `data/raw/` populated (not committed — `Rules.md` R8.3)
- Scratch inspection code in `notebooks/`

### Done when

Someone who has not seen the dataset could write `dataset/builders/ci_repair_bench.py` from your
survey alone, and Anurag can state our target class balance and defend it.

### Do not do

Do not write `dataset/build.py` or any builder. Do not modify anything in `data/raw/`. Do not
decide the ratio alone — recommend it with evidence and let Anurag rule.

---

# Harshita — `indexing/`, `retrieval/`

**Phase 2 has four exit criteria that are measurements, not features.** You cannot pass them by
writing good code; you pass them by knowing numbers you have not yet measured. Get the numbers
now, on throwaway code, so that Phase 2 is implementation rather than discovery.

### Task 1 — Chunking spike

Get `tree-sitter` and `tree-sitter-python` working on your machine. Point them at one real,
medium-sized Python repository — pick one likely to appear in the dataset (`astropy`, `sympy` and
`django` all appear in SWE-bench; confirm with Manasvi when she has the repository list).

Produce function- and class-level chunks and report:

- How many chunks came out, and from how many files
- The distribution of chunk sizes **in tokens** — use `tiktoken` with encoding `cl100k_base`, which
  is our declared default (`Memory.md` D3). Report min, median, p90, max.
- How long chunking took

### Task 2 — Break it deliberately

Phase 2 exit criteria include *"syntactically broken files are handled without crashing (tested
explicitly)"*. Find out how tree-sitter fails **before** you write the real chunker. Feed it:

- a Python file with a genuine syntax error
- a file containing only comments, and an empty file
- a very large file (2,000+ lines)
- deeply nested classes, decorated functions, `async def`, nested functions, module-level code
  outside any function

For each: does it raise, return a partial tree, or silently produce nothing? Write down what
happens. That table becomes your Phase 2 test list.

### Task 3 — The outline saving, measured

Phase 2 exit criteria require *"`get_file_outline` costs measurably less than reading the file —
measured, recorded"*. On ten real files, measure both in tokens:

- full file content
- signatures and docstrings only

Report the ratio per file and the median. If the saving is small on real code, that is a finding
worth knowing now — `get_file_outline` is one of only three tools the agent gets, and its value is
this ratio.

### Task 4 — Embedding sanity check

Confirm `sentence-transformers` with `bge-small` actually runs on your machine, and time how long
it takes to embed 1,000 chunks. If it is slow or does not run, we need to know in week 3, not week 5.

### Hand back

- `docs/chunking_spike.md` — all four sets of numbers, plus the failure-mode table from Task 2
- Scratch code in `notebooks/` or `scripts/` — clearly named as a spike

### Done when

You can state, from memory, what our median chunk size is in tokens, how tree-sitter fails on
broken input, and what an outline actually saves.

### Do not do

**Do not write `indexing/chunker.py` or anything else in `src/pinocchio/`.** This is a spike; the
real chunker is written in Phase 2 against the `Chunk` model, which does not exist yet. There is a
genuine tension here with `Rules.md` R1.1 ("build only what the current phase specifies") — the
resolution is that your deliverable is a **measurement memo** and the code is scratch that gets
deleted. If Anurag rules otherwise, do Tasks 2–4 only.

---

# Pankaj — `evaluation/`, `cli/` (and `filter/`, if you take it)

**Everything the project reports passes through your code.** If `metrics.py` has a bug, every
number in the paper is wrong and nothing else in the project can detect it. So the first thing you
build is not the metrics — it is the thing that proves the metrics are right.

### Task 1 — Hand-compute the metric fixtures

`Rules.md` R6.1 requires *"metrics verified against hand-computed values on a small fixture"*.
Somebody has to produce that fixture, with the arithmetic shown. That somebody is you, and doing
it by hand is the point — it is how you find out that you and the library disagree about what
"precision" means on this problem.

**Verdict metrics.** Build a small table — 20 rows is plenty — of `(instance_id, true_label,
predicted_label, confidence)`. Include the awkward cases on purpose: a run with zero true
positives, a perfectly balanced set, a heavily skewed set, and one where a class is entirely
absent. Then compute **by hand, showing the working**: accuracy, precision, recall, F1, AUC.

Write down, explicitly: **which class is "positive"?** Is a correct patch the positive case, or an
overfitted one? Both are defensible; the numbers differ; and if this is left implicit, two of us
will read the same precision figure to mean opposite things. Pick one, justify it, and record it.

**Retrieval metrics.** Ten instances of `(gold_functions, retrieved_locations)` — as lists of
`"path.py::func"` strings. Include: an exact match, a partial match, a miss, an empty retrieval,
and one where the retriever returned far more than the gold set. Hand-compute precision and recall
for each. Decide and record how a retrieval of 20 chunks containing 1 of 2 gold functions scores.

### Task 2 — The run record schema

`Architecture.md` §7 names four files under `experiments/runs/<run_id>/` but does not specify their
contents. Write the schema, on paper, before any code exists:

- What exactly is in `metrics.json`?
- **What goes into the config hash?** This one matters. `Memory.md` D3 requires the tokenizer name
  to be in it — because when we switch tokenizers in Phase 4, every prior cost number becomes
  incomparable and the hash must make that visible rather than silent. What else has that property?
- What is the `run_id` format? It appears in CLI output (`Design.md` §3.1) and must be sortable and
  unambiguous.
- How is an errored instance recorded, so that `Rules.md` R3.6 holds — counted in the denominator,
  never silently skipped?

### Task 3 — The CI workflow

Write `.github/workflows/ci.yml`: `ruff`, `mypy`, `pytest` on push. It is a Phase 0 exit
criterion, it depends on nothing else, and it is in your lane. It will fail until there is code to
run — that is fine and expected.

### Task 4 — Own the Windows install check

`Memory.md` D2 requires that `pip install -e .` works in a clean virtual environment **on a Windows
machine**, not only in Claude's Linux container. Nobody was assigned this. Take it: when Phase 0
lands, you run it on Windows from a clean venv and report the result verbatim, including the
failure if it fails.

### Hand back

- `tests/fixtures/metrics_gold.csv` and `tests/fixtures/retrieval_gold.csv`
- `docs/metrics_hand_computed.md` — the arithmetic, and the positive-class decision with its reason
- `docs/run_record_schema.md`
- `.github/workflows/ci.yml`

### Done when

`evaluation/metrics.py` can be checked against your fixture the day it is written, and a
disagreement between your hand arithmetic and the code is a real bug rather than an argument.

### Do not do

Do not write `metrics.py`, `harness.py` or any CLI command. Do not compute the fixture values with
scikit-learn — that defeats the entire purpose. Hand arithmetic, working shown.

---

## What Anurag is doing in parallel

Creating the repo and getting all four of you onto it; resolving the compute decision (paid API vs
local GPU vs hybrid — `Memory.md` B1); ruling on the two unowned modules; and building Phase 0
foundation with Claude, so that `common/` exists by the time this week's work comes back.

By 12 September the intended state is: `common/` frozen, three unblocking questions answered, and
Phases 1, 2 and 3 able to start in parallel instead of in a queue.
