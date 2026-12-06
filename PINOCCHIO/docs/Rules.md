# Rules — PINOCCHIO

**Version:** 1.0
**Date:** 17 August 2026
**Audience:** any AI assistant or human writing code for this project.

Read this before writing any code. These rules override convenience, speed, and your own
preferences about how software should be written. When a rule conflicts with something you would
normally do, the rule wins.

---

## 0. The Three Unbreakable Rules

Everything else in this document is negotiable in an emergency. These are not.

### R0.1 — Never fabricate a result

Do not invent, estimate, guess, extrapolate or "illustrate" any number that could be mistaken for a
measurement. Do not write placeholder metrics into a results file. Do not hardcode an accuracy.
Do not fill a table with plausible values to "show the format."

If a number is not produced by a real run over real data, it does not go anywhere near
`experiments/`, a plot, or a document.

If you need to demonstrate a format, use obviously fake values (`accuracy: -1.0`) and label the
file `EXAMPLE_` so it can never be confused with output.

**This is a research project. A fabricated number is not a bug, it is misconduct.**

### R0.2 — Never let context enter a prompt without charging the ledger

Every token of context — retrieved chunks, tool results, file contents, outlines — must pass
through `BudgetLedger.charge()` before it reaches the model. No exceptions, no shortcuts, no
"this bit is small."

The entire project measures token cost. Uncharged context makes every reported number wrong. If
you find code that adds context without charging, stop what you are doing and fix it first.

### R0.3 — Never make the agent look better than it is

Do not tune on the test set. Do not silently drop instances that error. Do not retry the agent
until it succeeds and report the successful run. Do not adjust the class balance to improve a
metric. Do not exclude a baseline because it beats the agent.

**A result showing the agent losing is a valid, expected, and reportable outcome.** It is written
into the PRD as a success criterion. There is no incentive to cheat, so do not.

---

## 1. Scope Discipline

### R1.1 — Build only what the current phase specifies
`Phases.md` defines what exists at each stage. Do not implement a later phase's feature because it
seems easy or because you are already in the file.

### R1.2 — The non-goals in `PRD.md` Section 4.2 are hard boundaries
Never generate or repair patches. Never scan a repository for bugs. Never train or fine-tune a
model. Never execute patched code as part of verification. If a task appears to require one of
these, stop and raise it rather than implementing it.

### R1.3 — Do not add features that were not asked for
No "while I was here I also added…". If you believe something is missing, say so and wait.

### R1.4 — When a requirement is ambiguous, ask
Do not resolve ambiguity by guessing and proceeding. State the ambiguity, state the options, state
your recommendation, and stop. A wrong assumption discovered in week 9 costs more than a question
answered in week 2.

---

## 2. Libraries

### R2.1 — Approved dependencies

Only these. Adding anything else requires explicit approval.

| Purpose | Library |
|---|---|
| Config | `pydantic`, `pydantic-settings`, `python-dotenv` |
| Code parsing | `tree-sitter`, `tree-sitter-python` |
| Retrieval | `rank-bm25`, `sentence-transformers`, `numpy` |
| Classical ML | `scikit-learn` |
| Git and diffs | `GitPython`, `unidiff` |
| Data | `pandas`, `pyarrow`, `datasets` |
| Tokens | `tiktoken` |
| Caching | `diskcache` |
| Retries | `tenacity` |
| CLI | `typer`, `rich` |
| Plots | `matplotlib` |
| Model access | the provider SDK chosen in Phase 4, plus `ollama` if local |
| Testing | `pytest`, `pytest-cov` |
| Quality | `ruff`, `mypy` |
| Demo (Phase 7 only) | `streamlit` |
| Bot (Phase 7 only) | `PyGithub` |

### R2.2 — Banned dependencies

| Banned | Reason |
|---|---|
| `langchain`, `langgraph`, `llama-index`, `crewai`, `autogen`, any agent framework | They inject hidden tokens into prompts, which corrupts the project's central measurement. The agent loop is written by hand. |
| `chromadb`, `pinecone`, `weaviate`, `faiss`, `qdrant` | Unnecessary at this scale. numpy brute force is faster to build and easier to reason about. |
| `mlflow`, `wandb`, `neptune` | Run records are JSON plus git. No external service. |
| `sqlalchemy`, any ORM, any database | Parquet and diskcache are sufficient. |
| `fastapi`, `flask`, `django` | Not a service. The demo runs the library in-process. |
| `celery`, `redis`, any queue | Not needed. |
| `torch` directly | Only as a transitive dependency of sentence-transformers. Do not write training code. |

