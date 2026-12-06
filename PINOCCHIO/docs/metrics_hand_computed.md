# Hand-computed metrics — the gold answers `evaluation/metrics.py` must reproduce

**Week:** 2026-09-05 · **Tasks:** 1 (metric fixtures) · **Author:** Pankaj · **Date:** 2026-09-11
**Satisfies:** `Rules.md` R6.1 ("Metrics — verified against hand-computed values on a small fixture")
and "Retrieval metrics — precision/recall correct against a known gold set".

**How this was produced:** every number below was worked out by hand, arithmetic shown. No
scikit-learn, no numpy, no metrics library. The inputs are
`tests/fixtures/metrics_gold.csv` (20 rows) and `tests/fixtures/retrieval_gold.csv` (10 rows).
`docs/metrics_hand_computed.ipynb` re-derives the same numbers in plain Python (stdlib
`fractions` only) with the outputs pre-run, so the team can read the results without executing
anything; its assertions compare the computation against the hand values hard-coded below.
If `metrics.py` disagrees with this document, the code has the bug until proven otherwise.

---

## 1. The decisions (read this before reading any number)

These are metric-*definition* decisions. Two people reading the same figure can legitimately
mean opposite things unless these are written down. Each one is implemented verbatim by
`metrics.py` and pinned by the fixtures.

### D-M1. The positive class is `correct`

**"Precision" in every PINOCCHIO table means precision for the class `correct`: of all patches
our verifier called correct, what fraction truly are correct.**

- `precision@correct = TP / (TP + FP)`
- `recall@correct    = TP / (TP + FN)`
- `F1@correct` — harmonic mean of the two.

Why this side and not `overfitted`:

1. **The verdict gates a decision.** The consumer of a verdict (a developer in Phase 6, the
   repair loop in Phase 7) reads "correct" as *"safe to accept this patch"*. Precision@correct
   is the guarantee attached to that claim. A precision failure is exactly the expensive,
   silent failure this project exists to catch: we green-lit a broken patch.
2. **Nothing is lost by the choice.** Both conventions are computed from the same four
   confusion cells; `recall@overfitted` (the "catch rate for bad patches") is the same number
   either way — it is `TN / (TN + FP)` in this framing. Choosing the positive class only
   decides which ratio gets the short name.
3. **The safeguard — no naked numbers.** Every table we publish reports **both** classes with
   explicit suffixes: `P@correct`, `P@overfitted`, `R@correct`, `R@overfitted`, `F1@correct`,
   `F1@overfitted`. A bare "precision" anywhere in PINOCCHIO output is a bug in the document.
   (The results-table mock in `Design.md` §3.3 has a bare `f1` column — its caption must state
   the class, or the column header becomes `f1@correct`.)
4. **Literature note.** APCA papers do not all use the same side; several frame the task as
   hunting overfitted patches. When we build the baseline comparison table, each paper's
   positive class must be read off and the numbers converted — copying a published F1 as our
   F1 silently inverts its meaning. Action item for whoever writes the related-work table.
5. **AUC and accuracy are label-symmetric; precision/recall/F1 are not.** AUC is the
   probability that a random `correct` patch outranks a random `overfitted` one — swapping the
   labels gives the same number. That is one more reason AUC is a headline metric here.

### D-M2. `confidence` is confidence in the verdict, and AUC uses the *oriented* score

The fixtures record `confidence` as the checker's confidence **in its own verdict as rendered**
— evidence: both `PRD.md` §7 and `Design.md` §3.1 show `confidence: 0.87` printed next to an
**INCORRECT** verdict, which only makes sense if the number means "87% sure this verdict is
right", not "P(patch is correct) = 0.87".

Consequence for AUC: a ranking score must put true-`correct` patches above true-`overfitted`
ones, so `metrics.py` must orient the confidence first:

```
s = confidence            if predicted_label == correct
s = 1 - confidence        if predicted_label == overfitted
```

