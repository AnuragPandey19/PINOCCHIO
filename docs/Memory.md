# Memory — PINOCCHIO

**Working state file.** Read at the start of every development session (`Rules.md` R9.1),
updated at the end of every session (R9.2). Current, not comprehensive — prune what is stale.

---

## Current position

| Field | Value |
|---|---|
| **Phase** | 0 — Foundation |
| **Status** | Starting. Documents read, nothing built. |
| **Last updated** | 2026-08-21 |
| **Repository state** | Empty directory tree only: `src/pinocchio/{agent,cli,common,dataset,evaluation,filter,indexing,retrieval}`, `tests/{unit,integration,fixtures}`, `data/{raw,processed,cache}`, `experiments/{configs,figures,results,runs}`, `scripts/`, `notebooks/`. No source files. No `pyproject.toml`. **No git repository initialised.** |

---

## Completed

Nothing. Phase 0 has not begun.

Documents read this session: `PRD.md`, `Architecture.md`, `Rules.md`, `Phases.md`, `Design.md`.

---

## Decisions

None recorded yet.

---

## Blockers and open questions

| # | Item | Blocks | Status |
|---|---|---|---|
| B1 | **Model provider undecided** — paid API vs local GPU (Ollama) vs hybrid. Needs: confirmed lab GPU access + VRAM, and whether international card payment works. | Phase 4 | Open. Blocks nothing in Phases 0–3. |
| B2 | **Tokenizer choice is entangled with B1.** `Rules.md` R3.1 requires exact counts from *the model's own tokenizer*, but Phase 0 must ship `common/tokens.py` before the model is chosen. Choosing tiktoken now and a local model later would silently invalidate every cost number measured in Phases 0–3. | Phase 0 build | Open — raised with Anurag 2026-08-21. |
| B3 | **No git repository, and no CI.** Phase 0 exit criteria require CI (ruff + mypy + pytest on push) and commits from both team members. Repo not created; GitHub name availability for "pinocchio" never verified. | Phase 0 exit | Open — raised with Anurag 2026-08-21. |
| B4 | **Where the code is authored, run and tested is undefined.** Three candidate environments exist (Anurag's Windows machine, the Claude cloud container, the desktop bridge VM) and they do not share a filesystem. Exit criterion "`pip install -e .` succeeds from a clean venv" needs a named environment to be true in. | Phase 0 exit | Open — raised with Anurag 2026-08-21. |

Environment facts established 2026-08-21 (measured, not assumed):

- Cloud container: Python 3.11.15, PyPI reachable. Matches the `Architecture.md` §8 target of Python 3.11.
- Desktop bridge VM: Python 3.10.12, **no network access** — cannot `pip install`. Usable for file edits and stdlib-only checks, not for dependency installs or test runs.

---

## What did not work

Nothing attempted yet.

---

## Next step — Phase 0 build list (`Phases.md`)

1. `pyproject.toml`, pinned `requirements.txt`, `.gitignore`, `.env.example`
2. `src/pinocchio/common/models.py` — `Instance`, `Chunk`, `EvidenceStep`, `Verdict` (`Architecture.md` §4)
3. `src/pinocchio/common/errors.py` — `BudgetExceeded`, `IndexNotBuilt`, `InstanceMalformed`, `ToolExecutionError`
4. `src/pinocchio/common/tokens.py` — exact token counting (**pending B2**)
5. `src/pinocchio/common/ledger.py` — `BudgetLedger`
6. `src/pinocchio/common/cache.py` — diskcache wrappers
7. `src/pinocchio/common/logging.py` — structured logging
8. `src/pinocchio/config.py` — pydantic-settings, all configuration in one place
9. `src/pinocchio/cli/main.py` — typer app; `pinocchio --version` works
10. `tests/fixtures/` — synthetic repository, ≥3 correct and ≥3 overfitted patches
11. CI: ruff + mypy + pytest on push (**pending B3**)

### Phase 0 exit criteria — none met yet

- [ ] `pip install -e .` succeeds from a clean virtual environment
- [ ] `pinocchio --version` prints a version
- [ ] `BudgetLedger` fully tested: overspend raises, charging exactly to zero succeeds, history accurate
- [ ] Token counting verified against a known string with a known count
- [ ] `ruff` and `mypy` pass clean
- [ ] Fixture repository exists with ≥3 correct and ≥3 overfitted patches
- [ ] Both team members have committed

### Do not build in Phase 0

Anything touching a real dataset. Any indexing. Any model call.