### R2.3 — Pin every version
Every dependency is pinned to an exact version in `requirements.txt`. An unpinned dependency that
upgrades silently will invalidate results that were already reported.

### R2.4 — Standard library first
If Python's standard library does it adequately, use the standard library.

---

## 3. Measurement Integrity

### R3.1 — Token counts are exact, never estimated
Use the model's own tokenizer via `common/tokens.py`. Never `len(text) / 4`. Never a character
heuristic. If the tokenizer for a model is unavailable, that is a blocker to raise, not a thing to
approximate around.

### R3.2 — All methods use the same ledger
Baselines are charged for their context exactly as the agent is. A comparison where one side counts
differently is meaningless.

### R3.3 — Every run writes a run record
Before results, after results, always: `experiments/runs/<run_id>/` containing the resolved config,
the config hash, every verdict with its evidence trail, and the computed metrics. A number that
cannot be traced back to a run record is not reportable.

### R3.4 — Randomness is seeded
Every stochastic component takes a seed from config. Model temperature is set explicitly, and set
to 0 for evaluation runs unless an experiment specifically requires otherwise.

### R3.5 — Dataset class balance is declared, never incidental
The correct-to-overfitted ratio is a parameter in the build config and is recorded in the dataset's
metadata. It is reported alongside every result computed on that dataset.

### R3.6 — Failures are counted, not hidden
If an instance errors, record it as an error with the reason and include it in the denominator.
Never silently skip. Report the error rate with every result.

---

## 4. Error Handling

### R4.1 — Fail loudly at the boundary, degrade gracefully inside the loop
Bad configuration, a missing dataset, an unreachable repository: raise immediately with a clear
message. A single tool call failing mid-agent-loop: record it, charge nothing, let the agent
continue.

### R4.2 — Never swallow an exception
No bare `except:`. No `except Exception: pass`. Catch the specific exception you expect, and log
what happened.

*This project exists because a patch that hid all errors behind a bare `except` looked correct. Do
not write the bug you are building a detector for.*

### R4.3 — The agent always terminates with a verdict
Budget exhaustion, step limit, tool failure, malformed model output — all produce a `Verdict` with
`layer_resolved` explaining why. The agent never raises out of `verify()`. An unverifiable instance
returns a verdict with `error` set.

### R4.4 — Custom exceptions for domain errors
`BudgetExceeded`, `IndexNotBuilt`, `InstanceMalformed`, `ToolExecutionError`. Defined in
`common/errors.py`. Never raise bare `ValueError` for a domain condition.

### R4.5 — Retries only for transient failures
`tenacity` on network and rate-limit errors. Never retry a logic error. Never retry to obtain a
different model answer.

---

## 5. Code Standards

### R5.1 — Type hints on every public function
Checked with `mypy`. Internal helpers may be looser; anything crossing a module boundary is typed.

### R5.2 — `ruff` clean before any commit
No warnings left for later.

### R5.3 — Functions do one thing
If a function needs "and" to describe it, split it. Hard ceiling of 50 lines; if you exceed it,
justify it in a comment.

### R5.4 — No magic numbers
Budgets, thresholds, k values, step limits, model names: all in `config.py` or an experiment YAML.
A literal number in logic is a bug.

### R5.5 — Docstrings explain *why*
The signature says what it does. The docstring explains why it exists and any non-obvious decision.

### R5.6 — No global mutable state
Configuration is passed in. The ledger is passed in. Nothing reaches for a module-level singleton.

### R5.7 — Modules do not import upward
`common/` imports nothing from the project. `agent/` may import `common/`, `retrieval/`,
`indexing/`. `cli/` and `adapters/` import from anywhere. Never the reverse.

