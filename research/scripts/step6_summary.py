r"""Step 6, part 3: summarise runs.jsonl. No model calls. Every number printed is a v4 number.

    .venv\Scripts\python.exe research\scripts\step6_summary.py

Per arm: how many runs worked, Rule A coverage (share with a verdict) and accuracy when it gives
one, Rule B accuracy, and the AUC of the jury score (correct patches should score higher than
overfitting ones; 0.5 = chance). Also, for each patch, whether full_v4 moved its score the right
way (up for correct, down for overfitting). The 95% interval comes from 2,000 bootstrap resamples
of the patches; with 30 patches it is wide, and the summary says so.
"""

from __future__ import annotations

import argparse
import json
import random
from pathlib import Path

EXP = Path(__file__).resolve().parents[1] / "experiments" / "v4_step6"


def auc(rows: list[dict]) -> float | None:
    pos = [r["jury_score"] for r in rows if r["label"] == "correct"]
    neg = [r["jury_score"] for r in rows if r["label"] == "overfitting"]
    if not pos or not neg:
        return None
    wins = sum(1.0 if p > n else 0.5 if p == n else 0.0 for p in pos for n in neg)
    return wins / (len(pos) * len(neg))


def arm_stats(rows: list[dict]) -> dict:
    ok = [r for r in rows if r["status"] == "ok" and r.get("jury_score") is not None]
    decided = [r for r in ok if r["rule_a"] != "ABSTAIN"]
    right = sum((r["rule_a"] == "ACCEPT") == (r["label"] == "correct") for r in decided)
    b_right = sum((r["rule_b"] == "ACCEPT") == (r["label"] == "correct") for r in ok if r["rule_b"] != "ABSTAIN")
    return {
        "runs": len(rows), "ok": len(ok), "failed": len(rows) - len(ok),
        "rule_a_coverage": f"{len(decided)}/{len(ok)}",
        "rule_a_right_when_deciding": f"{right}/{len(decided)}",
        "rule_b_right": f"{b_right}/{len(ok)}",
        "auc_jury_score": None if auc(ok) is None else round(auc(ok), 3),
        "median_seconds": sorted(r["seconds"] for r in ok)[len(ok) // 2] if ok else None,
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", default=str(EXP / "runs.jsonl"))
    args = ap.parse_args()
    rows = [json.loads(line) for line in Path(args.runs).read_text(encoding="utf-8").splitlines() if line.strip()]
    latest = {}
    for r in rows:  # a resumed run may repeat a patch; keep the last record
        latest[(r["patch_id"], r["arm"])] = r
    by_arm = {arm: [r for (p, a), r in latest.items() if a == arm] for arm in ("patch_only", "full_v4")}
    out = {"label": "v4 step 6 measurement - not comparable to the frozen v3 numbers (different patches, rebuilt diffs)",
           **{arm: arm_stats(rows) for arm, rows in by_arm.items()}}

    pairs = {}
    for (p, a), r in latest.items():
        if r["status"] == "ok" and r.get("jury_score") is not None:
            pairs.setdefault(p, {})[a] = r
    both = [v for v in pairs.values() if len(v) == 2]
    right_way = sum((v["full_v4"]["jury_score"] - v["patch_only"]["jury_score"]) * (1 if v["full_v4"]["label"] == "correct" else -1) > 0
                    for v in both)
    same = sum(v["full_v4"]["jury_score"] == v["patch_only"]["jury_score"] for v in both)
    out["score_moved_the_right_way_with_code"] = f"{right_way}/{len(both)} (unchanged: {same})"

    rng, diffs = random.Random(0), []
    for _ in range(2000):
        sample = [rng.choice(both) for _ in both]
        a_full = auc([v["full_v4"] for v in sample])
        a_patch = auc([v["patch_only"] for v in sample])
        if a_full is not None and a_patch is not None:
            diffs.append(a_full - a_patch)
    diffs.sort()
    if diffs:
        lo, hi = diffs[int(0.025 * len(diffs))], diffs[int(0.975 * len(diffs)) - 1]
        out["auc_difference_full_minus_patch_only_95ci"] = [round(lo, 3), round(hi, 3)]
        out["reading"] = ("interval includes 0: no clear difference at this sample size" if lo <= 0 <= hi
                          else "full_v4 better" if lo > 0 else "full_v4 worse")
    print(json.dumps(out, indent=1))
    (Path(args.runs).parent / "summary.json").write_text(json.dumps(out, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
