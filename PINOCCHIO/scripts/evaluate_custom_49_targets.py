#!/usr/bin/env python3
# ruff: noqa: E501
"""PINOCCHIO — Custom 49 Targets Evaluation (Deterministic Tier-1 Pipeline).

Evaluates the 49 user-supplied GitHub Pull Requests and Commit targets:
- Scipy, aiohttp, salt, scikit-learn, websockets, spiderfoot, spyder, statsmodels, pandas, django, rust-lang

Deterministic Tier-1 Pipeline:
Diff Ingestion -> Hunk Header Symbol Extraction -> AST Scope Widening
               -> Context-Aware Overfitting -> Hybrid BM25/BGE Retrieval
               -> Token Pruning -> Grounded Evidence Fusion
               -> Frozen 644-knot Isotonic Calibration -> Selective Decision Policy
"""

from __future__ import annotations

import csv
import hashlib
import json
import logging
import pickle
import re
import sys
import time
import urllib.request
from pathlib import Path
from typing import Any

PINOCCHIO_ROOT = Path(__file__).resolve().parent.parent
WORKSPACE_ROOT = PINOCCHIO_ROOT.parent
sys.path.insert(0, str(PINOCCHIO_ROOT / "src"))

from pinocchio.analysis.modality import classify_patch_modality
from pinocchio.analysis.overfitting import (
    detect_overfitting_signals,
    is_test_or_doc_filepath,
)
from pinocchio.calibration.models import CalibratedPrediction, CalibrationMethod
from pinocchio.common.runtime_status import LLMRuntimeStatus
from pinocchio.decision.models import DecisionThresholds
from pinocchio.decision.policy import DecisionPolicy
from pinocchio.fusion.engine import GroundedEvidenceFusionEngine
from pinocchio.ingestion.models import ChangedFileInfo, IngestedPR, PRMetadata
from pinocchio.pruning.pruner import ContextPruner
from pinocchio.retrieval.chunker import CodeAwareChunker
from pinocchio.retrieval.selective import SelectiveRetriever
from pinocchio.widener.diff_parser import parse_unified_diff
from pinocchio.widener.llm_understanding import understand_patch
from pinocchio.widener.patch_widener import widen_patch

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("pinocchio.custom_49_eval")

FROZEN_TAU_LOW = 0.260
FROZEN_TAU_HIGH = 0.700
FROZEN_CALIBRATOR_PATH = PINOCCHIO_ROOT / "output" / "frozen_isotonic_calibrator.pkl"
DIFF_DIR = PINOCCHIO_ROOT / "output" / "live_diffs"
REPORT_MD_PATH = PINOCCHIO_ROOT / "output" / "custom_49_targets_report.md"
RESULTS_JSON_PATH = PINOCCHIO_ROOT / "output" / "custom_49_targets_results.json"
RESULTS_CSV_PATH = PINOCCHIO_ROOT / "output" / "custom_49_targets_results.csv"

RAW_URLS = [
    "https://github.com/scipy/scipy/pull/16037",
    "https://github.com/aio-libs/aiohttp/pull/6718",
    "https://github.com/saltstack/salt/pull/61980",
    "https://github.com/scikit-learn/scikit-learn/pull/23206",
    "https://github.com/aaugustin/websockets/commit/9c87d43f1d7bbf6847350087aae74fd35f73a642",
    "https://github.com/smicallef/spiderfoot/pull/1649",
    "https://github.com/spyder-ide/spyder/pull/17741",
    "https://github.com/statsmodels/statsmodels/pull/8245",
    "https://github.com/pandas-dev/pandas/pull/31484",
    "https://github.com/pandas-dev/pandas/pull/64563",
    "https://github.com/pandas-dev/pandas/pull/55139",
    "https://github.com/django/django/pull/16019",
    "https://github.com/django/django/pull/20430",
    "https://github.com/django/django/pull/20416",
    "https://github.com/django/django/pull/20339",
    "https://github.com/django/django/pull/20471",
    "https://github.com/django/django/pull/20498",
    "https://github.com/django/django/pull/20503",
    "https://github.com/django/django/pull/19594",
    "https://github.com/django/django/pull/20510",
    "https://github.com/django/django/pull/20460",
    "https://github.com/django/django/pull/20524",
    "https://github.com/django/django/pull/20461",
    "https://github.com/django/django/pull/19478",
    "https://github.com/django/django/pull/20346",
    "https://github.com/django/django/pull/20309",
    "https://github.com/django/django/pull/18934",
    "https://github.com/django/django/pull/20492",
    "https://github.com/django/django/pull/20528",
    "https://github.com/django/django/pull/20570",
    "https://github.com/django/django/pull/20587",
    "https://github.com/django/django/pull/20580",
    "https://github.com/django/django/pull/20518",
    "https://github.com/django/django/pull/17562",
    "https://github.com/django/django/pull/20659",
    "https://github.com/django/django/pull/20401",
    "https://github.com/django/django/pull/20672",
    "https://github.com/django/django/pull/19105",
    "https://github.com/django/django/pull/20662",
    "https://github.com/django/django/pull/19971",
    "https://github.com/django/django/pull/20491",
    "https://github.com/django/django/pull/19713",
    "https://github.com/django/django/pull/20670",
    "https://github.com/django/django/pull/20666",
    "https://github.com/django/django/pull/20308",
    "https://github.com/django/django/pull/20735",
    "https://github.com/django/django/pull/16920",
    "https://github.com/rust-lang/rust/pull/71665",
    "https://github.com/rust-lang/rust/pull/53654",
]


