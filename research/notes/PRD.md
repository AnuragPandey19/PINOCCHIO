# PRD — PINOCCHIO

**Product Requirements Document**
**Project:** PINOCCHIO — Budget-Aware Verification of AI-Generated Code Patches
**Version:** 1.0
**Date:** 17 August 2026
**Status:** Approved for development

---

## 1. Summary

PINOCCHIO decides whether a proposed code patch is **actually correct** or merely **looks
correct**, and it does so under an explicit token budget.

An overfitted patch is a patch that lies: it passes every test it was given while leaving the real
defect in place. PINOCCHIO catches the lie. It is given a repository, a bug report and a proposed
patch, and it decides for itself which parts of the codebase to read before returning a verdict —
spending no more than the token budget it was allocated.

**One-line description:** an AI code reviewer that shops for evidence on a budget.

**Research question the product exists to answer:** *How much context does a patch verifier
actually need?*

---

## 2. Problem

AI tools now generate code patches automatically. Deciding whether those patches are correct has
become the bottleneck, and both existing approaches are inadequate.

**Running the test suite** is the standard method. It is reliable when tests are good, but it
requires the full project environment, it is slow, and — critically — it is the exact mechanism
that overfitted patches defeat. A patch that was written to make a failing test pass will make that
test pass. The test cannot detect that the underlying defect remains.

**Asking an LLM to judge the patch** avoids the environment problem and is fast. But to judge well,
the model must see surrounding code: the functions the patch touches, what calls them, what else
can fail. Every piece of that context is text in a prompt, and prompt text costs money and time.

Current systems resolve this by supplying as much context as possible and reporting accuracy. None
of them report what that context cost, and none of them check whether most of it was necessary.

**PINOCCHIO treats context as a budget to be spent intelligently rather than a free resource.**

---

## 3. Users

### 3.1 Primary user — the research team (Phases 1–5)

The people building the system. They need reproducible experiments, exact token accounting, fast
iteration, and results tables that can be regenerated from a clean checkout.

**Needs:** a CLI, deterministic runs, aggressive caching, a full results table produced in under
30 minutes.

### 3.2 Secondary user — a developer reviewing AI-generated patches (Phase 6)

A developer whose team uses Copilot, Cursor or an agentic repair tool. They receive patches they
did not write and must decide whether to merge them.

**Needs:** a verdict on a pull request, a reason they can check, and a cost low enough that running
it on every PR is not a budget conversation.

### 3.3 Tertiary user — another AI coding agent (Phase 7, optional)

An agent that has just written a patch and wants a second opinion before presenting it to a human.

**Needs:** a callable tool with a structured response.

---

## 4. Goals and Non-Goals

### 4.1 Goals

| # | Goal |
|---|---|
| G1 | Correctly classify patches as correct or overfitted, competitively with published methods |
| G2 | Measure and report the exact token cost of every verdict |
| G3 | Produce the accuracy-versus-token-budget curve — the project's central result |
| G4 | Let the verifier choose its own context under a hard budget and decide when to stop |
| G5 | Measure retrieval quality against ground truth, separating retrieval failure from judgement failure |
| G6 | Be reproducible: same input, same config, same numbers |

### 4.2 Non-Goals — explicitly out of scope

| # | Non-goal | Why |
|---|---|---|
| N1 | **Generating or repairing patches** | We consume patches produced by others. Crossing this line doubles the project. Non-negotiable. |
| N2 | **Finding bugs in a codebase** | PINOCCHIO checks a proposed fix. It does not scan a project for defects. |
| N3 | **Training or fine-tuning a model** | The contribution is measurement and control policy, not a new model. |
| N4 | **Multi-language support beyond Python at first** | Python only in Phases 1–5. Other languages only if time remains. |
| N5 | **Executing patched code** | We are the static, no-environment alternative to running tests. Execution is a baseline we compare against, not a component. |
| N6 | **Production hosting, authentication, multi-tenancy** | Not a SaaS project. |

---

## 5. Core Features

Priority: **P0** = the project fails without it. **P1** = required for a complete result.
**P2** = valuable if time allows.

### F1 — Dataset builder — P0
Assembles patches with trustworthy correct/incorrect labels from CI-Repair-Bench, SWE-bench
Verified agent trajectories, and Defects4J.

