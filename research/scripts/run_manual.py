"""Convenience script for running PINOCCHIO manually on any Patch, Repository, or GitHub PR.

Examples:
    # 1. Test on GitHub PR (e.g. TheAlgorithms/Python PR #15451):
    python scripts/run_manual.py --repo TheAlgorithms/Python --pr 15451

    # 2. Test on a local patch and repo:
    python scripts/run_manual.py --patch path/to/patch.diff \
        --repo-path path/to/repo --bug-report path/to/bug.md

    # 3. Test on standalone patch diff:
    python scripts/run_manual.py --patch path/to/patch.diff
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
from pathlib import Path

# Add src to path
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from pinocchio_research.pipeline import prepare_context

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")


def main() -> None:
    parser = argparse.ArgumentParser(description="Run PINOCCHIO context preparation manually.")
    parser.add_argument("--repo", help="GitHub repo (e.g. TheAlgorithms/Python)", default=None)
    parser.add_argument("--pr", type=int, help="Pull Request number", default=None)
    parser.add_argument("--patch", help="Path to patch file (.patch or .diff)", default=None)
    parser.add_argument("--repo-path", help="Path to local repository directory", default=None)
    parser.add_argument("--bug-report", help="Path to bug report / issue file", default=None)
    parser.add_argument(
        "--output", help="Output context markdown file", default="output/context.md"
    )
    parser.add_argument(
        "--okf-dir", help="Output OKF knowledge bundle directory", default="output/okf"
    )
    parser.add_argument("--token-budget", type=int, help="Token budget", default=8000)
    parser.add_argument(
        "--enable-llm-pruning", action="store_true", help="Enable Step 3 LLM pruning"
    )

    args = parser.parse_args()

    # Default to TheAlgorithms/Python PR #15451 if no arguments provided
    if not (args.repo and args.pr) and not args.patch:
        print(
            "\nNo arguments provided. Running default test on TheAlgorithms/Python PR #15451...\n"
        )
        args.repo = "TheAlgorithms/Python"
        args.pr = 15451
        args.output = "output/thealgorithms_pr15451_context.md"
        args.okf_dir = "output/thealgorithms_pr15451_okf"

    # Ensure parent output directory exists
    Path(args.output).parent.mkdir(parents=True, exist_ok=True)
    Path(args.okf_dir).parent.mkdir(parents=True, exist_ok=True)

    api_key = os.environ.get("OPENROUTER_API_KEY")

    print(f"Starting PINOCCHIO on: repo={args.repo}, pr={args.pr}, patch={args.patch}")
    bundle = prepare_context(
        repo=args.repo,
        pr_number=args.pr,
        patch=args.patch,
        repo_path=args.repo_path,
        bug_report=args.bug_report,
        output_path=args.output,
        okf_dir=args.okf_dir,
        token_budget=args.token_budget,
        enable_llm_pruning=args.enable_llm_pruning,
        llm_api_key=api_key,
    )

    print("\n" + "=" * 60)
    print("PINOCCHIO RUN COMPLETED SUCCESSFULLY")
    print("=" * 60)
    mode_str = bundle.ingested_pr.metadata.input_mode if bundle.ingested_pr else "N/A"
    pr_title = bundle.ingested_pr.metadata.title if bundle.ingested_pr else "N/A"
    print(f"Mode               : {mode_str}")
    print(f"PR Title           : {pr_title}")
    print(f"LLM Provider       : {bundle.runtime_status.provider}")
    print(f"Actual Model       : {bundle.runtime_status.actual_model}")
    print(f"Patch Summary      : {bundle.understanding.patch_summary}")
    print(f"Confidence         : {bundle.understanding.confidence * 100:.1f}%")
    if bundle.overfitting_report:
        of_score = bundle.overfitting_report.overfitting_score
        is_susp = bundle.overfitting_report.is_suspicious
        print(f"Overfitting Score  : {of_score:.2f} (Suspicious: {is_susp})")
        if bundle.overfitting_report.signals:
            print("Detected Signals   :")
            for s in bundle.overfitting_report.signals:
                print(f"  - [{s.signal_type}] {s.snippet}: {s.explanation}")
        else:
            print("Detected Signals   : None (Clean Patch)")
    print(f"\nContext Bundle     : {args.output}")
    print(f"OKF Knowledge Dir  : {args.okf_dir}/")
    print("=" * 60 + "\n")


if __name__ == "__main__":
    main()
