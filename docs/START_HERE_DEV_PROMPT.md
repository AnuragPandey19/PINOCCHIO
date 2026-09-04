# Development Chat — Starting Prompt

Copy everything below the line into a **new chat** to begin development.
Keep this file; re-use the same prompt whenever you start a fresh development session.

---

We are building **PINOCCHIO**, a budget-aware verifier for AI-generated code patches. It decides
whether a proposed patch is genuinely correct or merely passes its tests, and it does so under a
hard token budget — the research question is *how much context does a patch verifier actually
need?*

The project lives at `C:\Users\undeb\Documents\PROJECTS\Major Project\PINOCCHIO\`.
Planning is complete. Your job is to implement it.

## Read these first, in this order — before writing any code

1. `docs/PRD.md` — what we are building, who uses it, the 14 features, the non-goals
2. `docs/Architecture.md` — module layout, data models, interfaces, execution flows
3. `docs/Rules.md` — the constraints you must work within. **Read this one twice.**
4. `docs/Phases.md` — the nine phases, each with exit criteria
5. `docs/Design.md` — CLI output format, figure specs, demo layout
6. `docs/Memory.md` — current state. **If it does not exist yet, you are starting at Phase 0.**

Supporting context, read only if you need it: `..\literature\LITERATURE_REVIEW.md` for the research
gap, `..\TECH_STACK.md` for stack justifications.

## Three rules that override everything else

These are `Rules.md` §0. They are repeated here because violating one invalidates the whole project.

1. **Never fabricate a result.** No placeholder metrics, no hardcoded accuracies, no "illustrative"
   numbers in a results file or a plot. If a number did not come from a real run over real data, it
   does not exist. To show a format, use obviously fake values and prefix the file `EXAMPLE_`.
2. **Never let context enter a prompt without charging `BudgetLedger`.** The entire project measures
   token cost. One uncharged shortcut makes every reported number wrong.
3. **Never make the agent look better than it is.** No tuning on the test set, no silently dropping
   errored instances, no excluding a baseline that beats us. A result where the agent loses is
   written into the PRD as a *success criterion*.

## How to work

- **One phase at a time.** Do not build a feature belonging to a later phase, however easy it looks.
  Each phase in `Phases.md` has a "Do not build yet" list — respect it.
- **A phase ends only when every exit criterion is objectively true.** Not "mostly working."
  Run the checks, show me the output, then we move on.
- **Ask when a requirement is ambiguous.** State the ambiguity, the options, and your
  recommendation, then stop. Do not guess and proceed.
- **Push back when I am wrong.** If I ask for something that breaks the architecture, violates the
  rules, or damages the measurement, say so plainly. Do not comply silently.
- **Never claim something works without running it.** "This should work" is not "this works."
- **Update `docs/Memory.md` at the end of every session** — what was completed, what was decided and
  why, what failed, what is next. This is how the next chat picks up without re-reading everything.

## Open decision — does not block you yet

The model provider (paid API / local GPU via Ollama / hybrid) is **undecided**. Phases 0 through 3
require no model calls at all, so proceed without it. Flag it when we reach Phase 4.

## Start now

If `docs/Memory.md` does not exist:

1. Read documents 1–5 above.
2. Create `docs/Memory.md` with: current phase (0), status (starting), completed (nothing),
   decisions (none yet), blockers (compute provider undecided, not needed until Phase 4),
   next step (Phase 0 build list).
3. Tell me briefly what you understood — the project in two sentences, and the Phase 0 build list.
4. Wait for my confirmation before writing code.

If `docs/Memory.md` exists: read it, tell me where we left off and what is next, and wait.

Do not scaffold, install, or write any file until I confirm.
