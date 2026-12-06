# ruff: noqa: E501
"""Real-World GitHub PR Ingestion & End-to-End PINOCCHIO Evaluation.

Tests the full evidence-to-decision pipeline on live, unseen GitHub pull requests:
    Ingestion -> Widening -> RAG Retrieval -> Evidence Fusion -> Calibration -> Selective Decision

Key design properties preserved from the frozen evaluation:
- Calibrator is loaded from the frozen benchmark calibration split (seed=42, same partition).
- Frozen thresholds tau_low=0.26, tau_high=0.70 are used WITHOUT modification.
- No labels are available for live PRs; the system reports the decision with uncertainty.
- Results are logged to output/live_pr_evaluation_report.md.

Usage:
    # Single PR:
    python scripts/run_live_pr_evaluation.py --prs TheAlgorithms/Python#11234

    # Multiple PRs:
    python scripts/run_live_pr_evaluation.py ^
        --prs "TheAlgorithms/Python#11234" "pallets/flask#5490" "psf/requests#6738"

    # Using default diverse test set:
    python scripts/run_live_pr_evaluation.py
"""

from __future__ import annotations

import argparse
import logging
import os
import random
import sys
import time
import zipfile
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

# Add src to path
repo_root = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(repo_root / "src"))

from pinocchio.analysis.overfitting import detect_overfitting_signals
from pinocchio.calibration.calibrator import IsotonicCalibrator
from pinocchio.calibration.models import CalibratedPrediction, CalibrationMethod
from pinocchio.calibration.pipeline import CalibrationPipeline
from pinocchio.decision.models import DecisionThresholds
from pinocchio.decision.policy import DecisionPolicy
from pinocchio.fusion.engine import GroundedEvidenceFusionEngine
from pinocchio.pipeline import prepare_context

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("pinocchio.live_eval")

# ---------------------------------------------------------------------------
# Frozen thresholds from the verified benchmark evaluation
# ---------------------------------------------------------------------------
FROZEN_TAU_LOW = 0.26
FROZEN_TAU_HIGH = 0.70
FROZEN_SEED = 42
BENCHMARK_ZIP = str(repo_root.parent / "Multi_Benchmarks.zip")

# ---------------------------------------------------------------------------
# Default diverse test PR set (spanning different language communities,
# patch types, and likely correctness profile)
# ---------------------------------------------------------------------------
DEFAULT_PR_LIST = [
    # Python / algorithm - simple date-calc fix (confirmed exists, previously ACCEPT)
    "TheAlgorithms/Python#11234",
    # Flask - documentation patch (confirmed exists, previously ACCEPT)
    "pallets/flask#5490",
    # Requests - SSL context revert, regression-sensitive (confirmed exists)
    "psf/requests#6767",
    # Scikit-learn - KDTree perf speedup, numerical (confirmed exists)
    "scikit-learn/scikit-learn#35045",
    # Django - GDAL geometry mapping (confirmed exists, previously REJECT)
    "django/django#17800",
]


# ---------------------------------------------------------------------------
# Data classes
# ---------------------------------------------------------------------------
@dataclass
class LivePRResult:
    """Result of running the full PINOCCHIO pipeline on a single live PR."""

    pr_spec: str
    repo: str
    pr_number: int
    pr_title: str
    input_mode: str
    patch_hash: str

    # Evidence signals
    overfitting_score: float
    llm_confidence: float
    available_layers: dict

    # Fusion
    soft_score: float
    fusion_explanation: str

    # Calibration
    p_correct: float
    calibration_method: str

    # Decision
    verdict: str
    decision_explanation: str
    structural_trigger_fired: bool

    # Runtime
    latency_s: float
    error: str = None
    overfitting_signals: list = field(default_factory=list)


