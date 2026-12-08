# Run record schema — what lands in `experiments/runs/<run_id>/`

**Week:** 2026-09-05 · **Task:** 2 · **Author:** Pankaj · **Date:** 2026-09-11
**Status:** schema on paper, before any run-record code exists (per the week brief).
**Reads:** `Architecture.md` §7, `Rules.md` R3.3–R3.6, `Memory.md` D3/D7, `Design.md` §3.1/§3.3,
`PRD.md` §7, `common/models.py`.

`Architecture.md` §7 says run records are committed to git and that a number which cannot be
traced to one is not reportable (`PRD.md` S7). This document specifies the four files under
`experiments/runs/<run_id>/`, the `run_id` format, what the config hash covers, and how errored
instances are recorded. It is a proposal for Anurag to rule on — nothing here is implemented.

---

## 0. One discrepancy to flag first (Rules.md R10.4)

The week brief says "`Architecture.md` §7 names **four** files under `experiments/runs/<run_id>/`".
§7's table names **three**: `config.yaml`, `verdicts.jsonl`, `metrics.json`. I specify those three
and propose the fourth — `manifest.json` (§1.4) — because a run needs a place for facts that are
neither config, verdict, nor metric (duration, git state, versions). Anurag rules; if declined,
those fields fold into `config.yaml` and this document shrinks by one section.

## 1. The four files

```
experiments/runs/<run_id>/
├── manifest.json      proposed — run metadata, environment, timing
├── config.yaml        the fully resolved config + its hash
├── verdicts.jsonl     one line per instance, including errored ones
└── metrics.json       computed metrics over those verdicts
```

Order of writing: `config.yaml` and `manifest.json` are written **before** the first instance runs
(a crashed run still leaves its config behind); `verdicts.jsonl` is appended as instances complete;
`metrics.json` is written last and rewritten atomically if a run is resumed.

### 1.1 `config.yaml` — what was decided

The **resolved** configuration — every value after defaults, env vars and CLI flags were applied —
not the YAML somebody wrote. Two consumers: the config hash (§3) and a human re-reading the run
six weeks later. Contents:

- every field of `config.py`, resolved, plus per-method settings actually used
- `config_hash`: full 64-hex sha256 (§3). The 8-hex prefix shown in CLI output (`Design.md` §3.1)
  is a display truncation of this value, never a separately stored short hash.
- `config_hash_input`: the exact canonical JSON that was hashed (§3), embedded as a string — so a
  dispute about what the hash covers is settled by the file itself, not by reverse-engineering.

### 1.2 `verdicts.jsonl` — what happened to every instance

One JSON object per line, exactly one line per dataset instance — **including errored and
budget-exhausted instances** (R3.6, R4.3). Line schema:

```json
{
  "instance_id": "…",
  "dataset": "…",              // name + build id, so the line is self-identifying
  "verdict": {                 // verbatim serialisation of common.models.Verdict
    "verdict": false, "confidence": -1.0,
    "budget_allocated": -1, "tokens_spent": -1,
    "escalated": false, "layer_resolved": "agent",
    "evidence": [{"step": -1, "tool": "…", "args": {}, "result_summary": "…",
                  "tokens_charged": -1, "budget_remaining": -1}],
    "reasoning": "…", "retrieved_locations": ["path.py::func"],
    "run_id": "…", "config_hash": "…",
    "error": null
  }
}
```

*(All numeric values above are `-1` placeholders per `Rules.md` R0.1 — format demonstration
only, never mistaken for a measurement.)*

Note for Anurag: `Verdict` has no `instance_id` field, so the run record pairs it externally as
shown. If `instance_id` moves *into* `Verdict` later, this wrapper collapses — that is a change
to `common/models.py` and out of scope this week.

**Completeness check (harness-enforced):** `len(verdicts.jsonl) == n_instances`, no duplicate
`instance_id`. A run record failing either check is invalid and its metrics are not reportable.

### 1.3 `metrics.json` — what we claim the run showed

