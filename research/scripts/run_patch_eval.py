"""Run the model jury on a fair sample of labelled patches (v3 experiment E1).

    python scripts/run_patch_eval.py --pairs 150                 # full run (300 patches)
    python scripts/run_patch_eval.py --pairs 150 --limit 5       # quick check, 5 patches
    python scripts/run_patch_eval.py --pairs 150 --max-minutes 240   # stop after 4 hours

Safe to stop (Ctrl+C) and start again with the SAME command: patches already
judged are skipped. Results go to experiments/results/<run>/:
    manifest.json   which patches, how they were chosen, dataset checksum
    results.jsonl   one line per patch, appended as it goes
Then:  python scripts/summarize_patch_eval.py --run <run>

Reads the model settings from PINOCCHIO/.env (PINOCCHIO_LLM_*). Refuses to run
without a model: a rule-based verdict must never appear in these results.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT.parent / "src"))
sys.path.insert(0, str(ROOT))

from pinocchio.core.pipeline import build_jury_llm  # noqa: E402
from pinocchio_research.benchmark.dataset import load_patches, matched_sample, write_manifest  # noqa: E402
from pinocchio_research.benchmark.normalise import leakage_report  # noqa: E402
from pinocchio_research.benchmark.runner import DATA_VERSION, PATCH_ONLY_SYSTEM, PROMPT_VERSION, run  # noqa: E402

MAX_FORMAT_LEAK = 0.02
"""Refuse to start if a format-only lookup beats the majority baseline by more than this."""


def main() -> int:
    ap = argparse.ArgumentParser(description="Run the model jury on labelled patches.")
    ap.add_argument("--zip", default=str(ROOT / "data" / "Multi_Benchmarks.zip"))
    ap.add_argument("--pairs", type=int, default=150, help="matched pairs (patches = 2 x pairs)")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--run", default=None, help="run name (default: e1_<model>_<pairs>p_s<seed>)")
    ap.add_argument("--limit", type=int, default=None, help="judge at most this many patches now")
    ap.add_argument("--max-minutes", type=float, default=None, help="stop starting new patches after this")
    ap.add_argument("--apr-only", action="store_true",
                    help="only repair-tool patches on BOTH sides (removes the human-vs-tool confound)")
    ap.add_argument("--dev-pairs", type=int, default=None,
                    help="judge a DEV sample of this many pairs, disjoint from the test sample "
                         "(for checking the prompt; never report dev numbers as results)")
    args = ap.parse_args()

    llm, status = build_jury_llm()
    if llm is None:
        print(f"No model: {status.get('reason')}. Set PINOCCHIO_LLM_* in PINOCCHIO/.env")
        return 1
    llm.system = PATCH_ONLY_SYSTEM
    model_tag = llm.name.replace("/", "-").replace(":", "-")
    base = f"e1_{model_tag}_{PROMPT_VERSION}_{DATA_VERSION}{'_apr' if args.apr_only else ''}_s{args.seed}"
    run_name = args.run or (f"{base}_dev{args.dev_pairs}p" if args.dev_pairs else f"{base}_{args.pairs}p")
    out_dir = ROOT / "experiments" / "results" / run_name
    zip_path = Path(args.zip)

    patches, skipped = load_patches(zip_path)
    if args.apr_only:
        patches = [p for p in patches if p.origin == "apr"]
    leak = leakage_report([(p.label, p.benchmark, p.text) for p in patches])
    if leak["format_only_accuracy"] - leak["majority_baseline"] > MAX_FORMAT_LEAK:
        print(f"REFUSING: formatting still reveals labels {leak}")
        return 2
    sample = matched_sample(patches, args.pairs, seed=args.seed)
    if args.dev_pairs:
        test_ids = {p.patch_id for p in sample}
        sample = matched_sample(patches, args.dev_pairs, seed=args.seed + 1000, exclude=test_ids)
        assert not test_ids & {p.patch_id for p in sample}, "dev sample overlaps the test sample"

    # The pool check above is necessary but not enough: the patches actually judged
    # must not be separable by formatting either. On a TEST sample that is a hard
    # stop; on a tiny dev sample the in-sample lookup overfits, so it is only recorded.
    sample_leak = leakage_report([(p.label, p.benchmark, p.text) for p in sample])
    if not args.dev_pairs and sample_leak["format_only_accuracy"] - sample_leak["majority_baseline"] > MAX_FORMAT_LEAK:
        print(f"REFUSING: formatting reveals labels within the sample {sample_leak}")
        return 2

    manifest = out_dir / "manifest.json"
    if manifest.is_file():
        old = {p["patch_id"]: p.get("sha256") for p in json.loads(manifest.read_text(encoding="utf-8"))["patches"]}
        if set(old) != {p.patch_id for p in sample}:
            print(f"REFUSING: {manifest} lists different patches - use a new --run name")
            return 3
        changed = [p.patch_id for p in sample if old[p.patch_id] != p.sha256]
        if changed:
            print(f"REFUSING: the text of {len(changed)} patch(es) changed since this run started "
                  "(e.g. the Defects4J flip fix) - results would mix old and new data. Use a new --run name.")
            return 5
    else:
        write_manifest(sample, manifest, seed=args.seed, source=zip_path, skipped=skipped)
        meta = {"model": status, "format_leak_check_pool": leak, "format_leak_check_sample": sample_leak, "tau_low": 0.40, "tau_high": 0.70,
                "prompt_version": PROMPT_VERSION, "data_version": DATA_VERSION, "split": "dev" if args.dev_pairs else "test",
                "apr_only": args.apr_only,
                "started": time.strftime("%Y-%m-%d %H:%M:%S")}
        (out_dir / "run_info.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")

    info = json.loads((out_dir / "run_info.json").read_text(encoding="utf-8"))
    if info.get("prompt_version") != PROMPT_VERSION:
        print(f"REFUSING: {run_name} was started with prompt {info.get('prompt_version')!r}, "
              f"current is {PROMPT_VERSION!r} - results would mix instructions. Use a new --run name.")
        return 4
    split = "DEV (prompt check only - not a result)" if args.dev_pairs else "TEST"
    print(f"Run {run_name} [{split}]: {len(sample)} patches, model {status['provider']} / {status['model']}, prompt {PROMPT_VERSION}")
    started = time.monotonic()

    def progress(i: int, total: int, rec: dict) -> None:
        per = (time.monotonic() - started) / i
        tag = rec.get("verdict", "ERROR")
        print(f"[{i}/{total}] {rec['label']:<11} -> {tag:<7} {rec['seconds']:>6.1f}s  "
              f"tokens {rec.get('total_tokens', 0):>5}  ETA {per * (total - i) / 60:.0f} min", flush=True)

    try:
        n = run(sample, llm, out_dir / "results.jsonl", limit=args.limit, max_minutes=args.max_minutes,
                on_result=progress)
    except KeyboardInterrupt:
        print("\nStopped. Run the same command again to continue.")
        return 130
    print(f"Judged {n} patches this run. Results: {out_dir / 'results.jsonl'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