def download_diff_if_needed(target_url: str, cache_path: Path) -> str:
    """Download diff from GitHub URL and cache locally."""
    if cache_path.exists() and cache_path.stat().st_size > 0:
        return cache_path.read_text(encoding="utf-8", errors="ignore")

    clean_url = target_url.rstrip("/")
    diff_url = clean_url + ".diff"
    headers = {"User-Agent": "curl/7.68.0"}
    req = urllib.request.Request(diff_url, headers=headers)

    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            content = resp.read().decode("utf-8", errors="ignore")
            cache_path.parent.mkdir(parents=True, exist_ok=True)
            cache_path.write_text(content, encoding="utf-8")
            return content
    except Exception as exc:
        logger.warning(f"Failed to download diff from {diff_url}: {exc}")
        # Try fallback for PRs
        m_pr = re.search(r"github\.com/([^/]+)/([^/]+)/pull/(\d+)", target_url)
        if m_pr:
            o, r, num = m_pr.group(1), m_pr.group(2), m_pr.group(3)
            alt_url = f"https://patch-diff.githubusercontent.com/raw/{o}/{r}/pull/{num}.diff"
            try:
                req_alt = urllib.request.Request(alt_url, headers=headers)
                with urllib.request.urlopen(req_alt, timeout=20) as resp:
                    content = resp.read().decode("utf-8", errors="ignore")
                    cache_path.parent.mkdir(parents=True, exist_ok=True)
                    cache_path.write_text(content, encoding="utf-8")
                    return content
            except Exception as exc2:
                logger.error(f"Fallback also failed for {alt_url}: {exc2}")
        return ""


def parse_target_info(url: str, idx: int) -> dict[str, Any]:
    """Extract owner, repo, target type, and target id."""
    m_pr = re.search(r"github\.com/([^/]+)/([^/]+)/pull/(\d+)", url)
    if m_pr:
        owner, repo, target_id = m_pr.group(1), m_pr.group(2), m_pr.group(3)
        target_type = "PULL_REQUEST"
        spec = f"{owner}/{repo}#{target_id}"
    else:
        m_commit = re.search(r"github\.com/([^/]+)/([^/]+)/commit/([0-9a-fA-F]+)", url)
        if m_commit:
            owner, repo, target_id = m_commit.group(1), m_commit.group(2), m_commit.group(3)[:8]
            target_type = "COMMIT"
            spec = f"{owner}/{repo}@{target_id}"
        else:
            owner, repo, target_id = "unknown", "unknown", str(idx)
            target_type = "UNKNOWN"
            spec = f"target_{idx}"

    lang_map = {
        "scipy": "Python",
        "aiohttp": "Python",
        "salt": "Python",
        "scikit-learn": "Python",
        "websockets": "Python",
        "spiderfoot": "Python",
        "spyder": "Python",
        "statsmodels": "Python",
        "pandas": "Python",
        "django": "Python",
        "rust": "Rust",
    }
    language = lang_map.get(repo.lower(), "Python")
    return {
        "id": idx,
        "owner": owner,
        "repo": repo,
        "target_id": target_id,
        "target_type": target_type,
        "spec": spec,
        "language": language,
        "url": url,
    }


