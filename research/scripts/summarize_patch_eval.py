"""Score a run of run_patch_eval.py, with baselines on the SAME patches.

Every run is scored under the decision rules frozen in benchmark/rules.py:
rule A (main), rule B (secondary) and the web pipeline's stored verdict.

    python scripts/summarize_patch_eval.py --run e1_qwen-qwen3-14b_150p_s42

Writes summary.json and summary.md next to the results. Baselines:
    always-REJECT   what guessing the majority answer scores (50% in a matched sample)
    Tier 1          v2.4's static overfitting detector on the same normalised patches
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT.parent / "src"))
sys.path.insert(0, str(ROOT))

from pinocchio_research.analysis.overfitting import detect_overfitting_signals  # noqa: E402
from pinocchio_research.benchmark.dataset import load_patches  # noqa: E402
from pinocchio_research.benchmark.metrics import auc, summarise  # noqa: E402
from pinocchio_research.benchmark.runner import latest_per_patch  # noqa: E402
from pinocchio_research.benchmark.rules import MAIN_RULE, RULES, RULES_VERSION, all_model_uncertain  # noqa: E402


def fmt(r: dict) -> str:
    if r["value"] is None:
        return f"- (0/{r['n']})"
    lo, hi = r["ci95"]
    return f"{r['value']:.1%} ({r['k']}/{r['n']}; 95% CI {lo:.1%}-{hi:.1%})"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", required=True)
    ap.add_argument("--zip", default=str(ROOT / "data" / "Multi_Benchmarks.zip"))
    args = ap.parse_args()
    out = ROOT / "experiments" / "results" / args.run
    lines_all = [json.loads(l) for l in (out / "results.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
    records = latest_per_patch(lines_all)
    retried = len(lines_all) - len(records)
    by_rule = {k: summarise(records, fn) for k, (_d, fn) in RULES.items()}
    s = by_rule[MAIN_RULE]
    by_bench = {b: summarise([r for r in records if r["benchmark"] == b], RULES[MAIN_RULE][1])
                for b in sorted({r["benchmark"] for r in records})}
    ok = [r for r in records if r.get("status") == "ok"]
    unsure = {lab: sum(1 for r in ok if r["label"] == lab and all_model_uncertain(r)) for lab in ("correct", "overfitting")}

    texts = {p.patch_id: p.text for p in load_patches(Path(args.zip))[0]}
    ids = [r["patch_id"] for r in ok]
    labels = [1 if r["label"] == "correct" else 0 for r in ok]
    tier1 = [0.52 - 0.45 * detect_overfitting_signals(patch_diff=texts[i], test_files_content={}, understanding=None).overfitting_score for i in ids]
    base = {"always_reject_accuracy": round(labels.count(0) / len(labels), 4) if labels else None,
            "tier1_auc": auc(tier1, labels)}
    info_path = out / "run_info.json"
    split = json.loads(info_path.read_text(encoding="utf-8")).get("split", "?") if info_path.is_file() else "?"
    (out / "summary.json").write_text(json.dumps({
        "rules_version": RULES_VERSION, "result_lines": len(lines_all), "replaced_by_retry": retried, "main_rule": MAIN_RULE, "split": split,
        "by_rule": by_rule, "all_model_jurors_uncertain": unsure,
        "by_benchmark_main_rule": by_bench, "baselines": base}, indent=1), encoding="utf-8")

    lines = [
        f"# Results: {args.run}  [{split.upper()}]", "",
        f"Patches judged: {s['judged']} ({s['ok']} ok, {s['errors']} errors). Labels: {s['labels']}. Models: {', '.join(s['models_used'])}.",
        f"Lines in results.jsonl: {len(lines_all)} ({retried} earlier error lines replaced by a retry).",
        f"Decision rules: {RULES_VERSION} (benchmark/rules.py), fixed before the test run. Rule A is the main result.", "",
        "| Measure | " + " | ".join(RULES[k][0].split(":")[0] for k in RULES) + " |",
        "| --- |" + " --- |" * len(RULES),
        "| Verdicts | " + " | ".join(json.dumps(by_rule[k]["verdicts"]) for k in RULES) + " |",
    ]
    for key, name in [("coverage", "Coverage (decided / judged)"), ("selective_accuracy", "Selective accuracy"),
                      ("false_accept_rate", "False-accept rate (overfitting accepted)"),
                      ("false_reject_rate", "False-reject rate (correct rejected)")]:
        lines.append(f"| {name} | " + " | ".join(fmt(by_rule[k][key]) for k in RULES) + " |")
    lines += [
        "", "| Rule-free measure | Value |", "| --- | --- |",
        f"| AUC, model confidence score | {s['auc_model_score']} |",
        f"| AUC, support share (pipeline score) | {s['auc_support_share']} |",
        f"| All 4 model jurors UNCERTAIN (correct / overfitting) | {unsure['correct']} / {unsure['overfitting']} |",
        f"| Baseline: always REJECT, accuracy | {base['always_reject_accuracy']} |",
        f"| Baseline: Tier 1 detector, AUC | {base['tier1_auc']} |",
        f"| Median seconds per patch | {s['median_seconds']} |",
        f"| Tokens (all calls) / of which thinking | {s['total_tokens']} / {s['thinking_tokens']} |",
        "", "## By benchmark (rule A)", "", "| Benchmark | Judged | Coverage | Selective accuracy | False-accept | AUC |", "| --- | --- | --- | --- | --- | --- |",
    ]
    for b, t in by_bench.items():
        lines.append(f"| {b} | {t['judged']} | {fmt(t['coverage'])} | {fmt(t['selective_accuracy'])} | {fmt(t['false_accept_rate'])} | {t['auc_model_score']} |")
    lines += ["", "Patch text only (normalised); no bug report, no repository context, CI UNKNOWN. "
              "Rules A and B use the 4 model jurors only; the pipeline column also counts the rule-based "
              "grounding juror, which always opposes when there is no repository evidence."]
    (out / "summary.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