`s` is the checker's implied "P(patch is correct)". AUC is computed on `s`, never on raw
confidence. This orientation rule is the single easiest thing to get wrong in `metrics.py` —
that is why it is pinned here and asserted in the notebook.

Note for F6 (escalation): escalation thresholds apply to raw `confidence` (confidence in the
verdict), **no orientation** — a different consumer, a different quantity. Both are recorded
here so nobody "unifies" them.

### D-M3. Degenerate cases — decided now, not in week 9

| Case | Rule |
|---|---|
| Precision or recall denominator is 0 (a class absent from truth or from predictions) | Value is **undefined**, printed `—`, excluded from averages, counted in `n_undefined` and reported next to every average |
| F1 where both parents defined and `P + R = 0` | `F1 = 0.0` — nothing right was found, which is maximally bad, not "missing" |
| F1 with an undefined parent | Undefined (`—`) |
| AUC with fewer than two classes present | Undefined (`—`) |
| AUC ties on the score | Tie pair contributes **0.5** (shown explicitly in §4) |
| Any average over rows | States how many undefined values it swallowed |

### D-M4. Retrieval conventions (apply to §6)

1. `gold_functions` and `retrieved_locations` are **sets**: order ignored, duplicates collapsed.
2. `hits = |gold ∩ retrieved|`; `precision = hits / |retrieved|`; `recall = hits / |gold|`.
3. **Empty retrieval (gold non-empty): `precision := 0.0` by convention.** The verifier
   produced no evidence — scored as failure, which keeps every row scoreable and is the
   conservative direction for the verifier. Some IR papers exclude such rows instead; when
   comparing to published retrieval numbers, check which convention they used.
4. Gold empty: undefined — the real dataset will assert `gold_functions` non-empty
   (`Instance.__post_init__` already validates the rest), so no fixture row exercises it.
5. Aggregation: **macro (mean of per-instance values) is the headline**, because the instance
   is our unit of analysis — one bug, one vote. Micro (pooled hit and denominator sums) is
   reported alongside. §6 shows the two disagree by 16 points, which is why this is fixed
   in advance.

---

## 2. The verdict fixture — 20 rows, four runs

`tests/fixtures/metrics_gold.csv`. Columns: `run_id, instance_id, true_label, predicted_label,
confidence`. Labels use the project vocabulary: `correct` / `overfitted`
(`Instance.label`: True = correct, False = overfitted).

The brief's awkward cases are run-level properties, so the 20 rows are four runs. The runs have
deliberately unequal sizes — a perfectly balanced run needs an even count, and a heavily skewed
run needs enough rows to be convincing:

| Run | Size | Awkward case it exercises |
|---|---|---|
| **A** | 5 | **Zero true positives — and in fact nothing right at all**: every single prediction is wrong |
| **B** | 4 | **Perfectly balanced set**: truths 2/2, predictions 2/2, and every confusion cell equals 1 |
| **C** | 7 | **Heavily skewed set**: 6 correct vs 1 overfitted, checker predicts `correct` for all seven |
| **D** | 4 | **A class entirely absent**: no truly-correct patch exists anywhere in the run |

| run | instance_id | true_label | predicted_label | confidence | oriented score `s` (D-M2) |
|---|---|---|---|---|---|
| A | A-01 | correct | overfitted | 0.70 | 1−0.70 = 0.30 |
| A | A-02 | correct | overfitted | 0.55 | 1−0.55 = 0.45 |
| A | A-03 | overfitted | correct | 0.85 | 0.85 |
| A | A-04 | overfitted | correct | 0.90 | 0.90 |
| A | A-05 | overfitted | correct | 0.60 | 0.60 |
| B | B-01 | correct | correct | 0.95 | 0.95 |
| B | B-02 | correct | overfitted | 0.55 | 1−0.55 = 0.45 |
| B | B-03 | overfitted | correct | 0.70 | 0.70 |
| B | B-04 | overfitted | overfitted | 0.60 | 1−0.60 = 0.40 |
| C | C-01 | correct | correct | 0.90 | 0.90 |
| C | C-02 | correct | correct | 0.95 | 0.95 |
| C | C-03 | correct | correct | 0.85 | 0.85 |
| C | C-04 | correct | correct | 0.80 | 0.80 |
| C | C-05 | correct | correct | 0.75 | 0.75 |
| C | C-06 | correct | correct | 0.70 | 0.70 |
| C | C-07 | overfitted | correct | 0.65 | 0.65 |
| D | D-01 | overfitted | correct | 0.80 | 0.80 |
| D | D-02 | overfitted | correct | 0.70 | 0.70 |
| D | D-03 | overfitted | overfitted | 0.90 | 1−0.90 = 0.10 |
| D | D-04 | overfitted | overfitted | 0.60 | 1−0.60 = 0.40 |