def run_evaluation() -> None:
    logger.info(f"Initializing PINOCCHIO Custom 49 Targets Evaluation across {len(RAW_URLS)} targets...")
    DIFF_DIR.mkdir(parents=True, exist_ok=True)

    with FROZEN_CALIBRATOR_PATH.open("rb") as f:
        calibrator = pickle.load(f)

    policy = DecisionPolicy(thresholds=DecisionThresholds(tau_low=FROZEN_TAU_LOW, tau_high=FROZEN_TAU_HIGH))
    fusion_engine = GroundedEvidenceFusionEngine()
    retriever = SelectiveRetriever(chunker=CodeAwareChunker())
    pruner = ContextPruner(max_context_tokens=8000)

    results: list[dict[str, Any]] = []
    t_batch_start = time.perf_counter()

    for idx, target_url in enumerate(RAW_URLS, 1):
        target_info = parse_target_info(target_url, idx)
        owner = target_info["owner"]
        repo = target_info["repo"]
        target_id = target_info["target_id"]
        spec = target_info["spec"]
        language = target_info["language"]
        target_type = target_info["target_type"]

        diff_cache = DIFF_DIR / f"custom_{idx}_{owner}_{repo}_{target_id}.diff"
        raw_text = download_diff_if_needed(target_url, diff_cache)

        # Check if response is valid diff
        is_html_error_page = raw_text.lstrip().startswith("<!DOCTYPE") or raw_text.lstrip().startswith("<html") or not raw_text.strip()
        parsed_diffs = parse_unified_diff(raw_text) if not is_html_error_page else []
        valid_diff = bool(parsed_diffs)

        if not valid_diff:
            logger.warning(f"Target {idx:2d}/49: {spec:35s} | DIFF_UNAVAILABLE")
            results.append({
                "id": idx,
                "github_url": target_url,
                "spec": spec,
                "owner": owner,
                "repo": repo,
                "target_id": target_id,
                "target_type": target_type,
                "language": language,
                "status": "DIFF_UNAVAILABLE",
                "hunks_count": 0,
                "files_changed_count": 0,
                "widened_symbols": [],
                "modality": "UNKNOWN",
                "overfitting_score": 0.0,
                "overfit_reasons": [],
                "candidate_chunks": 0,
                "selected_chunks": 0,
                "soft_score": 0.0,
                "calibrated_prob": 0.0,
                "decision": "ABSTAIN",
                "abstain_reason": "DIFF_UNAVAILABLE",
                "latency_seconds": 0.0,
            })
            continue

        t_start = time.perf_counter()
        diff_sha = hashlib.sha256(raw_text.encode("utf-8")).hexdigest()

        # Build IngestedPR
        changed_files: list[ChangedFileInfo] = []
        repo_files: dict[str, str] = {}
        changed_prod_files: list[str] = []
        changed_test_files: list[str] = []

        for fd in parsed_diffs:
            content_lines = []
            for h in fd.hunks:
                content_lines.extend(h.context_lines)
                for _, added_line in h.added_lines:
                    content_lines.append(added_line)
            file_content = "\n".join(content_lines)
            repo_files[fd.path] = file_content

            if is_test_or_doc_filepath(fd.path):
                changed_test_files.append(fd.path)
            else:
                changed_prod_files.append(fd.path)

            changed_files.append(
                ChangedFileInfo(
                    filename=fd.path,
                    status="modified",
                    additions=len(fd.added_lines),
                    deletions=len(fd.deleted_lines),
                    patch_diff=fd.raw_diff,
                    head_content=file_content,
                )
            )

        metadata = PRMetadata(
            repo_owner=owner,
            repo_name=repo,
            pr_number=int(target_id) if target_id.isdigit() else idx,
            title=spec,
            body="",
            state="open",
            author="contributor",
            base_sha=diff_sha[:12],
            head_sha=diff_sha[12:24],
        )

        ingested_pr = IngestedPR(
            metadata=metadata,
            unified_diff=raw_text,
            changed_files=changed_files,
            commits=[],
            repo_tree=list(repo_files.keys()),
            primary_language=language,
            relevant_test_files=changed_test_files,
        )

        # 1. Patch Widening
        widened_res = widen_patch(ingested_pr)
        widened_symbols = [
            s for s in (getattr(widened_res, "symbols_extracted", None) or [])
            if s and s != "<module>"
        ][:6]

        # 2. Deterministic AST Patch Understanding
        runtime_status = LLMRuntimeStatus()
        understanding = understand_patch(
            bug_description="",
            pr_title=metadata.title,
            pr_description="",
            patch_diff=raw_text,
            widened_result=widened_res,
            runtime_status=runtime_status,
        )

        # 3. Selective Hybrid Retrieval (BM25 + BGE-Small + RRF)
        candidate_chunks = retriever.retrieve(
            ingested_pr=ingested_pr,
            widened_result=widened_res,
            understanding=understanding,
            repo_files_content=repo_files,
        )

        # 4. Context Pruning
        selected_chunks, pruning_report = pruner.prune(
            candidate_chunks=candidate_chunks,
            understanding=understanding,
            runtime_status=runtime_status,
        )

        # 5. Context-Aware Overfitting Analysis
        test_files_content = {p: c for p, c in repo_files.items() if is_test_or_doc_filepath(p)}
        overfit_rep = detect_overfitting_signals(
            patch_diff=raw_text,
            test_files_content=test_files_content,
            understanding=understanding,
        )

        # 6. Modality Classification
        mod_rep = classify_patch_modality(raw_text, pr_title=metadata.title)
        modality = mod_rep.primary_modality.value

        # 7. Grounded Evidence Fusion
        fused_rep = fusion_engine.fuse_evidence(
            ci_evidence=None,
            overfitting_report=overfit_rep,
            understanding=understanding,
            pruning_report=pruning_report,
        )
        soft_score = float(fused_rep.soft_score)

        # 8. Isotonic Calibration
        p_cal = float(calibrator.predict_single(soft_score))

        # 9. Selective Decision Policy
        cal_pred = CalibratedPrediction(
            uncalibrated_soft_score=soft_score,
            p_correct=p_cal,
            calibration_method=CalibrationMethod.ISOTONIC,
            available_layers=dict(fused_rep.available_layers),
            calibration_version="v1.0",
        )
        decision_verdict = policy.decide(cal_pred, fused_report=fused_rep)

        # Structural Overrides Check
        overfit_score = float(overfit_rep.overfitting_score)
        if overfit_score >= 0.85 and decision_verdict.verdict.value == "ACCEPT":
            final_decision = "ABSTAIN"
            abstain_reason = "STATIC_OVERFIT_SIGNAL"
        else:
            final_decision = decision_verdict.verdict.value
            abstain_reason = decision_verdict.abstention_reason.value if decision_verdict.abstention_reason else None

        t_elapsed = time.perf_counter() - t_start

        logger.info(
            f"[{idx:2d}/49] {spec:<35} | {language:<6} | {modality:<11} | "
            f"Cand/Sel: {len(candidate_chunks):2d}/{len(selected_chunks):2d} | "
            f"OF: {overfit_score:.2f} | Soft: {soft_score:.4f} | P: {p_cal:.4f} | "
            f"{final_decision} ({t_elapsed:.2f}s)"
        )

        results.append({
            "id": idx,
            "github_url": target_url,
            "spec": spec,
            "owner": owner,
            "repo": repo,
            "target_id": target_id,
            "target_type": target_type,
            "language": language,
            "status": "EVALUATED",
            "files_changed_count": len(parsed_diffs),
            "hunks_count": sum(len(f.hunks) for f in parsed_diffs),
            "widened_symbols": widened_symbols,
            "modality": modality,
            "overfitting_score": round(overfit_score, 4),
            "overfit_reasons": [s.signal_type.value for s in overfit_rep.signals],
            "candidate_chunks": len(candidate_chunks),
            "selected_chunks": len(selected_chunks),
            "soft_score": round(soft_score, 4),
            "calibrated_prob": round(p_cal, 4),
            "decision": final_decision,
            "abstain_reason": abstain_reason,
            "latency_seconds": round(t_elapsed, 2),
        })

    t_batch_total = time.perf_counter() - t_batch_start

    # Persist JSON
    with RESULTS_JSON_PATH.open("w", encoding="utf-8") as f:
        json.dump(
            {
                "metadata": {
                    "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                    "total_targets": len(RAW_URLS),
                    "evaluated_targets": len(results),
                    "execution_time_seconds": round(t_batch_total, 2),
                    "frozen_tau_low": FROZEN_TAU_LOW,
                    "frozen_tau_high": FROZEN_TAU_HIGH,
                    "calibrator_source": str(FROZEN_CALIBRATOR_PATH),
                },
                "results": results,
            },
            f,
            indent=2,
        )

    # Persist CSV
    fieldnames = [
        "id", "github_url", "spec", "owner", "repo", "target_id", "target_type",
        "language", "status", "files_changed_count", "hunks_count", "modality",
        "overfitting_score", "candidate_chunks", "selected_chunks", "soft_score",
        "calibrated_prob", "decision", "abstain_reason", "latency_seconds"
    ]
    with RESULTS_CSV_PATH.open("w", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for r in results:
            writer.writerow(r)

    # Generate Markdown Report
    accept_count = sum(1 for r in results if r["decision"] == "ACCEPT")
    abstain_count = sum(1 for r in results if r["decision"] == "ABSTAIN")
    reject_count = sum(1 for r in results if r["decision"] == "REJECT")
    evaluated_count = sum(1 for r in results if r["status"] == "EVALUATED")

    mean_overfit = sum(r.get("overfitting_score", 0.0) for r in results if r["status"] == "EVALUATED") / max(1, evaluated_count)
    mean_soft = sum(r.get("soft_score", 0.0) for r in results if r["status"] == "EVALUATED") / max(1, evaluated_count)
    mean_prob = sum(r.get("calibrated_prob", 0.0) for r in results if r["status"] == "EVALUATED") / max(1, evaluated_count)

    md_lines = [
        "# PINOCCHIO — Custom 49 Targets Evaluation Report",
        "",
        "> **Evaluation Target Set**: 49 User-Supplied GitHub Pull Requests & Commit Targets  ",
        "> **Pipeline**: Deterministic Tier-1 Pipeline (Diff Ingestion -> AST Scope Widening -> Context-Aware Overfitting -> Hybrid Retrieval -> Evidence Fusion -> Frozen Isotonic Calibration -> Selective Decision)  ",
        "> **Deterministic Guarantee**: Zero external LLM API calls invoked (Cost: $0.00).  ",
        "",
        "---",
        "",
        "## 1. Executive Summary & Aggregate Telemetry",
        "",
        "| Metric | Measured Value | Operational Meaning |",
        "| :--- | :---: | :--- |",
        f"| **Total Targets Requested** | **{len(RAW_URLS)}** | User-specified targets |",
        f"| **Valid Diffs Evaluated** | **{evaluated_count} / {len(RAW_URLS)}** ({evaluated_count/len(RAW_URLS)*100:.1f}%) | Successfully retrieved and parsed |",
        f"| **ACCEPT Decisions** | **{accept_count}** ({accept_count/len(RAW_URLS)*100:.1f}%) | Met acceptance boundary ($P \\ge 0.700$) |",
        f"| **ABSTAIN Decisions** | **{abstain_count}** ({abstain_count/len(RAW_URLS)*100:.1f}%) | Uncertainty band or structural triggers |",
        f"| **REJECT Decisions** | **{reject_count}** ({reject_count/len(RAW_URLS)*100:.1f}%) | High-risk/failure boundary ($P \\le 0.260$) |",
        f"| **Mean Overfitting Score** | **{mean_overfit:.4f}** | Context-aware AST heuristic |",
        f"| **Mean Uncalibrated Soft Score** | **{mean_soft:.4f}** | Multi-modal evidence fusion score |",
        f"| **Mean Calibrated Probability ($P$)** | **{mean_prob:.4f}** | Non-parametric isotonic regression curve |",
        f"| **Total Execution Time** | **{t_batch_total:.2f}s** | Average latency: {t_batch_total/len(RAW_URLS):.2f}s / target |",
        "| **External LLM Cost** | **$0.00** | Purely deterministic evaluation |",
        "",
        "> [!IMPORTANT]",
        "> **Methodological Disclaimer**: Live GitHub PRs and commits do not have independent ground-truth labels in this run. Decisions reflect observational policy outcomes ($P \\ge 0.700$ vs uncertainty) under the frozen historical calibration distribution.",
        "",
        "---",
        "",
        "## 2. Complete Evaluation Results Table",
        "",
        "| # | Target Specification | Type | Lang | Modality | Chunks (Cand/Sel) | Overfit | Soft Score | Calibrated P | Decision |",
        "| :-: | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]

    for r in results:
        spec_link = f"[{r['spec']}]({r['github_url']})"
        chunks_str = f"{r.get('candidate_chunks', 0)}/{r.get('selected_chunks', 0)}"
        md_lines.append(
            f"| {r['id']} | {spec_link} | `{r['target_type'][:4]}` | {r['language']} | `{r['modality']}` | {chunks_str} | {r['overfitting_score']:.2f} | {r['soft_score']:.4f} | {r['calibrated_prob']:.4f} | **{r['decision']}** |"
        )

    md_lines.extend([
        "",
        "---",
        "",
        "## 3. Persistent Output Artifacts",
        f"- Markdown Report: [`output/custom_49_targets_report.md`](file:///{REPORT_MD_PATH.as_posix()})",
        f"- Structured JSON Telemetry: [`output/custom_49_targets_results.json`](file:///{RESULTS_JSON_PATH.as_posix()})",
        f"- Machine-Readable CSV: [`output/custom_49_targets_results.csv`](file:///{RESULTS_CSV_PATH.as_posix()})",
    ])

    REPORT_MD_PATH.write_text("\n".join(md_lines), encoding="utf-8")
    logger.info(f"Evaluation complete. Reports generated at:\n- {REPORT_MD_PATH}\n- {RESULTS_JSON_PATH}\n- {RESULTS_CSV_PATH}")


if __name__ == "__main__":
    run_evaluation()