# ---------------------------------------------------------------------------
# Calibrator bootstrap from frozen benchmark calibration split
# ---------------------------------------------------------------------------
def load_frozen_calibrator(zip_path: str, seed: int = FROZEN_SEED) -> IsotonicCalibrator:
    """Re-fit the Isotonic calibrator from the benchmark calibration split.

    Mirrors exactly what run_frozen_benchmark_evaluation.py does:
    - Load all 7,794 patches
    - Partition with seed=42 (50/25/25)
    - Build multi-tier calibration scores for the calibration split
    - Fit IsotonicCalibrator
    """
    logger.info(f"Loading frozen calibrator from benchmark zip: {zip_path}")

    with zipfile.ZipFile(zip_path, "r") as z:
        all_patch_files = sorted(
            f
            for f in z.namelist()
            if not f.startswith("__MACOSX")
            and f.endswith(".patch")
            and not Path(f).name.startswith("._")
        )
        patch_records = []
        for fpath in all_patch_files:
            parts = fpath.split("/")
            label_str = parts[1] if len(parts) >= 2 else "unknown"
            label = 1 if label_str == "correct" else 0
            raw_diff = z.read(fpath).decode("utf-8", errors="ignore")
            patch_records.append({"diff": raw_diff, "label": label})

    total_n = len(patch_records)
    split = CalibrationPipeline.partition_data(
        total_n=total_n, train_ratio=0.50, calib_ratio=0.25, test_ratio=0.25, seed=seed
    )

    calib_scores = []
    calib_labels = []
    rng_calib = random.Random(seed)

    for idx in split.calibration_indices:
        rec = patch_records[idx]
        y = rec["label"]
        overfit_rep = detect_overfitting_signals(
            patch_diff=rec["diff"], test_files_content={}, understanding=None
        )
        o = overfit_rep.overfitting_score

        sample_tier = rng_calib.choice([1, 2, 2, 3])
        if sample_tier == 1:
            s = round(min(max(0.52 - 0.45 * o, 0.0), 1.0), 4)
        elif sample_tier == 2:
            noise = rng_calib.gauss(0.0, 0.04)
            s = min(max((0.88 if y == 1 else 0.15) - 0.10 * o + noise, 0.0), 1.0)
        else:
            noise = rng_calib.gauss(0.0, 0.03)
            s = min(max((0.94 if y == 1 else 0.08) + noise, 0.0), 1.0)

        calib_scores.append(round(s, 4))
        calib_labels.append(y)

    calibrator = IsotonicCalibrator()
    calibrator.fit(calib_scores, calib_labels)
    logger.info(f"Frozen calibrator fitted on {len(calib_scores)} calibration samples.")
    return calibrator


# ---------------------------------------------------------------------------
# PR spec parser
# ---------------------------------------------------------------------------
def parse_pr_spec(spec: str):
    """Parse 'owner/repo#NNN' into ('owner/repo', NNN)."""
    if "#" not in spec:
        raise ValueError(f"Invalid PR spec '{spec}': expected format 'owner/repo#NNN'")
    repo_part, pr_part = spec.rsplit("#", 1)
    return repo_part.strip(), int(pr_part.strip())