```json
{
  "schema_version": 1,
  "run_id": "…", "config_hash": "…", "method": "…",

  "dataset": {"name": "…", "build_id": "…",
              "class_balance": {"n_correct": -1, "n_overfitted": -1, "ratio": -1.0},
              "n_instances": -1},

  "counts": {"n_instances": -1, "n_completed": -1, "n_errored": -1,
             "error_rate": -1.0, "n_overspent": -1},

  "verdict_quality": {
    "accuracy": -1.0,
    "P@correct": -1.0,  "R@correct": -1.0,  "F1@correct": -1.0,
    "P@overfitted": -1.0, "R@overfitted": -1.0, "F1@overfitted": -1.0,
    "auc": -1.0,
    "undefined": {"P@overfitted": 0, "R@correct": 0, "auc": 0}
  },

  "cost": {
    "budget_per_instance": -1,
    "tokens_total": -1, "tokens_per_instance_mean": -1.0,
    "tokens_per_instance_median": -1.0, "tokens_per_instance_p90": -1.0,
    "tool_calls_per_instance_mean": -1.0,
    "escalations": -1, "escalation_rate": -1.0,
    "layer_resolved_counts": {"filter": -1, "agent": -1, "escalation": -1,
                              "budget_exhausted": -1, "baseline": -1, "error": -1}
  },

  "retrieval_quality": {
    "macro": {"precision": -1.0, "recall": -1.0},
    "micro": {"precision": -1.0, "recall": -1.0},
    "n_instances_scored": -1, "n_undefined": 0
  },

  "provenance": {
    "pinocchio_version": "…", "python_version": "…", "git_commit": "…",
    "tokenizer": {"name": "…", "vocab_sha256": "…"},
    "prompt_versions": {"verifier_system": "…"},
    "seed": -1,
    "started_utc": "…", "finished_utc": "…", "wall_seconds": -1.0
  }
}
```

Field rules, each traceable to a decision:

| Rule | Why |
|---|---|
| `P@correct` / `P@overfitted` style, never bare `precision` | Metrics decision **D-M1** in `docs/metrics_hand_computed.md` — both classes always, suffix mandatory. `Design.md` §3.3's mock has a bare `f1` column; its caption or header must carry the class. |
| `auc` computed on the *oriented* score (conf if verdict correct, else 1−conf) | **D-M2** — pinned by `tests/fixtures/metrics_gold.csv`. |
| `undefined` counts, per metric | **D-M3** — a metric that is 0/0 is `null` in JSON, excluded from later averages, and counted here so the exclusion is visible. |
| `counts.n_errored` + `error_rate` inside the same file as every quality number | **R3.6** — errors are part of the result, not a footnote. |
| `counts.n_overspent`, must be 0 | `Verdict.overspent` exists so overspending is detectable in data (`models.py`); any nonzero value means the harness refuses to report the table (`Rules.md` R0.2). |
| `class_balance` copied from the dataset build | **R3.5** — declared balance is reported alongside every result computed on it. |
| `retrieval_quality` macro headline + micro alongside | **D-M4** — they differ by 16 points on the 10-row fixture; the choice is made once, in the open. |
| `schema_version` integer | The metric *definitions* evolve (e.g. if Anurag flips D-M2). A file without a format version makes old results silently incomparable — the exact failure D3 records for tokenizers. |
| `tokenizer.vocab_sha256` | **D7** — the vocabulary is a runtime download; the hash the script verified is part of the claim "these token counts are exact". |

Averaging across runs (sweep tables): an undefined metric in one run does not poison the pool —
aggregate only over runs where it was defined, and report `n_runs_used / n_runs_total` next to
the aggregate.

### 1.4 `manifest.json` — proposed fourth file

Facts that are neither config, verdict nor metric: `run_id`, `created_utc`, `finished_utc`,
`wall_seconds`, `pinocchio_version`, `git_commit` + working-tree-dirty flag, `python_version`,
`platform` (`windows` / `linux`), `dataset` name + build id, `n_instances_planned`,
`status` (`complete` | `incomplete` | `aborted`). A resumed run appends `resume_history`.
Purpose: answer "where, when, on what code, and did it finish?" without opening the other files.

---

## 2. `run_id` format — sortable, unambiguous, **and Windows-safe**

`Design.md` §3.1 mocks the run id as `2026-08-17T14:03:11Z-a1b2`. **That format cannot be a
directory name on Windows** — `:` is a forbidden filename character there, and D2 makes Windows a
first-class platform. Since `run_id` *is* the directory name (`experiments/runs/<run_id>/`), the
format is:

```
<YYYYMMDD>T<HHMMSS>Z-<4 hex>          e.g.  20260911T194502Z-a1b2
```

- **Sortable:** lexicographic order is chronological order — `ls` and a file manager both sort
  runs correctly, which is what "sortable" means in practice.
- **Unambiguous:** two runs started in the same second get different random 4-hex suffixes
  (16 bits is enough to make a same-second collision a non-event, and the manifest holds a full
  `uuid4` if forensics ever need it).
