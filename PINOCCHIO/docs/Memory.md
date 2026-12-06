# Memory — PINOCCHIO

**Working state file.** Read at the start of every development session (`Rules.md` R9.1),
updated at the end of every session (R9.2). Current, not comprehensive — prune what is stale.

---

## Current position

| Field | Value |
|---|---|
| **Phase** | 0 — Foundation |
| **Status** | **Built and verified.** 5 of 7 exit criteria objectively met, 2 outstanding (see below). Not yet pushed to GitHub — see B3. |
| **Last updated** | 2026-09-05 |
| **Repository** | https://github.com/AnuragPandey19/PINOCCHIO |

### Verified 2026-09-05 in the cloud container (Python 3.11.15)

```
ruff check .        All checks passed!
mypy                Success: no issues found in 24 source files
pytest              152 passed, 4 skipped in 3.36s
pinocchio --version pinocchio 0.1.0
pip install -e .    clean venv from a pristine copy — INSTALL OK
coverage            99% overall; ledger.py, models.py, tokens.py, errors.py,
                    cache.py, logging.py all at 100%
```

The 4 skips are the `cl100k_base` token-count tests. See B7 — they are the reason
one exit criterion is not yet met, and they are skipped loudly rather than quietly.

### Schedule reality check

Planning documents are dated **17 Aug 2026**; today is **5 Sep 2026**. Phase 0 was
scheduled for the first half of week 1 and is landing in week 3. The cut order in
`Phases.md` ("If the schedule slips") should be treated as live, not hypothetical.
See `Work_Breakdown.md` §3 for the three overlaps that recover most of the loss.

---

## Team and ownership

Four people. `Phases.md` corrected 2026-09-04; `PRD.md` §9 and `Rules.md` R8.1 still say two.

| Owner | Modules |
|---|---|
| **Anurag** | `agent/`, `verifiers/`, **`common/`, `config.py`** |
| **Harshita** | `indexing/`, `retrieval/` |
| **Pankaj** | `evaluation/`, `cli/`, **`filter/`** |
| **Manasvi** | `dataset/`, `tests/fixtures/` |

`common/`, `config.py` and `filter/` were unowned; Anurag agreed the recommended
assignments on 2026-09-04. `adapters/` stays unassigned — first thing cut.
Full detail, handoff contracts and definition of done: `docs/Work_Breakdown.md`.

---

## Decisions

| # | Decision | Reasoning | Date |
|---|---|---|---|
| **D1** | **GitHub is the single source of truth.** Claude clones into the cloud container, installs, runs tests and pushes there; the team pulls to Windows. | Three filesystems that do not share files. Without one authority, "which copy is real" becomes a daily question. **Partially blocked — see B3.** | 2026-09-04 |
| **D2** | **"Clean venv install works" must be true in the cloud container *and* on one Windows machine.** Windows check owned by Pankaj. | The container is Linux; the team develops on Windows. An install that only works on Linux fails the team on day one. | 2026-09-04 |
| **D3** | **tiktoken `cl100k_base` is the default tokenizer, behind a swappable interface.** Name recorded in the config hash and on every `Chunk`. Re-index when the model is chosen in Phase 4. | R3.1 wants the model's own tokenizer, but `tokens.py` ships in Phase 0 and the provider is undecided. Recording the name makes a later change visible instead of silently producing incomparable numbers. | 2026-09-04 |
| **D4** | **The fixture repository has a real pytest suite, and the overfitted patches genuinely pass it.** | Otherwise "overfitted" is a string in a metadata field and Phases 3 and 5 are validated against nothing. | 2026-09-04 |
| **D5** | **Team is four**; `Phases.md` exit criteria updated to match. | Original documents assumed two people. | 2026-09-04 |
| **D6** | **Work split written down** — `Work_Breakdown.md` and `Tasks_Week_2026-09-05.md`. | Four people, sequential phases, and an unbuilt foundation. Week 1 is deliberately the work that does not depend on `common/`. | 2026-09-05 |
| **D7** | **The tokenizer vocabulary is fetched and SHA-256-verified by `scripts/fetch_tokenizer.py`, into `data/cache/tiktoken/`.** | Discovered while building: tiktoken does **not** ship its vocabulary in the wheel — it downloads it from `openaipublic.blob.core.windows.net` on first use. That makes token counting network-dependent, and makes every cost number depend on a file nobody verified. The script pins it against the hash tiktoken itself expects, so an altered file is refused rather than silently used. | 2026-09-05 |
| **D8** | **The fixture uses hidden tests to separate correct from overfitted.** Each bug has a visible suite (given to the patch author) and a hidden suite (not given). Correct patches pass both; overfitted patches pass the visible suite and fail the hidden one. | This is what makes D4 checkable by running something rather than by trusting a label. `tests/unit/test_fixtures.py` asserts all three properties, including that the unpatched repository genuinely fails. | 2026-09-05 |
| **D9** | **Patches are stored as complete replacement files, not diffs**; the unified diff for `Instance.patch_diff` is generated with `difflib` at load time. | Applying a patch becomes a file copy — no `patch` binary, no diff library, identical on Windows and Linux — and the diff can never drift out of sync with the files, because there is only one source of truth. | 2026-09-05 |

