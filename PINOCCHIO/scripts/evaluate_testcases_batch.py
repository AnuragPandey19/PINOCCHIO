#!/usr/bin/env python3
# ruff: noqa: E501
"""PINOCCHIO — Testcases Batch Live Evaluation (Deterministic Tier-1 Pipeline).

Evaluates the 20 verified GitHub Pull Requests from:
tescases\\pinocchio_github_cases_verified_batch.csv

Executes the verified deterministic Tier-1 pipeline:
PR diff -> widen_patch (with hunk header symbols) -> prod/test separation
        -> context-aware overfitting -> hybrid retrieval (BM25 + BGE-small + RRF)
        -> context pruning -> deterministic AST understanding -> grounded fusion
        -> frozen isotonic calibration -> selective policy decision (ACCEPT / REJECT / ABSTAIN).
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
from dataclasses import asdict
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
logger = logging.getLogger("pinocchio.testcases_batch_eval")

FROZEN_TAU_LOW = 0.260
FROZEN_TAU_HIGH = 0.700
FROZEN_CALIBRATOR_PATH = PINOCCHIO_ROOT / "output" / "frozen_isotonic_calibrator.pkl"
DIFF_DIR = PINOCCHIO_ROOT / "output" / "live_diffs"
CSV_PATH = WORKSPACE_ROOT / "tescases" / "pinocchio_github_cases_verified_batch.csv"


def download_diff_if_needed(github_url: str, cache_path: Path) -> str:
    """Download diff from GitHub URL and cache locally."""
    if cache_path.exists() and cache_path.stat().st_size > 0:
        return cache_path.read_text(encoding="utf-8", errors="ignore")

    clean_url = github_url.rstrip("/")
    diff_url = clean_url + ".diff"
    headers = {"User-Agent": "curl/7.68.0"}
    req = urllib.request.Request(diff_url, headers=headers)

    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            content = resp.read().decode("utf-8", errors="ignore")
            cache_path.parent.mkdir(parents=True, exist_ok=True)
            cache_path.write_text(content, encoding="utf-8")
            return content
    except Exception as exc:
        logger.warning(f"Failed to download diff from {diff_url}: {exc}")
        m = re.search(r"github\.com/([^/]+)/([^/]+)/pull/(\d+)", github_url)
        if m:
            o, r, num = m.group(1), m.group(2), m.group(3)
            alt_url = f"https://patch-diff.githubusercontent.com/raw/{o}/{r}/pull/{num}.diff"
            try:
                req_alt = urllib.request.Request(alt_url, headers=headers)
                with urllib.request.urlopen(req_alt, timeout=15) as resp:
                    content = resp.read().decode("utf-8", errors="ignore")
                    cache_path.parent.mkdir(parents=True, exist_ok=True)
                    cache_path.write_text(content, encoding="utf-8")
                    return content
            except Exception as exc2:
                logger.error(f"Fallback also failed for {alt_url}: {exc2}")
        return ""


def evaluate_testcases_batch() -> None:
    logger.info(f"Loading cases from {CSV_PATH}...")
    if not CSV_PATH.exists():
        logger.error(f"CSV file not found at {CSV_PATH}")
        sys.exit(1)

    with CSV_PATH.open(encoding="utf-8") as f:
        cases = list(csv.DictReader(f))

    logger.info(f"Found {len(cases)} cases in CSV.")
    DIFF_DIR.mkdir(parents=True, exist_ok=True)

    with FROZEN_CALIBRATOR_PATH.open("rb") as f:
        calibrator = pickle.load(f)

    policy = DecisionPolicy(thresholds=DecisionThresholds(tau_low=FROZEN_TAU_LOW, tau_high=FROZEN_TAU_HIGH))
    fusion_engine = GroundedEvidenceFusionEngine()
    retriever = SelectiveRetriever(chunker=CodeAwareChunker())
    pruner = ContextPruner(max_context_tokens=8000)

    results: list[dict[str, Any]] = []
    t_batch_start = time.perf_counter()

    for row in cases:
        case_id = row["id"]
        github_url = row["github_url"]
        m_url = re.search(r"github\.com/([^/]+)/([^/]+)/pull/(\d+)", github_url)
        if m_url:
            owner, repo, pr_number = m_url.group(1), m_url.group(2), int(m_url.group(3))
        else:
            owner, repo, pr_number = row["owner"], row["repo"], int(row["pr_number"])
        spec = f"{owner}/{repo}#{pr_number}"
        title = row.get("title", "")
        description = row.get("description", "")
        language = row.get("language") or "Python"

        diff_cache = DIFF_DIR / f"testcase_{case_id}_{owner}_{repo}_{pr_number}.diff"
        raw_text = download_diff_if_needed(github_url, diff_cache)

        # Check if the content is valid unified diff
        is_html_error_page = raw_text.lstrip().startswith("<!DOCTYPE") or raw_text.lstrip().startswith("<html") or not raw_text.strip()
        parsed_diffs = parse_unified_diff(raw_text) if not is_html_error_page else []
        is_pull_request = bool(parsed_diffs)

        if not is_pull_request:
            record = {
                "id": case_id,
                "spec": spec,
                "github_url": github_url,
                "target_type": "GITHUB_ISSUE_OR_UNAVAILABLE",
                "is_pull_request": False,
                "title": title or spec,
                "status": "DIFF_UNAVAILABLE",
                "execution_seconds": 0.0,
            }
            results.append(record)
            logger.warning(f"[{case_id:>2}/20] {spec:<35} | DIFF_UNAVAILABLE")
            continue

        diff_sha = hashlib.sha256(raw_text.encode("utf-8")).hexdigest()
        pr_title = title if title else f"{owner}/{repo}#{pr_number}"

        t0_pr = time.perf_counter()

        # 1. Parse unified diff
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
            pr_number=pr_number,
            title=pr_title,
            body=description,
            state="open",
            author="contributor",
            base_sha=row.get("base_sha") or diff_sha[:12],
            head_sha=row.get("commit_sha") or diff_sha[12:24],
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

        # 2. Patch Widening
        widened_res = widen_patch(ingested_pr)

        # 3. Deterministic AST Patch Understanding
        runtime_status = LLMRuntimeStatus()
        understanding = understand_patch(
            bug_description=description,
            pr_title=metadata.title,
            pr_description=description,
            patch_diff=raw_text,
            widened_result=widened_res,
            runtime_status=runtime_status,
        )

        # 4. Selective Hybrid Retrieval
        candidate_chunks = retriever.retrieve(
            ingested_pr=ingested_pr,
            widened_result=widened_res,
            understanding=understanding,
            repo_files_content=repo_files,
        )

        # 5. Context Pruning
        selected_chunks, pruning_report = pruner.prune(
            candidate_chunks=candidate_chunks,
            understanding=understanding,
            runtime_status=runtime_status,
        )

        # 6. Context-Aware Overfitting Analysis
        test_files_content = {p: c for p, c in repo_files.items() if is_test_or_doc_filepath(p)}
        overfit_rep = detect_overfitting_signals(
            patch_diff=raw_text,
            test_files_content=test_files_content,
            understanding=understanding,
        )

        # 7. Modality Classification
        mod_rep = classify_patch_modality(raw_text, pr_title=metadata.title)

        # 8. Grounded Evidence Fusion
        fused_rep = fusion_engine.fuse_evidence(
            ci_evidence=None,
            overfitting_report=overfit_rep,
            understanding=understanding,
            pruning_report=pruning_report,
        )

        # 9. Isotonic Calibration
        p_cal = calibrator.predict_single(fused_rep.soft_score)

        # 10. Selective Decision Policy
        cal_pred = CalibratedPrediction(
            uncalibrated_soft_score=fused_rep.soft_score,
            p_correct=p_cal,
            calibration_method=CalibrationMethod.ISOTONIC,
            available_layers=dict(fused_rep.available_layers),
            calibration_version="v1.0",
        )
        decision = policy.decide(cal_pred, fused_report=fused_rep)

        total_latency = time.perf_counter() - t0_pr

        selected_ids = {c.chunk_id for c in selected_chunks}
        candidate_chunks_detail = [
            {
                "chunk_id": c.chunk_id,
                "file": c.chunk.file,
                "symbol": c.chunk.symbol,
                "chunk_type": c.chunk.chunk_type,
                "bm25_score": round(c.bm25_score, 4),
                "bm25_rank": c.bm25_rank,
                "dense_score": round(c.dense_score, 4),
                "dense_rank": c.dense_rank,
                "rrf_score": round(c.rrf_score, 4),
                "retrieval_method": c.retrieval_method,
                "was_selected": c.chunk_id in selected_ids,
            }
            for c in candidate_chunks
        ]

        record = {
            "id": case_id,
            "spec": spec,
            "github_url": github_url,
            "target_type": "PULL_REQUEST",
            "is_pull_request": True,
            "title": metadata.title,
            "description": description,
            "language": language,
            "diff_sha": diff_sha,
            "diff_length_bytes": len(raw_text),
            "files_changed_count": len(changed_files),
            "production_files_count": len(changed_prod_files),
            "test_files_count": len(changed_test_files),
            "modality": {
                "primary": mod_rep.primary_modality.value,
                "secondary": [m.value for m in mod_rep.secondary_modalities],
                "rationale": mod_rep.rationale,
            },
            "widening": {
                "total_changed_symbols": len(widened_res.all_changed_symbols),
                "all_changed_symbols": widened_res.all_changed_symbols,
            },
            "retrieval": {
                "candidate_chunks_count": len(candidate_chunks),
                "selected_chunks_count": len(selected_chunks),
                "candidate_chunks_sample": candidate_chunks_detail[:5],
            },
            "overfitting": {
                "overfit_score": round(overfit_rep.overfitting_score, 4),
                "is_suspicious": overfit_rep.is_suspicious,
                "signals_count": len(overfit_rep.signals),
                "signals": [asdict(s) for s in overfit_rep.signals],
            },
            "fusion": {
                "soft_score": round(fused_rep.soft_score, 4),
                "llm_confidence": round(fused_rep.llm_understanding_confidence, 4) if fused_rep.llm_understanding_confidence is not None else None,
                "available_layers": dict(fused_rep.available_layers),
            },
            "calibration": {
                "uncalibrated_soft_score": round(cal_pred.uncalibrated_soft_score, 4),
                "calibrated_probability": round(cal_pred.p_correct, 4),
            },
            "decision": {
                "verdict": decision.verdict.value,
                "abstention_reason": decision.abstention_reason.value if decision.abstention_reason else None,
                "structural_trigger_fired": decision.structural_trigger_fired,
                "explanation": decision.explanation,
            },
            "execution": {
                "total_latency_seconds": round(total_latency, 4),
            },
        }

        results.append(record)
        logger.info(
            f"[{case_id:>2}/20] {spec:<35} | {record['modality']['primary']:<12} | "
            f"OF={record['overfitting']['overfit_score']:.2f} | Soft={record['fusion']['soft_score']:.4f} | "
            f"P={record['calibration']['calibrated_probability']:.4f} | Verdict={record['decision']['verdict']:<7} | "
            f"Time={total_latency:.2f}s"
        )

    total_batch_time = time.perf_counter() - t_batch_start

    # Persist JSON
    out_json = PINOCCHIO_ROOT / "output" / "testcases_verified_batch_results.json"
    with out_json.open("w", encoding="utf-8") as f:
        json.dump(
            {
                "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                "source_dataset": str(CSV_PATH),
                "total_targets": len(cases),
                "total_batch_time_seconds": round(total_batch_time, 2),
                "results": results,
            },
            f,
            indent=2,
        )
    logger.info(f"Saved JSON results to {out_json}")

    # Persist CSV
    out_csv = PINOCCHIO_ROOT / "output" / "testcases_verified_batch_results.csv"
    with out_csv.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow([
            "id", "spec", "github_url", "is_pull_request", "language", "modality",
            "diff_sha", "changed_files", "candidate_chunks", "selected_chunks",
            "overfit_score", "soft_score", "calibrated_p", "verdict", "abstention_reason",
            "latency_seconds",
        ])
        for r in results:
            if r.get("is_pull_request"):
                writer.writerow([
                    r["id"],
                    r["spec"],
                    r["github_url"],
                    True,
                    r["language"],
                    r["modality"]["primary"],
                    r["diff_sha"][:12],
                    r["files_changed_count"],
                    r["retrieval"]["candidate_chunks_count"],
                    r["retrieval"]["selected_chunks_count"],
                    r["overfitting"]["overfit_score"],
                    r["fusion"]["soft_score"],
                    r["calibration"]["calibrated_probability"],
                    r["decision"]["verdict"],
                    r["decision"]["abstention_reason"] or "",
                    r["execution"]["total_latency_seconds"],
                ])
            else:
                writer.writerow([
                    r["id"], r["spec"], r["github_url"], False, "", "",
                    "", 0, 0, 0, 0.0, 0.0, 0.0, "DIFF_UNAVAILABLE", "", 0.0,
                ])
    logger.info(f"Saved CSV results to {out_csv}")

    # Persist Markdown Report
    pr_results = [r for r in results if r.get("is_pull_request")]
    total_prs = len(pr_results)
    accept_count = sum(1 for r in pr_results if r["decision"]["verdict"] == "ACCEPT")
    abstain_count = sum(1 for r in pr_results if r["decision"]["verdict"] == "ABSTAIN")
    reject_count = sum(1 for r in pr_results if r["decision"]["verdict"] == "REJECT")

    mean_overfit = sum(r["overfitting"]["overfit_score"] for r in pr_results) / total_prs if total_prs else 0.0
    mean_soft = sum(r["fusion"]["soft_score"] for r in pr_results) / total_prs if total_prs else 0.0
    mean_p = sum(r["calibration"]["calibrated_probability"] for r in pr_results) / total_prs if total_prs else 0.0
    mean_latency = sum(r["execution"]["total_latency_seconds"] for r in pr_results) / total_prs if total_prs else 0.0

    md_lines = [
        "# PINOCCHIO — Testcases Batch Verified Evaluation Report",
        "",
        "> **Dataset Source**: `tescases\\pinocchio_github_cases_verified_batch.csv`  ",
        "> **Execution Pipeline**: Deterministic Tier-1 Pipeline (Diff Ingestion -> AST Scope Widening -> Context-Aware Overfitting -> Hybrid BM25/BGE Retrieval -> Evidence Fusion -> Frozen Isotonic Calibration -> Selective Decision).  ",
        "> **Deterministic Guarantee**: Zero external LLM API calls invoked (Cost: $0.00).",
        "",
        "---",
        "",
        "## 1. Executive Summary & Aggregate Telemetry",
        "",
        "| Metric | Measured Value | Operational Meaning |",
        "| :--- | :---: | :--- |",
        f"| **Total Cases Evaluated** | **{len(cases)}** | Complete set from verified batch CSV |",
        f"| **Valid Pull Requests Evaluated** | **{total_prs}** ({total_prs / len(cases) * 100:.1f}%) | Targets with valid unified code diffs |",
        f"| **ACCEPT Verdicts** | **{accept_count}** ({accept_count / total_prs * 100:.1f}%) | Met Tier-1 acceptance threshold (P >= 0.700) |",
        f"| **ABSTAIN Verdicts** | **{abstain_count}** ({abstain_count / total_prs * 100:.1f}%) | Uncertainty band (0.260 < P < 0.700) or structural triggers |",
        f"| **REJECT Verdicts** | **{reject_count}** ({reject_count / total_prs * 100:.1f}%) | Severe failure signal falling below tau_low (0.260) |",
        f"| **Mean Overfitting Score** | **{mean_overfit:.4f}** | Context-aware heuristic evaluating production vs test |",
        f"| **Mean Uncalibrated Soft Score** | **{mean_soft:.4f}** | Grounded fusion combining overfitting and AST understanding |",
        f"| **Mean Calibrated Probability** | **{mean_p:.4f}** | Non-parametric isotonic regression via historical calibrator |",
        f"| **Average Pipeline Latency** | **{mean_latency:.2f}s** | Neural dense retrieval + BM25 + AST parsing per PR |",
        f"| **Total Batch Time** | **{total_batch_time:.2f}s** | End-to-end execution time |",
        "| **External LLM Cost** | **$0.00** | Zero API billing |",
        "",
        "---",
        "",
        "## 2. Detailed Per-PR Evaluation Table",
        "",
        "| ID | PR Spec | Language | Modality | Widened Symbols | Chunks | Overfit | Soft Score | Calibrated P | Decision |",
        "| :-: | :--- | :---: | :---: | :--- | :---: | :---: | :---: | :---: | :---: |",
    ]

    for r in pr_results:
        cid = r["id"]
        spec_link = f"[{r['spec']}]({r['github_url']})"
        lang = r["language"]
        mod = r["modality"]["primary"]
        syms = ", ".join(r["widening"]["all_changed_symbols"][:2]) or "<module>"
        chunks = f"{r['retrieval']['candidate_chunks_count']}/{r['retrieval']['selected_chunks_count']}"
        of = f"{r['overfitting']['overfit_score']:.2f}"
        soft = f"{r['fusion']['soft_score']:.4f}"
        p = f"{r['calibration']['calibrated_probability']:.4f}"
        verdict = f"**{r['decision']['verdict']}**"
        md_lines.append(f"| {cid} | {spec_link} | {lang} | `{mod}` | `{syms}` | {chunks} | {of} | {soft} | {p} | {verdict} |")

    md_lines.extend([
        "",
        "---",
        "",
        "## 3. Epistemological and Experimental Boundaries",
        "",
        "1. **Observational Live Study**: Because live public GitHub pull requests do not have post-facto ground-truth correctness labels, this study does NOT calculate precision, recall, F1, accuracy, or false-positive/negative rates.",
        "2. **Policy-Relative Decisions**: An `ACCEPT` indicates solely that the patch crossed the frozen policy acceptance boundary ($P \\ge 0.700$) under the frozen historical APR calibrator without structural triggers.",
        "3. **Deterministic Fallback Evaluation**: Live external LLM APIs were not called in this run. This evaluation validates the Tier-1 computational data flow, retrieval relevance, context pruning, and evidence fusion under multi-modal repository inputs.",
        "",
        "Complete structured JSON records are persisted in [`output/testcases_verified_batch_results.json`](file:///PINOCCHIO/output/testcases_verified_batch_results.json).",
        "Tabular CSV results are preserved in [`output/testcases_verified_batch_results.csv`](file:///PINOCCHIO/output/testcases_verified_batch_results.csv).",
    ])

    out_md = PINOCCHIO_ROOT / "output" / "testcases_verified_batch_report.md"
    out_md.write_text("\n".join(md_lines), encoding="utf-8")
    logger.info(f"Generated evaluation report at {out_md}")


if __name__ == "__main__":
    evaluate_testcases_batch()
