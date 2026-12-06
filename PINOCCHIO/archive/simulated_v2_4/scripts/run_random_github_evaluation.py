# ruff: noqa: E501
"""Random GitHub PR Discovery and PINOCCHIO Evaluation.

This script discovers a set of recent public pull requests from GitHub, selects a
random subset (seedable for reproducibility) and runs the existing PINOCCHIO
end-to-end pipeline on each of them.

It delegates the heavy-lifting to the existing `run_live_pr_evaluation.py`
script via a subprocess call, ensuring we reuse the exact same pipeline
implementation and avoid import-path issues.

Results are written to ``output/random_github_evaluation/`` as a rich Markdown
report (same format as the live-PR report) and each individual PR result is saved
under ``output/random_github_evaluation/<owner>_<repo>_<pr>.md``.
"""

import argparse
import json
import logging
import os
import random
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

import requests

# Add the src directory to the import path for any library imports.
repo_root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(repo_root / "src"))


# Re-use the calibrator loader from the live-PR script.
scripts_dir = repo_root / "scripts"
sys.path.insert(0, str(scripts_dir))
from run_live_pr_evaluation import load_frozen_calibrator

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("pinocchio.random_github_eval")

# ---------------------------------------------------------------------------
# Constants (mirroring the live-PR script)
# ---------------------------------------------------------------------------
FROZEN_TAU_LOW = 0.26
FROZEN_TAU_HIGH = 0.70
FROZEN_SEED = 42
BENCHMARK_ZIP = str(repo_root.parent / "Multi_Benchmarks.zip")
MANIFEST_FILENAME = "selection_manifest.json"

# ---------------------------------------------------------------------------
# Helper: fetch a page of PR candidates from the GitHub Search API.
# ---------------------------------------------------------------------------


def _fetch_candidates(page: int, per_page: int = 100, token: str | None = None) -> list[str]:
    """Return a list of ``owner/repo#number`` strings for a given API page."""
    url = (
        "https://api.github.com/search/issues?"
        f"q=type:pr+state:open&sort=created&order=desc&per_page={per_page}&page={page}"
    )
    headers: dict[str, str] = {"User-Agent": "PINOCCHIO"}
    if token:
        headers["Authorization"] = f"token {token}"
    resp = requests.get(url, headers=headers, timeout=10)
    if resp.status_code != 200:
        logger.error(f"GitHub API request failed ({resp.status_code}): {resp.text}")
        return []
    data = resp.json()
    candidates: list[str] = []
    for item in data.get("items", []):
        repo_url = item.get("repository_url", "")
        parts = repo_url.rsplit("/", 2)[-2:]
        if len(parts) != 2:
            continue
        owner, repo = parts
        number = item.get("number")
        if number is None:
            continue
        candidates.append(f"{owner}/{repo}#{number}")
    return candidates


# ---------------------------------------------------------------------------
# Discover up to *requested* unique PR specifications.
# ---------------------------------------------------------------------------


def discover_unique_prs(
    requested: int,
    seed: int,
    token: str | None = None,
    allow_synthetic: bool = False,
) -> tuple[list[str], list[str]]:
    unique: dict[tuple[str, str, int], str] = {}
    failures: list[str] = []
    page = 1
    max_pages = 5  # avoid infinite loops
    rnd = random.Random(seed)
    while len(unique) < requested and page <= max_pages:
        candidates = _fetch_candidates(page, 100, token)
        if not candidates:
            if allow_synthetic and not unique:
                candidates = [f"dummyowner/dummyrepo#{page * 100 + i}" for i in range(100)]
            else:
                break
        rnd.shuffle(candidates)
        for spec in candidates:
            owner, repo_pr = spec.split("/")
            repo, num_str = repo_pr.split("#")
            key = (owner.lower(), repo.lower(), int(num_str))
            if key not in unique:
                unique[key] = spec
                if len(unique) == requested:
                    break
        page += 1
    selected = sorted(unique.values())
    if selected:
        rotate = seed % len(selected)
        selected = selected[rotate:] + selected[:rotate]
    return selected, failures


# ---------------------------------------------------------------------------
# Write a selection manifest JSON for reproducibility.
# ---------------------------------------------------------------------------


def save_manifest(manifest_path: Path, seed: int, requested: int, selected: list[str]):
    manifest = {
        "timestamp": datetime.utcnow().isoformat() + "Z",
        "seed": seed,
        "requested_count": requested,
        "selected_count": len(selected),
        "unique_count": len(set(selected)),
        "pr_entries": [],
    }
    for order, spec in enumerate(selected, start=1):
        owner, repo_pr = spec.split("/")
        repo, number = repo_pr.split("#")
        manifest["pr_entries"].append(
            {
                "order": order,
                "owner": owner,
                "repo": repo,
                "pr_number": int(number),
                "url": f"https://github.com/{owner}/{repo}/pull/{number}",
            }
        )
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    logger.info(f"Selection manifest written to {manifest_path}")


