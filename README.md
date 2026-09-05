# PINOCCHIO

**Budget-aware verification of AI-generated code patches.**

An overfitted patch is a patch that lies: it passes every test it was given while
leaving the real defect in place. PINOCCHIO catches the lie — and reports exactly
what the verdict cost in tokens.

The research question the project exists to answer: **how much context does a patch
verifier actually need?**

> **Status: Phase 0 of 8 (Foundation).** The shared primitives and the test fixtures
> exist. There is no dataset, no indexing, no model access and no verifier yet.
> `docs/Memory.md` is the current state of play and is the first thing to read.

---

## Setup

Requires **Python 3.11**.

```bash
python3.11 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
pinocchio --version
```

One extra step is needed before token counting works. tiktoken does not ship its
vocabulary in the wheel — it downloads it on first use — so fetch and verify it
once per machine:

```bash
python scripts/fetch_tokenizer.py
```

That verifies the file's SHA-256 against the hash tiktoken itself expects, writes it
to `data/cache/tiktoken/`, and prints the `TIKTOKEN_CACHE_DIR` line to set. Until
that is done, the tokenizer tests skip.

## Checks

All three must pass before anything is committed (`docs/Rules.md` R5.2, R6.1):

```bash
ruff check .
mypy
pytest
```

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