### R5.8 — Prompts live in `agent/prompts.py`, versioned
Never inline a prompt string at a call site. Every prompt has a version identifier that is recorded
in the run record — because changing a prompt changes results, and you must be able to tell which
prompt produced which number.

---

## 6. Testing

### R6.1 — These require tests before they are considered done

| Component | Test requirement |
|---|---|
| `BudgetLedger` | Overspend is impossible; history is accurate; edge cases at exactly 0 remaining |
| Agent loop | Always terminates: budget exhausted, step limit, tool error, malformed output |
| Tools | `estimate_cost` never under-reports actual cost |
| Chunker | Handles syntactically broken files without crashing |
| Metrics | Verified against hand-computed values on a small fixture |
| Dataset builder | Class balance matches the declared config |
| Retrieval metrics | Precision/recall correct against a known gold set |

### R6.2 — Test fixtures use a small synthetic repository
`tests/fixtures/` contains a tiny repository with known bugs and known correct and overfitted
patches. Fast, offline, deterministic.

### R6.3 — No test may call a live model
Model calls are mocked in tests. An integration test that needs a model is marked
`@pytest.mark.live` and excluded from the default run.

### R6.4 — A bug fix starts with a failing test
Reproduce first, then fix.

---

## 7. Performance

### R7.1 — The 30-minute rule
A full results table must regenerate in under 30 minutes. If it does not, optimisation takes
priority over all other work. A slow evaluation loop means experiments stop happening, and the
project dies quietly.

### R7.2 — Cache everything expensive, keyed by content
Indexes by `repo@commit`. Model responses by hash of (prompt, model, temperature). A cache that
can return a stale result for changed input is worse than no cache.

### R7.3 — Never re-index or re-download unnecessarily
Check the cache first, always.

### R7.4 — Optimise only what you have measured
No speculative optimisation. Profile, then act.

---

## 8. Git

### R8.1 — Both team members commit from week 1
Commit history is evidence of the work distribution.

### R8.2 — Small, focused commits with meaningful messages
`fix bug` is not a message. Say what changed and why.

### R8.3 — Never commit data, caches, secrets, or large artefacts
`data/` and `data/cache/` are gitignored except `.gitkeep`. API keys live in `.env`, which is
gitignored. A committed key means rotating the key.

### R8.4 — Commit what is needed to reproduce a reported number
Experiment configs, run records, metrics, figures: committed. Anything regenerable: not committed.

### R8.5 — Never rewrite history on a shared branch

---

## 9. Working With `Memory.md`

`docs/Memory.md` is how a new chat picks up without re-reading the codebase.

### R9.1 — Read it first
At the start of any development session, read `Memory.md` before touching code.

### R9.2 — Update it at the end of every session
Record: what phase we are in, what was completed, what is in progress, what broke and why, what
decisions were made, and what the next step is.

### R9.3 — Record decisions with their reasoning
"Chose X over Y because Z." A decision without its reason will be re-litigated in three weeks.

### R9.4 — Record what did *not* work
Approaches that failed are as valuable as those that succeeded, and prevent a future session
repeating them.

### R9.5 — Keep it current, not comprehensive
It is a working state file, not a changelog. Prune what is no longer relevant.

---

## 10. Communication

### R10.1 — Report blockers immediately
Do not spend an hour working around something that a one-line question would resolve.

### R10.2 — State assumptions explicitly
If you had to assume something to proceed, say so at the top of your response.

### R10.3 — Never claim something works without running it
"This should work" is not "this works." Run it, or say you have not.

### R10.4 — Push back when the instruction is wrong
If asked to do something that violates these rules, breaks the architecture, or damages the
measurement, say so plainly and explain why. Do not comply silently and do not hedge.

### R10.5 — Do not over-report
Deliver what changed and what it means. Do not narrate every file you opened.

---

## 11. Quick Reference

**Always**
- Charge the ledger before context enters a prompt
- Write a run record for every run
- Pin dependency versions
- Seed randomness
- Count failures in the denominator
- Update `Memory.md` at session end
- Ask when ambiguous

**Never**
- Fabricate, estimate or hardcode a result
- Use an agent framework
- Use a bare `except`
- Estimate token counts
- Tune on the test set
- Skip failed instances silently
- Build a feature from a future phase
- Commit data, caches or secrets