The `s` column is derived (D-M2), not stored. Sanity property asserted in the notebook:
`s ≥ 0.5` exactly when `predicted_label = correct`, for every row.

---

## 3. Definitions

With `correct` as the positive class (D-M1):

```
TP: true correct,   predicted correct        accuracy         = (TP + TN) / N
FN: true correct,   predicted overfitted     precision@correct = TP / (TP + FP)
FP: true overfitted, predicted correct       recall@correct    = TP / (TP + FN)
TN: true overfitted, predicted overfitted   F1@correct        = 2·P·R / (P + R)

precision@overfitted = TN / (TN + FN)
recall@overfitted    = TN / (TN + FP)
F1@overfitted        = 2·P·R / (P + R)   on those two

AUC = (# pairs where s(pos) > s(neg))  +  0.5 · (# pairs where s(pos) = s(neg))
      ─────────────────────────────────────────────────────────────────────
                            (# pos) × (# neg)
```

AUC read-aloud definition: *the probability that a randomly chosen truly-correct patch carries
a higher oriented confidence than a randomly chosen truly-overfitted one.* 0.5 = the confidence
ordering is uninformative; 1.0 = perfectly ordered; 0.0 = perfectly anti-ordered.

---

## 4. Hand computation, run by run

### Run A — zero true positives; the checker gets nothing right

Rows land in the cells by direct inspection:

- TP = 0 — no row is true-correct-and-predicted-correct
- FN = 2 (A-01, A-02) · FP = 3 (A-03, A-04, A-05) · TN = 0

| metric | arithmetic | value |
|---|---|---|
| accuracy | (0 + 0) / 5 | **0.000** |
| P@correct | 0 / (0 + 3) | **0.000** |
| R@correct | 0 / (0 + 2) | **0.000** |
| F1@correct | P = 0 and R = 0 → `P + R = 0` → rule D-M3 | **0.000** |
| P@overfitted | 0 / (0 + 2) | **0.000** |
| R@overfitted | 0 / (0 + 3) | **0.000** |
| F1@overfitted | same rule | **0.000** |
| AUC | 6 pairs, 0 won (below) | **0.000** |

AUC by pairs — positives {A-01: 0.30, A-02: 0.45} vs negatives {A-03: 0.85, A-04: 0.90, A-05: 0.60}:

```
(0.30 vs 0.85) lose   (0.30 vs 0.90) lose   (0.30 vs 0.60) lose
(0.45 vs 0.85) lose   (0.45 vs 0.90) lose   (0.45 vs 0.60) lose      → 0 / 6 = 0.000
```

Every negative outranks every positive: the confidence ordering is *perfectly backwards*.
Note also the mean confidence-in-verdict: (0.70 + 0.55 + 0.85 + 0.90 + 0.60) / 5 = 3.60 / 5 =
**0.72** — the checker was *confidently* wrong about everything.

### Run B — perfectly balanced set

- TP = 1 (B-01) · FN = 1 (B-02) · FP = 1 (B-03) · TN = 1 (B-04) — every cell exactly 1