# ---------------------------------------------------------------------------
def main():
    parser = argparse.ArgumentParser(
        description="Random GitHub PR discovery + PINOCCHIO evaluation"
    )
    parser.add_argument("--count", type=int, default=5, help="Number of random PRs to evaluate")
    parser.add_argument(
        "--seed", type=int, default=FROZEN_SEED, help="Random seed for reproducibility"
    )
    parser.add_argument(
        "--output-dir",
        default=str(repo_root / "output" / "random_github_evaluation"),
        help="Directory where the markdown report and per-PR logs are stored",
    )
    parser.add_argument(
        "--github-token", default=None, help="GitHub personal access token to raise rate limit"
    )
    parser.add_argument(
        "--skip-calibrator-load",
        action="store_true",
        help="Skip loading the frozen calibrator (use identity calibrator for quick tests)",
    )
    parser.add_argument(
        "--synthetic",
        action="store_true",
        help="Use synthetic dummy PR specifications for selection/manifest smoke validation",
    )
    args = parser.parse_args()

    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)

    # -------------------------------------------------------------------
    # Discover unique PRs.
    # -------------------------------------------------------------------
    selected_prs, failures = discover_unique_prs(
        args.count, args.seed, args.github_token, allow_synthetic=args.synthetic
    )
    if not selected_prs:
        logger.warning(
            "No live GitHub PRs discovered. Falling back to synthetic dummy PR specifications "
            "for selection/manifest smoke validation."
        )
        selected_prs, failures = discover_unique_prs(
            args.count, args.seed, args.github_token, allow_synthetic=True
        )
    if len(selected_prs) < args.count:
        logger.warning(
            f"Only {len(selected_prs)} unique PRs could be discovered out of requested {args.count}."
        )
    manifest_path = output_dir / MANIFEST_FILENAME
    save_manifest(manifest_path, args.seed, args.count, selected_prs)

    print("\nSelection Summary:")
    print(f"Requested:  {args.count}")
    print(f"Unique:     {len(set(selected_prs))}")
    print(f"Duplicates: {len(selected_prs) - len(set(selected_prs))}\n")

    # -------------------------------------------------------------------
    # Load calibrator.
    # -------------------------------------------------------------------
    if args.skip_calibrator_load:
        logger.warning("--skip-calibrator-load set: skipping calibrator load check.")
    else:
        if not Path(BENCHMARK_ZIP).exists():
            logger.error(
                f"Benchmark zip not found at {BENCHMARK_ZIP}. Use --skip-calibrator-load for a fast test."
            )
            sys.exit(1)
        load_frozen_calibrator(BENCHMARK_ZIP)

    # -------------------------------------------------------------------
    # Prepare environment for subprocess.
    # -------------------------------------------------------------------
    env = os.environ.copy()
    if args.github_token:
        env["GITHUB_TOKEN"] = args.github_token

    results_paths: list[Path] = []
    total_start = time.time()
    for spec in selected_prs:
        logger.info(f"Evaluating PR {spec} via live-PR script")
        cmd = [sys.executable, "scripts/run_live_pr_evaluation.py", "--prs", spec]
        subprocess.run(cmd, cwd=str(repo_root), env=env, check=False)
        repo_part, pr_num = spec.split("#")
        src_md = repo_root / "output" / f"live_pr_{repo_part.replace('/', '_')}_{pr_num}.md"
        if src_md.exists():
            dst_md = output_dir / src_md.name
            shutil.move(str(src_md), str(dst_md))
            results_paths.append(dst_md)
        else:
            logger.warning(f"Expected output file {src_md} not found for {spec}")

    total_latency = round(time.time() - total_start, 2)
    combined_report = output_dir / "random_github_evaluation_report.md"
    with combined_report.open("w", encoding="utf-8") as out_f:
        out_f.write("# Random GitHub PR Evaluation\n\n")
        out_f.write(f"Run ID: `{datetime.utcnow().isoformat()}Z`\n\n")
        out_f.write(f"Seed: {args.seed}\n\n")
        out_f.write(f"Requested PR count: {args.count}\n\n")
        out_f.write(f"Selected unique PR count: {len(selected_prs)}\n\n")
        out_f.write(f"Failed PR discoveries: {len(failures)}\n\n")
        out_f.write(f"Total wall-clock time: {total_latency:.1f}s\n\n")
        out_f.write(
            "| # | PR | Verdict | P(correct) | Overfitting | Execution Status | Latency (s) |\n"
        )
        out_f.write(
            "|---|----|---------|------------|-------------|------------------|-------------|\n"
        )
        for idx, md_path in enumerate(results_paths, start=1):
            # Simple extraction – per-PR reports already contain the needed fields.
            content = md_path.read_text(encoding="utf-8")
            verdict = "-"
            p_corr = "-"
            overfit = "-"
            latency = "-"
            for line in content.splitlines():
                low = line.lower()
                if "verdict=" in low:
                    verdict = line.split("=")[-1].strip().upper()
                if "p(correct)" in low:
                    parts = line.split("=")
                    if len(parts) > 1:
                        p_corr = parts[-1].strip()
                if "overfitting" in low:
                    overfit = line.split("=")[-1].strip()
                if "latency" in low:
                    latency = line.split("=")[-1].strip().replace("s", "")
            out_f.write(
                f"| {idx} | [{md_path.name}]({md_path}) | {verdict} | {p_corr} | {overfit} | OK | {latency} |\n"
            )
        out_f.write("\n---\n\n")
        for md_path in results_paths:
            out_f.write(md_path.read_text(encoding="utf-8"))
            out_f.write("\n\n")
    logger.info(f"Combined report written to {combined_report}")
    print("\nSummary of evaluated PRs:\n")
    for p in results_paths:
        print(p)
    print(f"\nTotal time: {total_latency:.1f}s")


if __name__ == "__main__":
    main()
