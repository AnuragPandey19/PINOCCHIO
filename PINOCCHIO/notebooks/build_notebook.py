# ruff: noqa
"""Build and execute docs/metrics_hand_computed.ipynb with outputs baked in.

Scratch tooling — lives OUTSIDE the repo. The artifact is the executed notebook.
Notebook uses stdlib only (csv, fractions, pathlib): no scikit-learn, no pandas.
"""
from pathlib import Path
import nbformat
from nbclient import NotebookClient

REPO = Path(__file__).resolve().parent.parent
OUT = str(REPO / "docs" / "metrics_hand_computed.ipynb")

MD1 = """\
# Hand-computed metrics — companion notebook

**Companion to [`docs/metrics_hand_computed.md`](metrics_hand_computed.md)** — that file shows the
arithmetic by hand and records the decisions; this notebook re-derives the same numbers in
transparent **plain Python (standard library only — no scikit-learn, no numpy, no pandas)** so the
team can inspect the results without running anything. Outputs below are pre-executed and committed.

If any number here ever disagrees with the hand-written document, **the document + the fixtures win**
and the discrepancy is a bug. The assertions in cells 3–5 are exactly what
`evaluation/metrics.py` will have to pass against these two fixture files (`Rules.md` R6.1).

Decisions being pinned (full reasoning in the document):
- **D-M1** — positive class = `correct`; both classes always reported with explicit suffixes.
- **D-M2** — `confidence` is confidence-in-the-verdict; AUC ranks on the *oriented* score
  `s = confidence` if predicted `correct`, else `1 - confidence`.
- **D-M3** — undefined metrics print `—`, are excluded from averages, and are counted; F1 = 0
  (not undefined) when both parents are defined and sum to 0; AUC ties count ½.
- **D-M4** — retrieval on sets; empty retrieval ⇒ precision := 0 by convention; macro is the
  headline, micro alongside."""

CODE1 = '''\
import csv
from fractions import Fraction
from pathlib import Path


def find_root() -> Path:
    """Walk up from the working directory until the fixture files appear."""
    for cand in (Path.cwd(), *Path.cwd().parents):
        if (cand / "tests" / "fixtures" / "metrics_gold.csv").exists():
            return cand
    raise FileNotFoundError("tests/fixtures/metrics_gold.csv not found above the working directory")


ROOT = find_root()

with open(ROOT / "tests" / "fixtures" / "metrics_gold.csv", newline="", encoding="utf-8") as f:
    SCORE_ROWS = list(csv.DictReader(f))
with open(ROOT / "tests" / "fixtures" / "retrieval_gold.csv", newline="", encoding="utf-8") as f:
    RETR_ROWS = list(csv.DictReader(f))

# fixture sanity: 20 verdict rows over runs A(5) B(4) C(7) D(4); 10 retrieval rows
sizes: dict[str, int] = {}
for r in SCORE_ROWS:
    sizes[r["run_id"]] = sizes.get(r["run_id"], 0) + 1
assert sizes == {"A": 5, "B": 4, "C": 7, "D": 4} and len(SCORE_ROWS) == 20
assert len(RETR_ROWS) == 10

print(f"loaded {len(SCORE_ROWS)} verdict rows (runs {sizes}) and {len(RETR_ROWS)} retrieval rows")
print()
for r in SCORE_ROWS:
    print(f"  {r['run_id']}  {r['instance_id']}  true={r['true_label']:<10} "
          f"pred={r['predicted_label']:<10} conf={r['confidence']}")'''

CODE2 = '''\
def confusion(rows):
    """Confusion cells with 'correct' as the positive class (D-M1)."""
    c = {"TP": 0, "FN": 0, "FP": 0, "TN": 0}
    for r in rows:
        if r["true_label"] == "correct":
            c["TP" if r["predicted_label"] == "correct" else "FN"] += 1
        else:
            c["FP" if r["predicted_label"] == "correct" else "TN"] += 1
    return c


RUNS = ["A", "B", "C", "D"]
CONF = {run: confusion([r for r in SCORE_ROWS if r["run_id"] == run]) for run in RUNS}
CONF["ALL"] = confusion(SCORE_ROWS)

print("TP = true correct, predicted correct   FN = true correct, predicted overfitted")
print("FP = true overfitted, predicted correct   TN = true overfitted, predicted overfitted")
print()
print(f"{'run':<5}{'TP':>4}{'FN':>4}{'FP':>4}{'TN':>4}")
for run in [*RUNS, "ALL"]:
    c = CONF[run]
    print(f"{run:<5}{c['TP']:>4}{c['FN']:>4}{c['FP']:>4}{c['TN']:>4}")
assert CONF["A"] == {"TP": 0, "FN": 2, "FP": 3, "TN": 0}
assert CONF["B"] == {"TP": 1, "FN": 1, "FP": 1, "TN": 1}
assert CONF["C"] == {"TP": 6, "FN": 0, "FP": 1, "TN": 0}
assert CONF["D"] == {"TP": 0, "FN": 0, "FP": 2, "TN": 2}
assert CONF["ALL"] == {"TP": 7, "FN": 3, "FP": 7, "TN": 3}
print()
print("confusion cells match the hand tallies (document §4)")'''