---

## Environment

Measured, not assumed.

| Environment | Python | Network | Role |
|---|---|---|---|
| **Cloud container** (Claude) | 3.11.15 | PyPI ✅, github.com ✅ (read), `openaipublic.blob.core.windows.net` ❌, huggingface.co ❌ | Build and test environment. Ephemeral, re-cloned each session — so every session is a clean-checkout test. |
| **Desktop bridge VM** | 3.10.12 | none | File edits only. Cannot `pip install`, cannot run the suite. |
| **Windows machines** (the team) | TBC | ✅ | Where D2's second install check happens, and where `scripts/fetch_tokenizer.py` can actually run. |

---

## Blockers and open questions

| # | Item | Blocks | Status |
|---|---|---|---|
| **B1** | **Model provider undecided** — paid API vs local GPU (Ollama) vs hybrid. Needs confirmed lab GPU access + VRAM, and whether international card payment works. | Phase 4 | Open. Resolving it triggers a re-index (D3). Given the schedule slip, decide earlier than Phase 4 — GPU provisioning is a procurement delay, not a coding one. |
| **B3** | **Claude cannot push to the repo.** Verified 2026-09-05: clone works, push is refused by the session's git proxy — *"AnuragPandey19/PINOCCHIO is not in this session's authorized repository set"*. Fix: add the repository to the session's sources. Until then Phase 0 reaches GitHub by a human committing from Windows. | D1 | **Open — Anurag.** |
| **B5** | **Windows clean-install check** (D2). Owner: Pankaj, week-1 brief Task 4. | Phase 0 exit | Assigned, not yet run. |
| **B6** | **Sequential phases vs parallel ownership.** `Work_Breakdown.md` §3 proposes three overlaps; the third — writing `agent/loop.py` against a mock `LLMClient` during Phase 4, which `Rules.md` R6.3 permits since it mandates mocked model calls anyway — **conflicts with `Phases.md` "do not build yet"** and needs an explicit ruling. | Weeks 5–9 load balance | Open — Anurag rules. |
| **B7** | **`cl100k_base` cannot be loaded in the cloud container.** tiktoken downloads its vocabulary from a host blocked by that environment's egress policy. Four token tests skip, and the Phase 0 exit criterion *"token counting verified against a known string with a known count"* is therefore only **partially** met. Fix: run `python scripts/fetch_tokenizer.py` on a networked machine, then re-run `pytest tests/unit/test_tokens.py`. | Phase 0 exit | **Open — needs one command run on Windows.** |
| **B8** | **`PRD.md` §9 and `Rules.md` R8.1 still say the team is 2 people.** Out of scope of the instruction that fixed `Phases.md`. | Nothing | Flagged, awaiting go-ahead. |

---

## What did not work

- **Assuming tiktoken is self-contained.** It is not; the vocabulary is a runtime
  download. Cost about twenty minutes to diagnose and produced D7. Anyone setting
  up a new machine hits this — the README now says so up front.
- **Running the whole toy-repo suite as one "visible suite".** The fixture packs
  three independent bugs into one repository, so a patch for one leaves the other
  two failing and every patch looked broken. The visible suite is now scoped per
  bug, via `visible_tests` in the manifest.