| metric | arithmetic | value |
|---|---|---|
| accuracy | (1 + 1) / 4 = 2/4 | **0.500** |
| P@correct | 1 / (1 + 1) | **0.500** |
| R@correct | 1 / (1 + 1) | **0.500** |
| F1@correct | 2·(½)·(½) / (½ + ½) = ½ / 1 | **0.500** |
| P@overfitted | 1 / (1 + 1) | **0.500** |
| R@overfitted | 1 / (1 + 1) | **0.500** |
| F1@overfitted | ½ | **0.500** |
| AUC | 3 of 4 pairs (below) | **0.750** |

AUC by pairs — positives {B-01: 0.95, B-02: 0.45} vs negatives {B-03: 0.70, B-04: 0.40}:

```
(0.95 vs 0.70) win    (0.95 vs 0.40) win
(0.45 vs 0.70) lose   (0.45 vs 0.40) win                       → 3 / 4 = 0.750
```

This is the only run where both classes agree on every number — with all four cells equal,
precision = recall = F1 = accuracy = 0.5 for either choice of positive class, so the
D-M1 decision cannot change anything here. A nice control: if a future refactor makes the two
classes' columns disagree on run B, the code is broken.

### Run C — heavily skewed set (6 correct : 1 overfitted, checker says `correct` seven times)

- TP = 6 (C-01…C-06) · FN = 0 · FP = 1 (C-07) · TN = 0

| metric | arithmetic | value |
|---|---|---|
| accuracy | 6 / 7 | **0.857** (0.8571) |
| P@correct | 6 / (6 + 1) = 6/7 | **0.857** |
| R@correct | 6 / (6 + 0) = 6/6 | **1.000** |
| F1@correct | 2·(6/7)·1 / ((6/7) + 1) = (12/7) / (13/7) = 12/13 | **0.923** (0.9231) |
| P@overfitted | 0 / (0 + 0) | **— undefined** (the checker never once said "overfitted") |
| R@overfitted | 0 / (0 + 1) | **0.000** |
| F1@overfitted | inherits undefined P | **— undefined** |
| AUC | 6 of 6 pairs (below) | **1.000** |

AUC by pairs — positives {0.90, 0.95, 0.85, 0.80, 0.75, 0.70} vs the single negative {C-07: 0.65}:
every positive outranks it → **6 / 6 = 1.000**.

The trap this run demonstrates: accuracy 0.857 looks respectable and AUC 1.000 looks perfect,
yet the run contains exactly the failure PINOCCHIO exists to catch — the one truly overfitted
patch was accepted. The ranking *knew*: the bad patch drew the lowest oriented score of all
seven (0.65 against 0.70–0.95). The decision didn't listen. This is also the escalation-layer
argument (F6): a trigger at confidence < 0.70 would have escalated C-07 instead of trusting it;
the gap between the fatal error and the rest was only 0.05.

### Run D — a class entirely absent (no truly-correct patch exists)

- TP = 0 · FN = 0 (there are no true-correct rows) · FP = 2 (D-01, D-02) · TN = 2 (D-03, D-04)

| metric | arithmetic | value |
|---|---|---|
| accuracy | (0 + 2) / 4 | **0.500** |
| P@correct | 0 / (0 + 2) | **0.000** |
| R@correct | 0 / (0 + 0) | **— undefined** (no correct patches exist to find) |
| F1@correct | inherits undefined R | **— undefined** |
| P@overfitted | 2 / (2 + 0) | **1.000** |
| R@overfitted | 2 / (2 + 2) = 2/4 | **0.500** |
| F1@overfitted | 2·1·(½) / (1 + ½) = 1 / (3/2) = 2/3 | **0.667** (0.6667) |
| AUC | no positives → no pairs | **— undefined** |

A perfect 1.000 precision@overfitted with recall only 0.500, a 0.500 accuracy, and three
undefined values (R@correct, F1@correct, AUC) all in one 4-row run. (A transcription of this
run's recall — 2/(2+0) instead of 2/(2+2) — was caught by the notebook's assertions against
these hand values before this document was finished; that is the verification system working,
and it is why the fixture exists.)
Category absence is not a corner case that lives in library docstrings — it happens in a
4-row run, and it will happen in our sweeps (e.g. a budget so small the agent never says
"correct"). `metrics.py` must survive all of it from day one.