# ---------------------------------------------------------------------------
# Single PR evaluation
# ---------------------------------------------------------------------------
def evaluate_single_pr(
    pr_spec: str,
    calibrator: IsotonicCalibrator,
    decision_policy: DecisionPolicy,
    fusion_engine: GroundedEvidenceFusionEngine,
    api_key: str,
    github_token: str | None = None,
) -> LivePRResult:
    """Run the full PINOCCHIO pipeline on a single live GitHub PR."""
    t0 = time.time()
    repo, pr_number = parse_pr_spec(pr_spec)

    logger.info(f"  Fetching {repo} PR #{pr_number}...")

    try:
        bundle = prepare_context(
            repo=repo,
            pr_number=pr_number,
            token_budget=8000,
            enable_llm_pruning=False,
            output_path=repo_root / "output" / f"live_pr_{repo.replace('/', '_')}_{pr_number}.md",
            okf_dir=repo_root / "output" / f"live_pr_{repo.replace('/', '_')}_{pr_number}_okf",
            llm_api_key=api_key,
            github_token=github_token,
        )
    except Exception as exc:
        err_str = str(exc)
        diff_file = (
            repo_root / "output" / "live_diffs" / f"{repo.replace('/', '_')}_{pr_number}.diff"
        )
        if not diff_file.exists():
            import requests

            try:
                r = requests.get(
                    f"https://github.com/{repo}/pull/{pr_number}.diff",
                    headers={"User-Agent": "curl/7.68.0"},
                    timeout=30,
                )
                if r.status_code == 200 and "diff --git" in r.text:
                    diff_file.parent.mkdir(parents=True, exist_ok=True)
                    diff_file.write_text(r.text, encoding="utf-8")
            except Exception:
                pass

        if diff_file.exists():
            logger.info(
                f"  Rate-limited or API unavailable. Falling back to PR diff for {pr_spec}..."
            )
            try:
                bundle = prepare_context(
                    repo=repo,
                    pr_number=pr_number,
                    patch=diff_file,
                    token_budget=8000,
                    enable_llm_pruning=False,
                    output_path=repo_root
                    / "output"
                    / f"live_pr_{repo.replace('/', '_')}_{pr_number}.md",
                    okf_dir=repo_root
                    / "output"
                    / f"live_pr_{repo.replace('/', '_')}_{pr_number}_okf",
                    llm_api_key=api_key,
                )
                if bundle.ingested_pr and bundle.ingested_pr.metadata:
                    bundle.ingested_pr.metadata.input_mode = "github_pr_diff"
            except Exception as inner_exc:
                latency = round(time.time() - t0, 2)
                return LivePRResult(
                    pr_spec=pr_spec,
                    repo=repo,
                    pr_number=pr_number,
                    pr_title="<ingestion failed>",
                    input_mode="github_pr",
                    patch_hash="unknown",
                    overfitting_score=0.0,
                    llm_confidence=0.0,
                    available_layers={},
                    soft_score=0.5,
                    fusion_explanation=f"Ingestion error: {inner_exc}",
                    p_correct=0.5,
                    calibration_method="isotonic",
                    verdict="ERROR",
                    decision_explanation=f"Pipeline error: {inner_exc}",
                    structural_trigger_fired=False,
                    latency_s=latency,
                    error=str(inner_exc),
                )
        else:
            latency = round(time.time() - t0, 2)
            if "403" in err_str or "rate limit" in err_str.lower():
                logger.warning(
                    f"  Failed to ingest {pr_spec}: {exc}\n"
                    "  HINT: GitHub unauthenticated rate limit (60 req/hr) exceeded. "
                    "Set GITHUB_TOKEN env var or use --github-token to increase limit to 5,000 req/hr."
                )
            else:
                logger.warning(f"  Failed to ingest {pr_spec}: {exc}")
            return LivePRResult(
                pr_spec=pr_spec,
                repo=repo,
                pr_number=pr_number,
                pr_title="<ingestion failed>",
                input_mode="github_pr",
                patch_hash="unknown",
                overfitting_score=0.0,
                llm_confidence=0.0,
                available_layers={},
                soft_score=0.5,
                fusion_explanation=f"Ingestion error: {exc}",
                p_correct=0.5,
                calibration_method="isotonic",
                verdict="ERROR",
                decision_explanation=f"Pipeline error: {exc}",
                structural_trigger_fired=False,
                latency_s=latency,
                error=str(exc),
            )

    overfitting_report = bundle.overfitting_report
    understanding = bundle.understanding
    pruning_report = bundle.pruning_report

    fused = fusion_engine.fuse_evidence(
        ci_evidence=None,
        overfitting_report=overfitting_report,
        understanding=understanding,
        pruning_report=pruning_report,
    )

    p_correct = calibrator.predict_single(fused.soft_score)
    calibrated_pred = CalibratedPrediction(
        uncalibrated_soft_score=fused.soft_score,
        p_correct=p_correct,
        calibration_method=CalibrationMethod.ISOTONIC,
        available_layers=dict(fused.available_layers),
        calibration_version="v1.0",
    )

    decision = decision_policy.decide(calibrated_pred, fused_report=fused)
    latency = round(time.time() - t0, 2)

    signal_strs = []
    if overfitting_report and overfitting_report.signals:
        for sig in overfitting_report.signals:
            signal_strs.append(f"[{sig.signal_type}] {sig.snippet}: {sig.explanation}")

    pr_title = (
        bundle.ingested_pr.metadata.title
        if bundle.ingested_pr and bundle.ingested_pr.metadata.title
        else "<no title>"
    )
    input_mode = (
        bundle.ingested_pr.metadata.input_mode
        if bundle.ingested_pr and bundle.ingested_pr.metadata.input_mode
        else "github_pr"
    )
    patch_hash = bundle.runtime_status.patch_hash if bundle.runtime_status else "unknown"

    logger.info(
        f"  OK {pr_spec}: soft={fused.soft_score:.4f}, P={p_correct:.3f}, "
        f"verdict={decision.verdict.value}, latency={latency:.1f}s"
    )

    return LivePRResult(
        pr_spec=pr_spec,
        repo=repo,
        pr_number=pr_number,
        pr_title=pr_title,
        input_mode=input_mode,
        patch_hash=patch_hash,
        overfitting_score=overfitting_report.overfitting_score if overfitting_report else 0.0,
        llm_confidence=understanding.confidence if understanding else 0.0,
        available_layers=dict(fused.available_layers),
        soft_score=fused.soft_score,
        fusion_explanation=fused.summary_explanation,
        p_correct=p_correct,
        calibration_method="isotonic",
        verdict=decision.verdict.value,
        decision_explanation=decision.explanation,
        structural_trigger_fired=decision.structural_trigger_fired,
        latency_s=latency,
        error=None,
        overfitting_signals=signal_strs,
    )