CODE3 = '''\
def classify_metrics(c):
    """Verdict metrics per document §3 + D-M1/D-M3 (Fractions, None = undefined)."""
    n = c["TP"] + c["FN"] + c["FP"] + c["TN"]
    acc = Fraction(c["TP"] + c["TN"], n)

    def ratio(num, den):
        return Fraction(num, den) if den else None

    p_c = ratio(c["TP"], c["TP"] + c["FP"]); r_c = ratio(c["TP"], c["TP"] + c["FN"])
    p_w = ratio(c["TN"], c["TN"] + c["FN"]); r_w = ratio(c["TN"], c["TN"] + c["FP"])

    def f1(p, r):
        if p is None or r is None:
            return None
        return Fraction(0) if (p + r) == 0 else 2 * p * r / (p + r)

    return {"accuracy": acc,
            "P@correct": p_c, "R@correct": r_c, "F1@correct": f1(p_c, r_c),
            "P@overfitted": p_w, "R@overfitted": r_w, "F1@overfitted": f1(p_w, r_w)}


MET = {run: classify_metrics(CONF[run]) for run in CONF}

# Hand-computed values from docs/metrics_hand_computed.md §4 — hard-coded on purpose:
# this is the assertion metrics.py will have to pass the day it is written.
HAND = {
    "A": {"accuracy": Fraction(0), "P@correct": Fraction(0), "R@correct": Fraction(0),
          "F1@correct": Fraction(0), "P@overfitted": Fraction(0), "R@overfitted": Fraction(0),
          "F1@overfitted": Fraction(0)},
    "B": {"accuracy": Fraction(1, 2), "P@correct": Fraction(1, 2), "R@correct": Fraction(1, 2),
          "F1@correct": Fraction(1, 2), "P@overfitted": Fraction(1, 2), "R@overfitted": Fraction(1, 2),
          "F1@overfitted": Fraction(1, 2)},
    "C": {"accuracy": Fraction(6, 7), "P@correct": Fraction(6, 7), "R@correct": Fraction(1),
          "F1@correct": Fraction(12, 13), "P@overfitted": None, "R@overfitted": Fraction(0),
          "F1@overfitted": None},
    "D": {"accuracy": Fraction(1, 2), "P@correct": Fraction(0), "R@correct": None,
          "F1@correct": None, "P@overfitted": Fraction(1), "R@overfitted": Fraction(1, 2),
          "F1@overfitted": Fraction(2, 3)},
    "ALL": {"accuracy": Fraction(1, 2), "P@correct": Fraction(1, 2), "R@correct": Fraction(7, 10),
            "F1@correct": Fraction(7, 12), "P@overfitted": Fraction(1, 2),
            "R@overfitted": Fraction(3, 10), "F1@overfitted": Fraction(3, 8)},
}
for run, expected in HAND.items():
    for name, value in expected.items():
        assert MET[run][name] == value, f"run {run} {name}: computed {MET[run][name]}, hand says {value}"
print("verdict metrics: all 35 values match the hand computation (document §4)")
print()


def show(v):
    return "—" if v is None else f"{v} = {float(v):.3f}"


COLS = ["accuracy", "P@correct", "R@correct", "F1@correct",
        "P@overfitted", "R@overfitted", "F1@overfitted"]
print(f"{'run':<5}" + "".join(f"{c:<18}" for c in COLS))
for run in [*RUNS, "ALL"]:
    print(f"{run:<5}" + "".join(f"{show(MET[run][c]):<18}" for c in COLS))'''