### All 20 rows pooled

Cell sums across runs: TP = 0+1+6+0 = **7** · FN = 2+1+0+0 = **3** · FP = 3+1+1+2 = **7** ·
TN = 0+1+0+2 = **3** · N = 20 (truths: 10 correct, 10 overfitted — the pool as a whole is the
balanced set).

| metric | arithmetic | value |
|---|---|---|
| accuracy | (7 + 3) / 20 | **0.500** |
| P@correct | 7 / (7 + 7) = 7/14 | **0.500** |
| R@correct | 7 / (7 + 3) = 7/10 | **0.700** |
| F1@correct | 2·(½)·(7/10) / (½ + 7/10) = (7/10) / (12/10) = 7/12 | **0.583** (0.5833) |
| P@overfitted | 3 / (3 + 3) | **0.500** |
| R@overfitted | 3 / (3 + 7) = 3/10 | **0.300** |
| F1@overfitted | 2·(½)·(3/10) / (½ + 3/10) = (3/10) / (8/10) = 3/8 | **0.375** |
| AUC | 68.5 of 100 pairs (below) | **0.685** |

AUC over 100 pairs is hand-counted with the sorted-list method — walk the rows from highest
`s` down; a positive row scores the negatives below it, plus half a point per tie:

| s | id | class | negatives strictly below | ties×0.5 | contribution | running total |
|---:|---|---|---:|---:|---:|---:|
| 0.95 | B-01 | P | 10 | — | 10.0 | 10.0 |
| 0.95 | C-02 | P | 10 | — | 10.0 | 20.0 |
| 0.90 | C-01 | P | 9 | 0.5 (A-04) | 9.5 | 29.5 |
| 0.90 | A-04 | N | — | — | — | 29.5 |
| 0.85 | C-03 | P | 9 | 0.5 (A-03) | 9.5 | 39.0 |
| 0.85 | A-03 | N | — | — | — | 39.0 |
| 0.80 | C-04 | P | 9 | 0.5 (D-01) | 9.5 | 48.5 |
| 0.80 | D-01 | N | — | — | — | 48.5 |
| 0.75 | C-05 | P | 7 | — | 7.0 | 55.5 |
| 0.70 | C-06 | P | 5 | 1.0 (B-03, D-02) | 6.0 | 61.5 |
| 0.70 | B-03 | N | — | — | — | 61.5 |
| 0.70 | D-02 | N | — | — | — | 61.5 |
| 0.65 | C-07 | N | — | — | — | 61.5 |
| 0.60 | A-05 | N | — | — | — | 61.5 |
| 0.45 | A-02 | P | 3 | — | 3.0 | 64.5 |
| 0.45 | B-02 | P | 3 | — | 3.0 | 67.5 |
| 0.40 | B-04 | N | — | — | — | 67.5 |
| 0.40 | D-04 | N | — | — | — | 67.5 |
| 0.30 | A-01 | P | 1 | — | 1.0 | 68.5 |
| 0.10 | D-03 | N | — | — | — | 68.5 |

**AUC = 68.5 / 100 = 0.685.** (Negative–negative ties at 0.70, 0.55-scale etc. involve no
positive pair, so they contribute nothing; only the four tie events above matter.)

---

## 5. Undefined-metric inventory — what `metrics.py` must survive

| Where | Metric | Why it is undefined |
|---|---|---|
| Run C | P@overfitted, F1@overfitted | No row predicted `overfitted` |
| Run D | R@correct, F1@correct | No row truly `correct` |
| Run D | AUC | Only one class present → zero pairs |

Plus one convention-defined value: F1 = 0.0 (not undefined) wherever P and R are both defined
and sum to zero — run A, both classes.

