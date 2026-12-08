"""Write paper/numbers.tex: every number the paper quotes, computed here from data and run files.

    python scripts/make_paper_numbers.py            # from PINOCCHIO/
    python scripts/make_paper_numbers.py --out ../paper/numbers.tex

Nothing in the paper is typed by hand. Dataset numbers come from Multi_Benchmarks.zip;
result numbers come from each run's summary.json and results.jsonl. A run that is not
finished (or not scored) gives \\TBD in red, never a guess.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import zipfile
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT.parent / "src"))
sys.path.insert(0, str(ROOT))

from pinocchio_research.benchmark.dataset import load_patches, matched_sample  # noqa: E402
from pinocchio_research.benchmark.normalise import (
    leakage_report,
    structure_counts,
    structure_report,
)
from pinocchio_research.benchmark.metrics import auc  # noqa: E402
from pinocchio_research.benchmark.rules import all_model_uncertain  # noqa: E402
from pinocchio_research.benchmark.runner import latest_per_patch  # noqa: E402

RESULTS = ROOT / "experiments" / "results"
DEV = "e1_qwen-qwen3-14b_patch-only-v2_d2_apr_s42_dev10p"
TEST = "e1_qwen-qwen3-14b_patch-only-v2_d2_apr_s42_150p"
TBD = r"\textcolor{red}{TBD}"


def pct(x: float | None, digits: int = 1) -> str:
    return TBD if x is None else f"{100 * x:.{digits}f}\\%"


def frac(r: dict | None) -> str:
    if not r or r.get("value") is None:
        return TBD
    lo, hi = r["ci95"]
    return f"{100 * r['value']:.1f}\\% ({r['k']}/{r['n']}; CI {100 * lo:.1f}--{100 * hi:.1f})"


def kn(r: dict | None) -> str:
    return TBD if not r or r.get("value") is None else f"{r['k']}/{r['n']}"


def num(x: object) -> str:
    return TBD if x is None else (f"{x:,}" if isinstance(x, int) else str(x))


def macro(name: str, value: str) -> str:
    return f"\\newcommand{{\\{name}}}{{{value}}}"


def dataset_numbers(zip_path: Path) -> dict[str, str]:
    patches, skipped = load_patches(zip_path)
    out: dict[str, str] = {}
    lab = Counter(p.label for p in patches)
    out.update(NTotal=num(len(patches)), NCorrect=num(lab["correct"]), NOverfit=num(lab["overfitting"]),
               NEmpty=num(skipped["empty_after_normalising"]))
    dev_correct = sum(1 for p in patches if p.label == "correct" and p.origin == "developer")
    out.update(NDevCorrect=num(dev_correct), NAprCorrect=num(lab["correct"] - dev_correct),
               NAprOverfit=num(sum(1 for p in patches if p.label == "overfitting" and p.origin == "apr")),
               NReversed=num(sum(p.reversed_fix for p in patches)))

    # raw text, exactly as stored in the archive
    raw: dict[str, str] = {}
    with zipfile.ZipFile(zip_path) as z:
        for p in patches:
            raw[p.patch_id] = z.read(p.patch_id).decode("utf-8", errors="ignore")
    raw_leak = leakage_report([(p.label, p.benchmark, raw[p.patch_id]) for p in patches])
    norm_leak = leakage_report([(p.label, p.benchmark, p.text) for p in patches])
    out.update(FmtRaw=pct(raw_leak["format_only_accuracy"]), FmtNorm=pct(norm_leak["format_only_accuracy"]),
               Majority=pct(norm_leak["majority_baseline"]))
    out["SizeAll"] = pct(structure_report([(p.label, p.benchmark, p.text) for p in patches])["size_only_cv_accuracy"])
    out["SizeRaw"] = pct(structure_report([(p.label, p.benchmark, raw[p.patch_id]) for p in patches])["size_only_cv_accuracy"])

    def more_adds(group: list) -> str:
        counts = []
        for p in group:
            lines = raw[p.patch_id].splitlines()
            a = sum(1 for ln in lines if ln.startswith("+") and not ln.startswith("+++"))
            r = sum(1 for ln in lines if ln.startswith("-") and not ln.startswith("---"))
            counts.append(a > r)
        return pct(sum(counts) / len(counts), 0)

    out["AddsDfourJDev"] = more_adds([p for p in patches if p.reversed_fix])
    out["AddsBugsjarDev"] = more_adds([p for p in patches if p.benchmark == "Bugsjar" and p.origin == "developer"])
    out["AddsBearsDev"] = more_adds([p for p in patches if p.benchmark == "Bears" and p.origin == "developer"])

    apr = [p for p in patches if p.origin == "apr"]
    apr_leak = leakage_report([(p.label, p.benchmark, p.text) for p in apr])
    out.update(NAprPool=num(len(apr)), AprMajority=pct(apr_leak["majority_baseline"]))
    out["FmtPool"] = pct(apr_leak["format_only_accuracy"])
    out["SizePool"] = pct(structure_report([(p.label, p.benchmark, p.text) for p in apr])["size_only_cv_accuracy"])
    test = matched_sample(apr, 150, seed=42)
    t_items = [(p.label, p.benchmark, p.text) for p in test]
    out.update(NTestSample=num(len(test)), FmtTest=pct(leakage_report(t_items)["format_only_accuracy"]),
               SizeTest=pct(structure_report(t_items)["size_only_cv_accuracy"]),
               TestBenchmarks=", ".join(sorted({p.benchmark for p in test})))
    cells = Counter((p.cell, p.label) for p in apr)
    out["NAprPairs"] = num(sum(min(cells[(c, "correct")], cells[(c, "overfitting")]) for c in {c for c, _ in cells}))
    sizes = [structure_counts(p.text)[0] + structure_counts(p.text)[1] for p in test]
    out["MedianChanged"] = num(int(statistics.median(sizes)))
    return out


def run_numbers(prefix: str, run: str) -> dict[str, str]:
    d = RESULTS / run
    s_path, r_path = d / "summary.json", d / "results.jsonl"
    keys = ["Judged", "Errors", "CovA", "AccA", "FarA", "FrrA", "CovB", "AccB", "FarB", "FrrB", "CovP", "AccP", "FarP",
            "FrrP", "KCovA", "KCovB", "KCovP", "KAccA", "KFarA", "KFrrA", "KAccB", "KFarB", "KFrrB", "KAccP", "KFarP", "KFrrP",
            "AucModel", "AucShare", "UnsureC", "UnsureO", "TierOneAuc", "MedSec", "MedPrompt", "MedOutput",
            "MaxOutput", "Thinking", "TotalTokens", "VerdA", "VerdB", "VerdP", "RetriedLines",
            "AucLo", "AucHi", "AucP", "AucDecided", "NDecidedModel", "HedgeOverShare"]
    out = {prefix + k: TBD for k in keys}
    if not s_path.is_file():
        return out
    s = json.loads(s_path.read_text(encoding="utf-8"))
    if "by_rule" not in s:  # scored before the rules existed
        return out
    a, b, p = s["by_rule"]["A"], s["by_rule"]["B"], s["by_rule"]["pipeline"]
    for tag, r in (("A", a), ("B", b), ("P", p)):
        out[prefix + "Cov" + tag] = frac(r["coverage"])
        out[prefix + "Acc" + tag] = frac(r["selective_accuracy"])
        out[prefix + "Far" + tag] = frac(r["false_accept_rate"])
        out[prefix + "Frr" + tag] = frac(r["false_reject_rate"])
        out[prefix + "KCov" + tag] = kn(r["coverage"])
        out[prefix + "KAcc" + tag] = kn(r["selective_accuracy"])
        out[prefix + "KFar" + tag] = kn(r["false_accept_rate"])
        out[prefix + "KFrr" + tag] = kn(r["false_reject_rate"])
        v = r["verdicts"]
        out[prefix + "Verd" + tag] = f"{v.get('ACCEPT', 0)}/{v.get('REJECT', 0)}/{v.get('ABSTAIN', 0)}"
    out.update({prefix + "Judged": num(a["ok"]), prefix + "Errors": num(a["errors"]),
                prefix + "AucModel": f"{a['auc_model_score']:.3f}" if a["auc_model_score"] is not None else TBD,
                prefix + "AucShare": f"{a['auc_support_share']:.3f}" if a["auc_support_share"] is not None else TBD,
                prefix + "UnsureC": num(s["all_model_jurors_uncertain"]["correct"]),
                prefix + "UnsureO": num(s["all_model_jurors_uncertain"]["overfitting"]),
                prefix + "TierOneAuc": f"{s['baselines']['tier1_auc']:.3f}",
                prefix + "MedSec": f"{a['median_seconds']:.0f}",
                prefix + "Thinking": num(a["thinking_tokens"]), prefix + "TotalTokens": num(a["total_tokens"]),
                prefix + "RetriedLines": num(s.get("replaced_by_retry", 0))})
    recs = latest_per_patch([json.loads(x) for x in r_path.read_text(encoding="utf-8").splitlines() if x.strip()])
    calls = [c for r in recs if r.get("status") == "ok" for c in r["model_calls"] if c.get("ok")]
    ok = [r for r in recs if r.get("status") == "ok" and r.get("model_score") is not None]
    if ok:
        import random

        sc = [r["model_score"] for r in ok]
        y = [1 if r["label"] == "correct" else 0 for r in ok]
        obs = auc(sc, y)
        rng = random.Random(42)  # fixed seed: the paper's numbers are reproducible
        boots = []
        for _ in range(2000):  # percentile bootstrap over patches
            idx = [rng.randrange(len(sc)) for _ in sc]
            v = auc([sc[i] for i in idx], [y[i] for i in idx])
            if v is not None:
                boots.append(v)
        boots.sort()
        out[prefix + "AucLo"] = f"{boots[int(0.025 * len(boots))]:.3f}"
        out[prefix + "AucHi"] = f"{boots[int(0.975 * len(boots)) - 1]:.3f}"
        perm = 0
        for _ in range(2000):  # label-permutation test of AUC > 0.5
            yy = y[:]
            rng.shuffle(yy)
            perm += auc(sc, yy) >= obs
        pval = (perm + 1) / 2001
        out[prefix + "AucP"] = "$p<0.001$" if pval < 0.001 else f"$p={pval:.3f}$"
        dec = [r for r in ok if not all_model_uncertain(r)]
        if dec:
            v = auc([r["model_score"] for r in dec], [1 if r["label"] == "correct" else 0 for r in dec])
            out[prefix + "AucDecided"] = TBD if v is None else f"{v:.3f}"
            out[prefix + "NDecidedModel"] = num(len(dec))
        hedged = [r for r in ok if all_model_uncertain(r)]
        if hedged:
            out[prefix + "HedgeOverShare"] = pct(sum(r["label"] == "overfitting" for r in hedged) / len(hedged), 0)
    if calls:
        out[prefix + "MedPrompt"] = num(int(statistics.median(c["prompt_tokens"] for c in calls)))
        out[prefix + "MedOutput"] = num(int(statistics.median(c["output_tokens"] for c in calls)))
        out[prefix + "MaxOutput"] = num(max(c["output_tokens"] for c in calls))
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--zip", default=str(ROOT / "data" / "Multi_Benchmarks.zip"))
    ap.add_argument("--out", default=str(ROOT.parent / "paper" / "numbers.tex"))
    args = ap.parse_args()
    values = {**dataset_numbers(Path(args.zip)), **run_numbers("Dev", DEV), **run_numbers("Test", TEST)}
    lines = ["% GENERATED by PINOCCHIO/scripts/make_paper_numbers.py - do not edit by hand.",
             "% Re-run the script after a run finishes; TBD marks numbers that do not exist yet."]
    lines += [macro(k, v) for k, v in values.items()]
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")
    missing = sorted(k for k, v in values.items() if v == TBD)
    print(f"wrote {out} ({len(values)} numbers; {len(missing)} still TBD)")
    if missing:
        print("TBD:", ", ".join(missing))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