CODE4 = '''\
def oriented_score(r):
    """D-M2: confidence is confidence-in-the-verdict, so AUC ranks on the implied
    P(patch is correct) = confidence if predicted correct, else 1 - confidence."""
    conf = Fraction(r["confidence"])
    return conf if r["predicted_label"] == "correct" else 1 - conf


def auc(rows):
    """Rank-based AUC on the oriented score; ties count 1/2 (D-M3); undefined
    when fewer than two classes are present."""
    pos = [oriented_score(r) for r in rows if r["true_label"] == "correct"]
    neg = [oriented_score(r) for r in rows if r["true_label"] == "overfitted"]
    if not pos or not neg:
        return None
    score = sum(Fraction(1) if p > n else Fraction(1, 2) if p == n else Fraction(0)
                for p in pos for n in neg)
    return score / (len(pos) * len(neg))


AUC = {"ALL": auc(SCORE_ROWS)}
for run in RUNS:
    AUC[run] = auc([r for r in SCORE_ROWS if r["run_id"] == run])

HAND_AUC = {"A": Fraction(0), "B": Fraction(3, 4), "C": Fraction(1), "D": None,
            "ALL": Fraction(137, 200)}
for run, value in HAND_AUC.items():
    assert AUC[run] == value, f"run {run} AUC: computed {AUC[run]}, hand says {value}"
print("AUC: all 5 values match the hand computation (document §4)")
print()
for run in [*RUNS, "ALL"]:
    v = AUC[run]
    line = "— undefined (only one class present)" if v is None else f"{v} = {float(v):.3f}"
    print(f"  run {run}: AUC = {line}")

print()
print("pooled AUC walked row by row (positives only score; ties give 1/2 per negative):")
negs = sorted(oriented_score(r) for r in SCORE_ROWS if r["true_label"] == "overfitted")
total = Fraction(0)
print(f"{'s':>6} {'id':<6}{'negs_below':>12}{'ties_half':>11}{'running':>10}")
for r in sorted(SCORE_ROWS, key=oriented_score, reverse=True):
    if r["true_label"] != "correct":
        continue
    s = oriented_score(r)
    below = sum(1 for n in negs if n < s)
    ties = sum(1 for n in negs if n == s)
    total += below + Fraction(ties, 2)
    print(f"{str(s):>6} {r['instance_id']:<6}{below:>12}{ties / 2:>11}{float(total):>10.1f}")
print(f"  total = {float(total)} of 100 pairs -> AUC = {float(total) / 100:.3f}")
assert total == Fraction(137, 2)  # 68.5'''

MD2 = """\
## Retrieval fixture — 10 instances

Conventions (D-M4): `gold_functions` and `retrieved_locations` are **sets** of
`"path.py::func"` strings (order and duplicates ignored); `hits = |gold ∩ read|`;
`precision = hits / |read|`; `recall = hits / |gold|`; **empty retrieval ⇒ precision := 0 by
convention** (the verifier produced no evidence — scored as failure, keeps every row scoreable);
gold empty would be undefined but never occurs (the dataset builder will assert gold non-empty)."""

CODE5 = '''\
def location_sets(row):
    gold = {x for x in row["gold_functions"].split(";") if x}
    read = {x for x in row["retrieved_locations"].split(";") if x}
    return gold, read


def retrieval_pr(row):
    """Per-instance retrieval precision/recall per D-M4 (Fractions; None = undefined)."""
    gold, read = location_sets(row)
    hits = gold & read
    p = Fraction(len(hits), len(read)) if read else Fraction(0)   # convention: empty read -> 0
    r = Fraction(len(hits), len(gold)) if gold else None
    return gold, read, hits, p, r


COMP = {}
print(f"{'id':<6}{'case':<28}{'|gold|':>7}{'|read|':>7}{'hits':>6}{'precision':>16}{'recall':>14}")
for row in RETR_ROWS:
    gold, read, hits, p, r = retrieval_pr(row)
    COMP[row["instance_id"]] = (p, r)
    ps = "—" if p is None else f"{p} = {float(p):.3f}"
    rs = "—" if r is None else f"{r} = {float(r):.3f}"
    print(f"{row['instance_id']:<6}{row['case']:<28}{len(gold):>7}{len(read):>7}{len(hits):>6}{ps:>16}{rs:>14}")

# the brief's shotgun case, pinned: 20 read, exactly 1 of the 2 gold present
r5 = next(row for row in RETR_ROWS if row["instance_id"] == "R-05")
g5, read5 = location_sets(r5)
assert len(g5) == 2 and len(read5) == 20 and len(g5 & read5) == 1
print()
print("R-05 verified: gold = 2, read = 20, hits = 1 -> precision 1/20 = 0.050, recall 1/2 = 0.500")'''