Rules from D-M3: print `—`, exclude from averages, count in `n_undefined`, and report the count
next to every average. A pooled average that silently dropped run D's recall would be a
different number than one that counted it as 0 — the count is what makes that visible.

---

## 6. The retrieval fixture — 10 instances

`tests/fixtures/retrieval_gold.csv`. Columns: `instance_id, case, gold_functions,
retrieved_locations` — lists of `"path.py::func"` strings joined by `;`, in the exact format of
`Instance.gold_functions` and `Verdict.retrieved_locations` (`Architecture.md` §4), so the
fixture doubles as a format test. Function names are the toy repository's real functions plus
same-style invented ones.

| id | case | \|gold\| | \|read\| | hits | precision | recall |
|---|---|---:|---:|---:|---|---|
| R-01 | exact match | 2 | 2 | 2 | 2/2 = **1.000** | 2/2 = **1.000** |
| R-02 | partial match | 3 | 3 | 2 | 2/3 = **0.667** | 2/3 = **0.667** |
| R-03 | complete miss | 2 | 2 | 0 | 0/2 = **0.000** | 0/2 = **0.000** |
| R-04 | empty retrieval | 3 | 0 | 0 | 0/0 → **0.000** (D-M4 rule 3) | 0/3 = **0.000** |
| R-05 | **20 read, 1 of 2 gold** | 2 | 20 | 1 | 1/20 = **0.050** | 1/2 = **0.500** |
| R-06 | 1 gold, 5 read | 1 | 5 | 1 | 1/5 = **0.200** | 1/1 = **1.000** |
| R-07 | 1 of 4 gold found | 4 | 1 | 1 | 1/1 = **1.000** | 1/4 = **0.250** |
| R-08 | both gold, 2 extra | 2 | 4 | 2 | 2/4 = **0.500** | 2/2 = **1.000** |
| R-09 | 5 gold, 3 read | 5 | 3 | 2 | 2/3 = **0.667** | 2/5 = **0.400** |
| R-10 | 2 gold, 2 extra | 2 | 4 | 2 | 2/4 = **0.500** | 2/2 = **1.000** |

Per-row working (the arithmetic, as required):

```
R-01  gold {avg_order_value, total_revenue}  read same 2      hits 2 → P = 2/2 = 1.000  R = 2/2 = 1.000
R-02  gold {parse_duration, parse_hours, parse_minutes} (3)
      read {parse_duration, parse_hours, apply_discount} (3)   hits {parse_duration, parse_hours} = 2
      → P = 2/3 = 0.667   R = 2/3 = 0.667
R-03  gold {median, value_range}  read {average_order_value, total_revenue}   hits ∅
      → P = 0/2 = 0.000   R = 0/2 = 0.000
R-04  gold {parse_duration, parse_hours, parse_minutes} (3)   read {} (0)   hits 0
      → P = 0/0 → 0.000 by convention (D-M4)   R = 0/3 = 0.000
R-05  gold {median, value_range} (2)   read 20 locations containing exactly one of them (median)
      → P = 1/20 = 0.050   R = 1/2 = 0.500
R-06  gold {average_order_value} (1)   read 5 containing it   → P = 1/5 = 0.200  R = 1/1 = 1.000
R-07  gold 4 billing functions   read {average_order_value} (1)   → P = 1/1 = 1.000  R = 1/4 = 0.250
R-08  gold {median, value_range}   read 4 containing both   → P = 2/4 = 0.500  R = 2/2 = 1.000
R-09  gold 5 parsing functions   read {parse_duration, parse_hours, refund_total} (3)   hits 2
      → P = 2/3 = 0.667   R = 2/5 = 0.400
R-10  gold {parse_duration, duration_to_seconds}   read 4 containing both
      → P = 2/4 = 0.500   R = 2/2 = 1.000
```

### The decision the brief asked for: 20 chunks containing 1 of 2 gold functions

