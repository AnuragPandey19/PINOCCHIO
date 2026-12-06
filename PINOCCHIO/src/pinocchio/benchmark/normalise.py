"""Make every patch look the same, so a verdict can only come from what the code does.

Owner: Anurag (`benchmark/`).

Why (measured 5 Dec 2026 on Multi_Benchmarks.zip, 7,794 patches): correct and
overfitting patches were produced by different tools, and the formatting alone
gives the label away. A lookup on six formatting features - never reading the
code - is right 96.95% of the time (majority baseline 65.7%):

* Bugs.jar and Bears: every correct patch starts "diff --git a/...", every
  overfitting one has "--- jd-result-.../mutant-11/a-File.java 2021-08-09 ..."
  style headers with timestamps - 100% separable.
* Defects4J: 814 of 2,315 overfitting patches have their indentation stripped;
  only 30 of 1,468 correct ones do.

A model shown the raw files can "detect overfitting" by spotting a timestamp.
A second leak appeared after fixing the first: 401 Defects4J overfitting patches
are bare code fragments with NO file header and NO hunk line, while every correct
patch has both. File names cannot be invented for them. So every patch is reduced
to its code lines only:

1. `diff --git`, `index`, mode lines, file headers (`---`/`+++`) and hunk headers
   (`@@ ... @@`) are all dropped - for every patch, so none has them.
2. Separate hunks/files are joined by one neutral line: `...`.
3. Every code line keeps its marker (' ', '+', '-') but loses leading and
   trailing whitespace - the only way to make stripped and unstripped
   indentation identical. Java does not depend on indentation.
4. Blank context lines and "\\ No newline at end of file" are dropped.
6. Within every run of changed lines, removed ('-') lines come first, then added
   ('+') lines. Tools differ in this order, and flipping the reversed Defects4J
   diffs would otherwise put '+' first only in those files - another tell.
5. Unchanged context is trimmed to at most CONTEXT_LINES (3) lines on each side
   of a change. Tools emit different amounts of context; untrimmed, the context
   count alone predicted the label 78% of the time (measured 5 Dec 2026).

What remains is what the patch does. Patch SIZE (lines added/removed) is kept: it
is part of what a reviewer sees, not a tool fingerprint - but `structure_report()`
measures how much it alone predicts, so that is reported, not hidden.

`leakage_report()` re-measures the format-only lookup after normalising; the
runner refuses to start if it is still far above the majority baseline.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from collections.abc import Iterable
from pathlib import PurePosixPath

_HEADER = re.compile(r"^(---|\+\+\+) (\S+)")
_HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
_SKIP_PREFIXES = (
    "diff ", "index ", "new file mode", "deleted file mode", "old mode", "new mode",
    "similarity index", "rename from", "rename to", "Only in ", "\\ No newline",
)


def _clean_name(path: str) -> str:
    name = PurePosixPath(path.strip()).name
    return re.sub(r"^[ab]-", "", name)  # "a-Document.java" -> "Document.java"


CONTEXT_LINES = 3


def _trim_context(part: list[str], keep: int = CONTEXT_LINES) -> list[str]:
    """Keep at most `keep` context lines before/after each run of +/- lines."""
    changed = [i for i, ln in enumerate(part) if ln[:1] in "+-"]
    if not changed:
        return part[:keep]
    out = []
    for i, ln in enumerate(part):
        if ln[:1] in "+-" or any(abs(i - c) <= keep for c in changed):
            out.append(ln)
    return out


def _order_changes(part: list[str]) -> list[str]:
    """Removed lines before added lines inside each contiguous run of changes."""
    out: list[str] = []
    run: list[str] = []
    for ln in [*part, " "]:  # sentinel flushes the last run
        if ln[:1] in "+-":
            run.append(ln)
            continue
        out.extend([x for x in run if x[0] == "-"] + [x for x in run if x[0] == "+"])
        run = []
        out.append(ln)
    return out[:-1]


def normalise_patch(text: str) -> str:
    out: list[str] = []
    pending_break = False
    for raw in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if not raw or raw.startswith(_SKIP_PREFIXES):
            continue
        if _HEADER.match(raw) and raw.startswith(("--- ", "+++ ")):
            pending_break = True
            continue
        if _HUNK.match(raw):
            pending_break = True
            continue
        marker, body = raw[0], raw[1:].strip()
        if marker not in " +-":
            continue  # free text some tools put between files
        if marker == " " and not body:
            continue
        if pending_break and out and out[-1] != "...":
            out.append("...")
        pending_break = False
        out.append(f"{marker}{body}")
    parts: list[list[str]] = [[]]
    for ln in out:
        if ln == "...":
            parts.append([])
        else:
            parts[-1].append(ln)
    trimmed = [_trim_context(_order_changes(p)) for p in parts if p]
    lines = [ln for i, p in enumerate(trimmed) for ln in ([*(["..."] if i else []), *p])]
    return "\n".join(lines) + ("\n" if lines else "")


def reverse_patch(text: str) -> str:
    """Swap the direction of a unified diff: '+' lines become '-' and vice versa.

    Why (measured 5 Dec 2026): the 1,225 Defects4J developer patches in
    Multi_Benchmarks.zip are stored FIXED -> BUGGY (a known Defects4J convention).
    E.g. Chart-11's real fix is p1.getPathIterator -> p2.getPathIterator, but the
    "correct" file changes p2 back to p1. Only 8% of them add more lines than they
    remove, against 72% (Bugs.jar) and 64% (Bears) developer fixes. Shown as-is, a
    reviewer would see the bug being INTRODUCED. File headers and hunk headers are
    dropped by normalise_patch anyway, so only the body markers are swapped here.
    """
    out = []
    for line in text.replace("\r\n", "\n").split("\n"):
        if line.startswith(("+++", "---")) or not line:
            out.append(line)
        elif line[0] == "+":
            out.append("-" + line[1:])
        elif line[0] == "-":
            out.append("+" + line[1:])
        else:
            out.append(line)
    return "\n".join(out)


def structure_counts(text: str) -> tuple[int, int, int, int]:
    """Lines added, removed, context, and number of parts - size only, no content."""
    lines = text.splitlines()
    return (
        sum(1 for ln in lines if ln.startswith("+")),
        sum(1 for ln in lines if ln.startswith("-")),
        sum(1 for ln in lines if ln.startswith(" ")),
        1 + sum(1 for ln in lines if ln == "..."),
    )


def format_features(text: str) -> tuple[object, ...]:
    """The formatting features that leaked the label in the raw data."""
    lines = text.splitlines()
    header = next((ln for ln in lines if ln.startswith("--- ")), "")
    return (
        text.startswith("diff --git"),
        header.startswith("--- a/"),
        bool(re.search(r"\d{4}-\d\d-\d\d \d\d:\d\d", header)),
        bool(re.search(r"jd-result|mutant|/tmp/|buggy|fixed", header, re.I)),
        any(ln.startswith(("+\t", "+ ", "-\t", "- ")) for ln in lines),
        bool(re.search(r"^@@ .* @@ \S", text, re.M)),
        bool(re.search(r"^--- ", text, re.M)),
        bool(re.search(r"^@@", text, re.M)),
        any(ln in ("+", "-") for ln in lines),
    )


def leakage_report(items: Iterable[tuple[str, str, str]]) -> dict[str, float]:
    """items: (label, benchmark, patch_text). Accuracy of a format-only lookup vs baseline.

    The lookup is fitted and scored on the same data, so it is an UPPER bound on
    what formatting alone could reveal - the right direction for a safety check.
    """
    groups: dict[tuple[object, ...], Counter[str]] = defaultdict(Counter)
    labels: Counter[str] = Counter()
    for label, benchmark, text in items:
        groups[(benchmark, *format_features(text))][label] += 1
        labels[label] += 1
    n = sum(labels.values())
    return {
        "n": float(n),
        "format_only_accuracy": sum(max(c.values()) for c in groups.values()) / n,
        "majority_baseline": max(labels.values()) / n,
    }


def structure_report(items: Iterable[tuple[str, str, str]], folds: int = 5, seed: int = 42) -> dict[str, float]:
    """How well patch SIZE alone predicts the label (cross-validated decision tree).

    Unlike formatting, size is legitimate evidence; this number is reported so a
    model's accuracy can be compared with what size alone already achieves.
    """
    from sklearn.model_selection import StratifiedKFold, cross_val_score
    from sklearn.tree import DecisionTreeClassifier

    rows = list(items)
    # Benchmark as a fixed integer code. (Was hash(b) % 7: Python salts str hashes per
    # process, so the feature - and the reported accuracy - changed from run to run:
    # 79.8% in one run, 81.8% in another. Found 6 Dec 2026.)
    codes = {b: i for i, b in enumerate(sorted({b for _l, b, _t in rows}))}
    x = [[*structure_counts(t), codes[b]] for _l, b, t in rows]
    y = [1 if lab == "correct" else 0 for lab, _b, _t in rows]
    cv = StratifiedKFold(n_splits=folds, shuffle=True, random_state=seed)
    scores = cross_val_score(DecisionTreeClassifier(max_depth=6, random_state=seed), x, y, cv=cv)
    return {"size_only_cv_accuracy": float(scores.mean()), "majority_baseline": max(sum(y), len(y) - sum(y)) / len(y)}