CODE6 = '''\
HAND_RETR = {
    "R-01": (Fraction(1), Fraction(1)),     "R-02": (Fraction(2, 3), Fraction(2, 3)),
    "R-03": (Fraction(0), Fraction(0)),     "R-04": (Fraction(0), Fraction(0)),
    "R-05": (Fraction(1, 20), Fraction(1, 2)), "R-06": (Fraction(1, 5), Fraction(1)),
    "R-07": (Fraction(1), Fraction(1, 4)),  "R-08": (Fraction(1, 2), Fraction(1)),
    "R-09": (Fraction(2, 3), Fraction(2, 5)), "R-10": (Fraction(1, 2), Fraction(1)),
}
for iid, expected in HAND_RETR.items():
    assert COMP[iid] == expected, f"{iid}: computed {COMP[iid]}, hand says {expected}"
print("retrieval precision/recall: all 10 rows match the hand computation (document §6)")
print()

sum_gold = sum(len(location_sets(row)[0]) for row in RETR_ROWS)
sum_read = sum(len(location_sets(row)[1]) for row in RETR_ROWS)
sum_hits = sum(len(location_sets(row)[0] & location_sets(row)[1]) for row in RETR_ROWS)
micro_p, micro_r = Fraction(sum_hits, sum_read), Fraction(sum_hits, sum_gold)
macro_p = sum(p for p, _ in COMP.values()) / len(COMP)
macro_r = sum(r for _, r in COMP.values()) / len(COMP)
assert (micro_p, micro_r, macro_p, macro_r) == (
    Fraction(13, 44), Fraction(1, 2), Fraction(11, 24), Fraction(349, 600))
print(f"sums: hits={sum_hits}  |read|={sum_read}  |gold|={sum_gold}")
print(f"micro-P = {micro_p} = {float(micro_p):.4f}    micro-R = {micro_r} = {float(micro_r):.4f}")
print(f"macro-P = {macro_p} = {float(macro_p):.4f}    macro-R = {macro_r} = {float(macro_r):.4f}")
print()
print("aggregates match the hand computation; macro is the headline per D-M4.")
print("The 16-point micro/macro precision gap is almost entirely R-05: one row owns")
print(f"{20}/{sum_read} = {20 / sum_read:.0%} of the pooled read denominator.")'''

MD3 = """\
## What this pins

1. `evaluation/metrics.py` must reproduce every number above from the two fixture CSVs — the
   assertions here are its acceptance test (`Rules.md` R6.1).
2. The D-M2 orientation is the trap: implemented backwards, run A's AUC comes out 1.0 instead
   of 0.0, and the fixture catches it on day one.
3. Undefined handling (D-M3) and the retrieval conventions (D-M4) are decisions, not details —
   they are recorded in `docs/metrics_hand_computed.md` §1 and §8, where Anurag can rule on them.
4. Every table the project publishes reports both classes with explicit suffixes — a bare
   "precision" is a bug in the document (D-M1)."""

nb = nbformat.v4.new_notebook()
nb.metadata["kernelspec"] = {"display_name": "Python 3", "language": "python", "name": "python3"}
nb.metadata["language_info"] = {"name": "python", "version": "3.11"}
nb.cells = [
    nbformat.v4.new_markdown_cell(MD1),
    nbformat.v4.new_code_cell(CODE1),
    nbformat.v4.new_code_cell(CODE2),
    nbformat.v4.new_code_cell(CODE3),
    nbformat.v4.new_code_cell(CODE4),
    nbformat.v4.new_markdown_cell(MD2),
    nbformat.v4.new_code_cell(CODE5),
    nbformat.v4.new_code_cell(CODE6),
    nbformat.v4.new_markdown_cell(MD3),
]

client = NotebookClient(nb, timeout=120, kernel_name="python3",
                        resources={"metadata": {"path": REPO}})
client.execute(cwd=REPO)

for i, cell in enumerate(nb.cells):
    if cell.cell_type == "code":
        outs = []
        for o in cell.outputs:
            if o.output_type == "stream":
                outs.append(o.text)
            elif o.output_type == "error":
                outs.append("ERROR: " + o.ename + ": " + o.evalue)
        text = "".join(outs)
        status = "ERROR" if any(o.output_type == "error" for o in cell.outputs) else "ok"
        print(f"--- cell {i}: {status} ---")
        print(text[:600])

nbformat.write(nb, OUT)
print("\nnotebook written to", OUT)