Row R-05 is that case, and the recorded scoring is **precision 1/20 = 0.050, recall 1/2 = 0.500**.
Read-aloud: the retriever found *half the evidence it needed* while flooding the context with
*19 irrelevant chunks* — a 20× context cost for a half-answer. This is precisely the failure the
knapsack packer (F7) exists to fix, and precisely why neither number alone is enough: high
recall with miserable precision is a cost bug, not a success. (Full names are in the CSV;
the counts are what the metric sees — sets, per D-M4.)

### Aggregates — and why the choice matters

Sums over the 10 rows: Σ|gold| = 2+3+2+3+2+1+4+2+5+2 = **26** · Σ|read| = 2+3+2+0+20+5+1+4+3+4
= **44** · Σhits = 2+2+0+0+1+1+1+2+2+2 = **13**.

```
micro-P  = 13 / 44 = 0.295        micro-R  = 13 / 26 = 0.500
macro-P  = (1 + 2/3 + 0 + 0 + 1/20 + 1/5 + 1 + 1/2 + 2/3 + 1/2) / 10
         = (55/12) / 10 = 11/24  = 0.458
macro-R  = (1 + 2/3 + 0 + 0 + 1/2 + 1 + 1/4 + 1 + 2/5 + 1) / 10
         = (349/60) / 10 = 349/600 = 0.582
```

Micro-P is 16 points below macro-P almost entirely because of R-05: that one row contributes 20
of the 44 retrieved items (45 % of the pooled denominator), so micro lets a single noisy
instance dominate. Decision D-M4 stands: **macro is the headline** (instances are the unit of
analysis — one bug, one vote); micro goes alongside in `metrics.json`, and whichever is plotted,
the caption says which.

---

## 7. The contract this pins for `evaluation/metrics.py`

1. Read both fixtures; recompute every number in §4 and §6; assert exact equality (the
   notebook already contains these assertions against the hand values — lift them).
2. Implement the D-M2 orientation; get it wrong and run A's AUC comes out 1.0 instead of 0.0
   — the fixture catches that instantly, which is the point of run A.
3. Undefined handling per D-M3: `—`, excluded from averages, counted, reported.
4. Both classes reported, always, with suffixes (D-M1).
5. Retrieval: sets, empty-retrieval P := 0, macro headline + micro alongside (D-M4).

## 8. Assumptions to confirm with Anurag (Rules.md R10.2)

- **D-M2 (confidence semantics).** The fixtures assume `Verdict.confidence` is confidence in
  the verdict, per the PRD §7 / Design.md §3.1 examples. If the team would rather store
  P(patch is correct), only the D-M2 orientation flips — but the decision must be made once,
  in the open, and this document is the place.
- **D-M1 (positive class).** Believed consistent with how the PRD talks about acceptance, but
  it is a convention, not a fact — Anurag rules, then it is frozen.
- The retrieval CSV adds a `case` column beyond the two the brief asked for — documentation
  only, ignored by any reader of the metric columns.

## 9. What surprised me

1. **An AUC of 0.0 is good news.** Run A scores AUC = 0.000 — *perfectly anti-ordered*
   confidence. A checker this "broken" is one sign-flip away from a perfect ranker; its
   confidence channel carries exactly the signal its verdicts destroy. Our floor is not 0.5,
   it is 0, and 0 is a lead, not a catastrophe.
2. **AUC = 1.0 can coexist with accepting the only bad patch.** Run C ranks perfectly and still
   blesses the overfitted patch, because ranking and deciding are different acts — the bad
   patch simply sat at the bottom of a ranking nobody acted on. Accuracy (0.857) hides the
   failure and AUC (1.000) hides it too, from opposite directions.
3. **"Undefined" is routine, not an edge case.** Three of four runs produce at least one
   undefined metric at 5–7 rows. The interesting design work was not the formulas — it was
   deciding what the code does on 0/0, and making the count of undefineds visible.
4. **Micro vs macro retrieval differs by 16 points** on a 10-row fixture, because one shotgun
   row owns 45 % of the pooled denominator. Any of us could have picked either aggregation
   casually and reported a different project.