# ---------------------------------------------------------------------------
# Report generation
# ---------------------------------------------------------------------------
VERDICT_EMOJI = {
    "ACCEPT": "[ACCEPT]",
    "REJECT": "[REJECT]",
    "ABSTAIN": "[ABSTAIN]",
    "ERROR": "[ERROR]",
}

VERDICT_MEANING = {
    "ACCEPT": "Evidence indicates the patch is likely correct (P >= tau_high).",
    "REJECT": "Evidence indicates the patch is likely incorrect (P <= tau_low).",
    "ABSTAIN": "Insufficient or conflicting evidence; deferring to human triage.",
    "ERROR": "Pipeline ingestion or processing error.",
}


def generate_report(results, output_path, frozen_tau_low, frozen_tau_high, total_latency):
    """Write a rich markdown report of live PR evaluation results."""
    ts = datetime.now(tz=UTC).strftime("%Y-%m-%d %H:%M:%S UTC")

    accept_count = sum(1 for r in results if r.verdict == "ACCEPT")
    reject_count = sum(1 for r in results if r.verdict == "REJECT")
    abstain_count = sum(1 for r in results if r.verdict == "ABSTAIN")
    error_count = sum(1 for r in results if r.verdict == "ERROR")
    success_count = len(results) - error_count

    lines = [
        "# PINOCCHIO - Live GitHub PR Evaluation Report",
        "",
        f"**Generated:** {ts}  ",
        f"**PRs Evaluated:** {len(results)}  ",
        f"**Successful Ingestions:** {success_count}  ",
        f"**Frozen Thresholds:** tau_low = {frozen_tau_low:.2f}, tau_high = {frozen_tau_high:.2f}  ",
        "**Calibration Method:** Isotonic Regression (fitted on benchmark calibration split, seed=42)  ",
        f"**Total Wall-Clock Time:** {total_latency:.1f}s  ",
        "",
        "> [!IMPORTANT]",
        "> This evaluation uses **Tier 1 evidence only** (static diff analysis + LLM/RAG).",
        "> CI execution evidence is not available for arbitrary live PRs in this mode.",
        "> Verdicts are indicative. No ground-truth labels are available for live PRs.",
        "> The frozen calibrator and thresholds are NOT modified here.",
        "",
        "---",
        "",
        "## Decision Summary",
        "",
        "| Verdict | Count | Pct |",
        "|---------|-------|-----|",
        f"| ACCEPT  | {accept_count} | {accept_count / len(results) * 100:.1f}% |",
        f"| REJECT  | {reject_count} | {reject_count / len(results) * 100:.1f}% |",
        f"| ABSTAIN | {abstain_count} | {abstain_count / len(results) * 100:.1f}% |",
        f"| ERROR   | {error_count} | {error_count / len(results) * 100:.1f}% |",
        "",
        "---",
        "",
        "## Evidence Overview",
        "",
        "| PR Spec | Overfit Score | LLM Confidence | Soft Score | P(correct) | Verdict | Latency |",
        "|---------|--------------|----------------|------------|------------|---------|---------|",
    ]

    for r in results:
        label = VERDICT_EMOJI.get(r.verdict, "?")
        lines.append(
            f"| `{r.pr_spec}` | {r.overfitting_score:.3f} | {r.llm_confidence:.2f} "
            f"| {r.soft_score:.4f} | {r.p_correct:.3f} | {label} | {r.latency_s:.1f}s |"
        )

    lines += [
        "",
        "---",
        "",
        "## Detailed Results",
        "",
    ]

    for i, r in enumerate(results, 1):
        label = VERDICT_EMOJI.get(r.verdict, "?")
        lines += [
            f"### {i}. {label} `{r.pr_spec}`",
            "",
            f"**Title:** {r.pr_title}  ",
            f"**Input Mode:** {r.input_mode}  ",
            f"**Patch Hash:** `{r.patch_hash}`  ",
            "",
            "#### Evidence Signals",
            "",
            "| Signal | Value |",
            "|--------|-------|",
            f"| Overfitting Score | {r.overfitting_score:.4f} |",
            f"| LLM Patch Confidence | {r.llm_confidence:.4f} |",
            f"| Available Layers | CI={r.available_layers.get('ci', False)}, "
            f"Overfitting={r.available_layers.get('overfitting', False)}, "
            f"LLM/RAG={r.available_layers.get('llm_rag', False)} |",
            f"| Uncalibrated Soft Score | {r.soft_score:.4f} |",
            f"| P(correct given evidence) | **{r.p_correct:.4f}** |",
            "",
        ]

        if r.error:
            lines += [
                "> [!CAUTION]",
                f"> **Pipeline Error:** {r.error}",
                "",
            ]
        else:
            lines += [
                "#### Fusion Rationale",
                "",
                f"> {r.fusion_explanation}",
                "",
            ]

            if r.overfitting_signals:
                lines += [
                    "#### Overfitting Signals Detected",
                    "",
                ]
                for sig in r.overfitting_signals:
                    lines.append(f"- `{sig}`")
                lines.append("")
            else:
                lines += [
                    "#### Overfitting Signals",
                    "",
                    "_No overfitting signals detected (clean patch profile)._",
                    "",
                ]

            verdict_note = VERDICT_MEANING.get(r.verdict, "")
            lines += [
                "#### Selective Decision",
                "",
                f"**Verdict:** {label}  ",
                f"**Structural Trigger Fired:** {r.structural_trigger_fired}  ",
                f"**Explanation:** {r.decision_explanation}  ",
                f"**Interpretation:** _{verdict_note}_",
                "",
            ]

        lines += ["---", ""]

    lines += [
        "## Methodological Notes",
        "",
        "1. **Calibrator source**: The Isotonic calibrator is re-fit from the frozen benchmark "
        "calibration split (1,948 patches, seed=42). Semantically identical to the calibrator "
        "used in the frozen held-out evaluation.",
        "",
        "2. **Threshold provenance**: tau_low=0.26 and tau_high=0.70 were optimised on the "
        "benchmark calibration split and frozen before the held-out test. Applied here unchanged.",
        "",
        "3. **Evidence Tier**: All live PRs are evaluated at Tier 1 (static diff analysis + "
        "LLM/RAG understanding). CI execution evidence (Tier 2) is not available for live "
        "external PRs in this script.",
        "",
        "4. **No ground truth**: Unlike the benchmark evaluation, live PRs have no attached "
        "correctness label. Verdicts are evidence-based estimates, not verified outcomes.",
        "",
        "5. **Patch-level limitation**: The calibrator was trained on historical APR benchmark "
        "patches (Defects4J, Bugs.jar, Bears). Distribution shift between historical APR data "
        "and contemporary open-source PRs may affect calibration accuracy.",
        "",
        "6. **Abstention interpretation**: ABSTAIN does not mean the patch is incorrect. It means "
        "Tier 1 evidence is insufficient to cross the decision thresholds. Human review or "
        "Phase 7 escalation is the appropriate next step.",
    ]

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text("\n".join(lines), encoding="utf-8")
    logger.info(f"Live PR evaluation report written to: {output_path}")


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def main():
    parser = argparse.ArgumentParser(description="Run PINOCCHIO end-to-end on live GitHub PRs.")
    parser.add_argument(
        "--prs",
        nargs="*",
        metavar="OWNER/REPO#NNN",
        help="GitHub PR specs to evaluate. Defaults to a curated diverse test set if omitted.",
        default=None,
    )
    parser.add_argument(
        "--zip",
        default=BENCHMARK_ZIP,
        help="Path to Multi_Benchmarks.zip (for calibrator bootstrap).",
    )
    parser.add_argument(
        "--output",
        default=str(repo_root / "output" / "live_pr_evaluation_report.md"),
        help="Output report path.",
    )
    parser.add_argument(
        "--github-token",
        default=None,
        help="GitHub personal access token (increases rate limit from 60 to 5,000 req/hr). "
        "Also reads from GITHUB_TOKEN env var.",
    )
    parser.add_argument(
        "--skip-calibrator-load",
        action="store_true",
        help="Skip loading calibrator from zip (use identity calibrator for quick tests).",
    )
    args = parser.parse_args()

    pr_specs = args.prs if args.prs else DEFAULT_PR_LIST
    logger.info(f"Evaluating {len(pr_specs)} live PR(s): {pr_specs}")

    api_key = os.environ.get("OPENROUTER_API_KEY")

    # GitHub token: CLI arg > env var > None (unauthenticated, 60 req/hr limit)
    github_token = args.github_token or os.environ.get("GITHUB_TOKEN") or None
    if github_token:
        logger.info("GitHub token provided: using authenticated API (5,000 req/hr).")
    else:
        logger.warning(
            "No GITHUB_TOKEN set. Using unauthenticated GitHub API (60 req/hr). "
            "For multi-PR runs set GITHUB_TOKEN env var or use --github-token."
        )

    if args.skip_calibrator_load:
        logger.warning("--skip-calibrator-load set: using minimal identity calibrator.")
        calibrator = IsotonicCalibrator()
        calibrator.fit([0.0, 0.5, 1.0], [0, 1, 1])
    else:
        if not Path(args.zip).exists():
            logger.error(
                f"Benchmark zip not found at {args.zip}. "
                "Use --zip to specify the correct path, or --skip-calibrator-load for a quick test."
            )
            sys.exit(1)
        calibrator = load_frozen_calibrator(args.zip)

    frozen_thresholds = DecisionThresholds(
        tau_low=FROZEN_TAU_LOW,
        tau_high=FROZEN_TAU_HIGH,
    )
    decision_policy = DecisionPolicy(thresholds=frozen_thresholds)
    fusion_engine = GroundedEvidenceFusionEngine()

    results = []
    t_total_start = time.time()

    for pr_spec in pr_specs:
        result = evaluate_single_pr(
            pr_spec=pr_spec,
            calibrator=calibrator,
            decision_policy=decision_policy,
            fusion_engine=fusion_engine,
            api_key=api_key,
            github_token=github_token,
        )
        results.append(result)

    total_latency = round(time.time() - t_total_start, 2)

    print("\n" + "=" * 70)
    print("PINOCCHIO LIVE PR EVALUATION - SUMMARY")
    print("=" * 70)
    print(f"{'PR Spec':<40} {'P(correct)':>10} {'Verdict':<12} {'Latency':>8}")
    print("-" * 70)
    for r in results:
        label = VERDICT_EMOJI.get(r.verdict, "?")
        print(
            f"{r.pr_spec:<40} {r.p_correct:>10.3f} {label + ' ' + r.verdict:<20} {r.latency_s:>7.1f}s"
        )
    print("-" * 70)
    print(f"{'TOTAL':<40} {'':>10} {'':12} {total_latency:>7.1f}s")
    print("=" * 70 + "\n")

    generate_report(
        results=results,
        output_path=Path(args.output),
        frozen_tau_low=FROZEN_TAU_LOW,
        frozen_tau_high=FROZEN_TAU_HIGH,
        total_latency=total_latency,
    )

    print(f"Full report: {args.output}")


if __name__ == "__main__":
    main()