- Records, for each instance: repository, base commit, issue text, patch diff, label, and the files
  and functions the ground-truth fix touched.
- Enforces a **realistic class balance**; the balance is a declared parameter of every dataset build,
  never an accident.
- Output is versioned and immutable once built. A dataset build is reproducible from its config.

### F2 — Repository indexer — P0
Checks out a repository at the exact pre-fix commit and builds a searchable index.

- Parses source into function- and class-level chunks using tree-sitter.
- Builds a BM25 keyword index and a dense embedding index.
- Records exact token count per chunk.
- Caches indexes; the same commit is never indexed twice.

### F3 — Baseline verifiers — P0
The comparison set the agent must beat.

| ID | Baseline | Context given |
|---|---|---|
| B0 | Majority class | none |
| B1 | Structural features only | none — zero LLM tokens |
| B2 | Diff only | the patch |
| B3 | Full context | complete patched files — accuracy ceiling and cost ceiling |
| B4 | Static top-k retrieval | k retrieved chunks, single judgement — the main comparison point |

### F4 — Structural filter (Layer 1) — P1
A scikit-learn classifier over cheap structural features — diff size, files touched, hunk count,
whether test files were modified, distance from the reported failure location. Costs zero tokens.
Rejects clear cases and passes uncertain ones upward. Probabilities must be calibrated.

*Note: this layer is expected to be weak. It is built, measured honestly, and demoted to an
ablation if it does not earn its place.*

### F5 — Agentic verifier (Layer 2) — P0 — **the core contribution**
The model is given the patch, the issue, a token budget and three tools. It runs a loop: call a
tool, inspect the result, decide whether it has enough evidence, and either call another tool or
return a verdict.

**Tools:**

| Tool | Behaviour |
|---|---|
| `search_code(query)` | Keyword and semantic search across the indexed repository |
| `read_function(name)` | Returns a single function or class body |
| `get_file_outline(path)` | Signatures and docstrings only — a cheap table of contents |

**Requirements:**
- Every tool result is charged against the budget before being added to context.
- The agent must be able to stop early when confident.
- When the budget is exhausted, it must return a verdict using what it has. Overspending is a bug.
- Every step is recorded: tool called, arguments, tokens charged, budget remaining.

### F6 — Escalation layer (Layer 3) — P1
When the small model finishes with low confidence, the case is escalated to a larger model. The
escalation rate is a reported metric. Depends on F4's calibration being meaningful.

### F7 — Context packing under budget — P1
Given candidate chunks with relevance scores and token counts, decide which set fits the budget.
Implemented two ways — greedy and 0/1 knapsack dynamic programming — and compared.

*This improves accuracy per token within a budget; it does not reduce raw token count. That
distinction is stated wherever the result is reported.*

### F8 — Evaluation harness — P0
Runs any method over any dataset and produces a complete results table.

- **Verdict quality:** accuracy, precision, recall, F1, AUC
- **Cost:** total tokens, tokens per instance, tool calls per instance, escalation rate
- **Retrieval quality:** precision and recall of retrieved context against ground-truth patch locations
- **Hard requirement:** a full results table in under 30 minutes. If it is slower, optimisation
  stops all other work.

### F9 — Budget sweep — P0
Runs the full system at multiple budgets (0, 2k, 4k, 8k, 16k tokens per instance) and produces the
accuracy-versus-tokens curve. **This is the project's headline output.**

### F10 — Ablation runner — P1
Removes one component at a time — structural filter, escalation, dense retrieval, knapsack packing
— and reports the contribution of each.

### F11 — CLI — P0
```
pinocchio check --repo <path> --issue <file> --patch <file> --budget 4000
pinocchio index --repo <path> --commit <sha>
pinocchio dataset build --config <file>
pinocchio eval --method <name> --dataset <name>
pinocchio sweep --budgets 0,2000,4000,8000,16000
```

### F12 — GitHub pull request bot — P2
A GitHub Action that runs PINOCCHIO on the diff of a pull request and posts a comment containing
the verdict, the confidence, the reasoning, and the tokens spent.

### F13 — Demo interface — P2
A Streamlit page: supply a repository, issue and patch, move a budget slider, and watch the verdict,
the evidence trail and the token spend change live.

### F14 — MCP server — P2
Exposes `verify_patch` as a tool so other coding agents can call PINOCCHIO before presenting a patch
to a human.