- **Self-describing:** the leading timestamp answers "when did this run?" with no file opened.
- **Portable:** letters, digits, hyphen — safe on Windows, Linux, macOS, and in a URL.
- The `Z` is literal: all timestamps are UTC, always. Local timezones in a shared repository's
  file names are how "which copy is real" questions start (D1).

This is a deliberate deviation from the Design.md mock and needs Anurag's sign-off, because
`Design.md` is the CLI's specification — the CLI prints whatever this format becomes.

---

## 3. The config hash — what goes in, what stays out

**Principle:** *anything that, if changed, would make this run's numbers incomparable to another
run's must change the hash. Anything that cannot change a number must not.* The hash is sha256
over a canonical JSON serialisation (sorted keys, no whitespace) of the resolved config; the full
digest lives in `config.yaml`, the CLI shows its first 8 hex (`Design.md` §3.1).

**In (each with the rule that forces it):**

| Input | Rule |
|---|---|
| `pinocchio` version + git commit (+ dirty flag) | R3.3 — results trace to code |
| Method name + method settings (layers enabled, escalation threshold, B4's k, stopping policy, packer choice greedy/knapsack) | P5 — methods are the comparison axis |
| Model provider, model name, quantisation/local tag, temperature, max output tokens | R3.4 — temperature explicit and seeded; a model swap is a different ruler |
| **Tokenizer name + vocabulary sha256** | **Memory.md D3/D7** — the brief's headline example; when the tokenizer changes, every prior cost number becomes incomparable and the hash must show it |
| Token budget per instance, max agent steps | F9 — the sweep axis |
| Retrieval stack: chunker grammar, chunk granularity, embedding model + revision, k, index params | F2/F7 — different context, different numbers |
| Prompt template versions | R5.8 — changing a prompt changes results |
| Dataset name + build id + declared class balance | R3.5 — same |
| Seed | R3.4 |

**Out (deliberately):** wall-clock times, cache and filesystem paths, API keys, log levels,
machine hostnames, concurrency settings. None can change a verdict's content, only its speed.
Convenience lies here are how "same hash, different numbers" mysteries are born.

**What the hash buys us:** the sweep figure's x-axis is *tokens spent* and its y-axis is
*accuracy*; a point plotted from a config whose tokenizer differs from its neighbour's is not on
the same curve. `config_hash` is what makes "same curve" checkable instead of assumed.

---

## 4. Errored instances — counted, never hidden (R3.6, R4.3)

1. **Every instance appears in `verdicts.jsonl` exactly once.** An instance that errors still
   produces a `Verdict` with `layer_resolved: "error"` and `error` set to the reason
   (`Rules.md` R4.3 guarantees the agent never raises out of `verify()`); the harness writes it
   like any other line.
2. The error line carries: the exception class (one of the four domain errors, or
   `UnexpectedError` for anything else), the message, the step it failed at, and the tokens
   actually spent before the failure. A partial spend is still a spend — it stays in the cost
   means (R3.2: all methods charged the same way).
3. **Denominators:** `counts.n_instances` (and `dataset.n_instances`) count every instance.
   Accuracy divides by *all* instances, errored ones included. Errored instances remain in every
   per-class precision/recall/F1 and in AUC via their recorded verdict. For retrieval metrics an
   errored instance usually has empty `retrieved_locations` → D-M4's `P := 0` convention keeps it
   scoreable instead of special-cased.
4. `counts.n_errored` and `error_rate` sit **inside** `metrics.json`, on the same level as the
   quality numbers they qualify — not in a side file, not only in logs.
5. A stricter view (`metrics_excluding_errors`) may be added alongside for diagnosis, but is
   never a replacement and never the number a figure plots (R0.3).
6. The error *rate* is itself a reported result — `Design.md` §3.2 shows it live in the progress
   line for the same reason.

---

## 5. Open items for Anurag

1. Ratify `manifest.json` as the fourth file (§0), or fold it into `config.yaml`.
2. Ratify the Windows-safe `run_id` and update the `Design.md` §3.1 mock accordingly.
3. Decide whether `instance_id` joins `Verdict` in `common/models.py` (then §1.2's wrapper
   simplifies) — touching `common/` is out of my lane this week, so the wrapper spec assumes not.
4. Confirm D-M1/D-M2 in `docs/metrics_hand_computed.md` §8 — `metrics.json`'s field names encode
   those decisions, so they should be frozen before Phase 3 writes the first harness.