- **Asserting that the unpatched repository also fails the hidden tests.** It does
  not, for `bug01`: those hidden tests check that genuine errors still propagate,
  which the buggy code does — its overfitted patch fails them by *introducing* a
  bare `except`, not by leaving the old bug in place. Two distinct kinds of
  overfitting, both worth keeping. The assertion was removed rather than the
  hidden tests weakened; the reasoning is recorded in `test_fixtures.py`.
- **`ToolExecutionError(args=...)`.** `BaseException.args` already exists and is a
  tuple; shadowing it breaks `repr()` and pickling. The field is `tool_args`.
- **ruff N818 vs `Rules.md` R4.4.** N818 wants every exception name to end in
  "Error"; R4.4 names them `BudgetExceeded`, `IndexNotBuilt`, `InstanceMalformed`.
  The specification wins — N818 is ignored for `errors.py` only, with the reason
  written into `pyproject.toml`.

---

## Phase 0 — exit criteria

| # | Criterion | Status |
|---|---|---|
| 1 | `pip install -e .` succeeds from a clean virtual environment | ✅ cloud container · ⬜ Windows (B5) |
| 2 | `pinocchio --version` prints a version | ✅ `pinocchio 0.1.0` |
| 3 | `BudgetLedger` fully tested — overspend raises, exact-to-zero succeeds, history accurate | ✅ 100% line coverage, 25 tests |
| 4 | Token counting verified against a known string with a known count | ⚠️ **partial** — verified against a hand-built encoding whose vocabulary is defined in the test; `cl100k_base` blocked by B7 |
| 5 | `ruff` and `mypy` pass clean | ✅ both |
| 6 | Fixture repository, ≥3 correct and ≥3 overfitted patches | ✅ 3 bugs × 2 patches, all six property-tested |
| 7 | All four team members have committed | ⬜ **outstanding** |

Also outstanding, and deliberately not built by Claude: `.github/workflows/ci.yml`
is Pankaj's week-1 Task 3.

---

## What was built in Phase 0

```
pyproject.toml · requirements.txt (pinned) · .gitignore · .env.example · README.md
src/pinocchio/__init__.py            version
src/pinocchio/config.py              pydantic-settings, frozen, extra="forbid"
src/pinocchio/common/errors.py       PinocchioError + the four domain errors
src/pinocchio/common/models.py       Instance · Chunk · EvidenceStep · Verdict
src/pinocchio/common/tokens.py       TokenCounter protocol + TiktokenCounter
src/pinocchio/common/ledger.py       BudgetLedger
src/pinocchio/common/cache.py        content_key + ContentCache
src/pinocchio/common/logging.py      KeyValueFormatter + log_event
src/pinocchio/cli/main.py            typer app, --version only
scripts/fetch_tokenizer.py           fetch + SHA-256 verify the vocabulary (D7)
tests/fixtures/                      toy_repo · patches · hidden · manifest.json
tests/unit/                          7 test modules, 152 tests
```

Two deliberate additions beyond the Phase 0 build list, both declared:

- **`README.md`** — `pyproject.toml` references it, and D2's Windows check needs
  installation instructions to exist. Phase 8 replaces it with the real one.
- **`scripts/fetch_tokenizer.py`** — forced by D7; without it `common/tokens.py`
  does not work on a fresh machine.

Deviations from `Architecture.md` §4, both recorded above: `Chunk.tokenizer` (D3)
and `Verdict.layer_resolved` as a `Literal` so mypy catches a typo that would
otherwise show up as a missing row in a results table.

---

## Next step

1. **Anurag** — add the repo to the session's authorized sources (B3), or commit
   Phase 0 from Windows; rule on B6; decide B1 earlier than planned.
2. **Pankaj** — run `scripts/fetch_tokenizer.py` and `pytest tests/unit/test_tokens.py`
   on Windows to close B7, plus the clean-install check (B5) and `ci.yml`.
3. **All four** — commit, to close exit criterion 7.
4. Then Phase 1 (Manasvi, dataset) and Phase 2 (Harshita, indexing) start in
   parallel, per `Work_Breakdown.md` §3.1.

### Do not build yet

Phase 1's "do not build": any verifier, any indexing, any model call.