---

## 6. Primary User Journey

**Actor:** the research team, running the central experiment.

1. Build the dataset — `pinocchio dataset build --config datasets/ci_repair_500.yaml`
   → 500 labelled patches with a declared class balance, ground-truth file/function locations recorded.
2. Index the repositories — `pinocchio index --dataset ci_repair_500`
   → each repository chunked and indexed at its correct commit, cached.
3. Run the baselines — `pinocchio eval --method B0,B1,B2,B3,B4 --dataset ci_repair_500`
   → the comparison table, including the accuracy and cost ceilings.
4. Run the sweep — `pinocchio sweep --method agent --budgets 0,2000,4000,8000,16000`
   → accuracy and token cost at each budget.
5. Plot — `pinocchio plot sweep`
   → the accuracy-versus-token-cost curve.
6. Inspect a single decision — `pinocchio check --repo ... --patch ... --budget 4000 --trace`
   → the verdict plus the full evidence trail, for qualitative analysis.

---

## 7. Output Contract

Every verification returns this structure, regardless of the interface used:

```json
{
  "verdict": "CORRECT | INCORRECT",
  "confidence": 0.87,
  "budget_allocated": 4000,
  "tokens_spent": 1240,
  "escalated": false,
  "layer_resolved": "agent",
  "evidence": [
    {"step": 1, "tool": "read_function", "args": {"name": "fetch_orders"},
     "tokens": 380, "budget_remaining": 3620}
  ],
  "reasoning": "…",
  "retrieved_locations": ["billing.py::fetch_orders"],
  "run_id": "…",
  "config_hash": "…"
}
```

`retrieved_locations` is what the retrieval-quality metric is computed against. `config_hash`
makes every result traceable to the exact configuration that produced it.

---

## 8. Success Criteria

The project succeeds if all of the following are true. **Note that none of them require the agent
to win.**

| # | Criterion |
|---|---|
| S1 | The accuracy-versus-token-budget curve exists, is produced from real runs, and is reproducible |
| S2 | Token accounting is exact — counted with the model's tokenizer, never estimated |
| S3 | The agent is compared against all five baselines on the same dataset |
| S4 | The dataset's class balance is realistic and declared |
| S5 | Retrieval precision and recall against ground truth are reported |
| S6 | A full results table regenerates in under 30 minutes |
| S7 | Every reported number traces to a stored run record |
| S8 | Ablations quantify each component's contribution |

**Explicitly:** a result showing that the agentic approach loses to static top-k retrieval, or that
accuracy saturates at a low budget, is a **successful outcome**. It is reported as found. Results
are never adjusted to be more favourable.

---

## 9. Constraints

| Constraint | Detail |
|---|---|
| Timeline | 12 weeks, roughly 8–10 focused hours per week per person |
| Team | 2 people |
| Language support | Python repositories only in Phases 1–5 |
| Compute | **Undecided** — paid API, local GPU, or hybrid. Blocks nothing before Phase 4. |
| Budget | Minimised through response caching; a bounded dataset size |
| Reproducibility | Pinned dependency versions; every run records its config hash |

---

## 10. Open Questions

| # | Question | Needed by |
|---|---|---|
| Q1 | Paid API, local GPU, or hybrid? | Phase 4 |
| Q2 | Is CI-Repair-Bench usable directly, or does it need reprocessing? | Phase 1 |
| Q3 | What is the realistic correct-to-overfitted ratio we should target? | Phase 1 |
| Q4 | Does FURINA report token counts? (Requires library access to the TOSEM paper.) | Phase 5 |

---

## 11. Risks

| Risk | Mitigation |
|---|---|
| The structural filter (F4) is too weak to be useful | Measured early in Phase 3. Demoted to an ablation rather than defended. |
| Confidence scores are uncalibrated, breaking escalation | Calibration is explicitly required in F4 and tested before F6 is built. |
| The agent costs more than static retrieval | An acceptable, reportable finding. Analysed rather than hidden. |
| The evaluation loop becomes slow, so experiments stop | S6 is a hard requirement; if breached, all other work halts. |
| API cost overrun | Aggressive caching; bounded dataset; local models as fallback. |
| Dataset labels are untrustworthy | CI-verified labels preferred; label provenance recorded per instance. |
