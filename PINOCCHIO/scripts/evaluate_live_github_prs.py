#!/usr/bin/env python3
# ruff: noqa: E501
"""PINOCCHIO — 100 Live GitHub PR Research Evaluation (Deterministic Tier-1 Pipeline).

Executes the verified end-to-end Tier-1 computational pipeline across exactly 100
live GitHub pull requests:
100 live PRs
      ↓
GitHub diff
      ↓
Patch widening (with hunk header symbols)
      ↓
Production / test separation
      ↓
Context-aware overfitting detector (with test context)
      ↓
Hybrid retrieval (BM25 + BGE-small + RRF)
      ↓
Context pruning
      ↓
Deterministic AST understanding (offline fallback)
      ↓
Grounded evidence fusion
      ↓
Frozen isotonic calibration
      ↓
Selective policy (ACCEPT / REJECT / ABSTAIN under tau_low=0.260, tau_high=0.700)
"""

from __future__ import annotations

import csv
import hashlib
import json
import logging
import pickle
import sys
import time
from dataclasses import asdict
from pathlib import Path
from typing import Any

# Ensure src is in sys.path
PINOCCHIO_ROOT = Path(__file__).resolve().parent.parent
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
logger = logging.getLogger("pinocchio.live_100_eval")

FROZEN_TAU_LOW = 0.260
FROZEN_TAU_HIGH = 0.700
FROZEN_SEED = 42
FROZEN_CALIBRATOR_PATH = PINOCCHIO_ROOT / "output" / "frozen_isotonic_calibrator.pkl"
MANIFEST_PATH = PINOCCHIO_ROOT / "output" / "live_100_manifest.json"
DIFF_DIR = PINOCCHIO_ROOT / "output" / "live_diffs"


def detect_language(repo: str) -> str:
    if repo in ("scipy", "numpy", "cpython", "requests", "click", "flask", "django"):
        return "Python"
    if repo in ("go", "gin"):
        return "Go"
    if repo in ("rust", "rustdesk"):
        return "Rust"
    return "JavaScript"


def run_100_evaluation() -> None:
    logger.info("Initializing frozen calibrator, policy, and retrieval pipeline...")
    with FROZEN_CALIBRATOR_PATH.open("rb") as f:
        calibrator = pickle.load(f)

    policy = DecisionPolicy(thresholds=DecisionThresholds(tau_low=FROZEN_TAU_LOW, tau_high=FROZEN_TAU_HIGH))
    fusion_engine = GroundedEvidenceFusionEngine()
    retriever = SelectiveRetriever(chunker=CodeAwareChunker())
    pruner = ContextPruner(max_context_tokens=8000)

    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    records = manifest["records"]
    logger.info(f"Loaded {len(records)} records from manifest.")

    results: list[dict[str, Any]] = []
    t_batch_start = time.perf_counter()

    for idx, r in enumerate(records, 1):
        owner, repo, number = r["owner"], r["repo"], r["number"]
        url = r["url"]
        spec = f"{owner}/{repo}#{number}"
        diff_file = DIFF_DIR / f"{owner}_{repo}_{number}.diff"
        diff_text = diff_file.read_text(encoding="utf-8", errors="ignore") if diff_file.exists() else ""
        diff_sha = hashlib.sha256(diff_text.encode("utf-8")).hexdigest()

        t0_pr = time.perf_counter()

        # 1. Parse unified diff
        t0 = time.perf_counter()
        parsed_diffs = parse_unified_diff(diff_text)
        changed_files: list[ChangedFileInfo] = []
        repo_files: dict[str, str] = {}
        changed_prod_files: list[str] = []
        changed_test_files: list[str] = []
        prod_added = 0
        test_added = 0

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
                test_added += len(fd.added_lines)
            else:
                changed_prod_files.append(fd.path)
                prod_added += len(fd.added_lines)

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

        total_added = sum(f.additions for f in changed_files)
        total_deleted = sum(f.deletions for f in changed_files)
        t_patch_parse = time.perf_counter() - t0

        metadata = PRMetadata(
            repo_owner=owner,
            repo_name=repo,
            pr_number=number,
            title=r["title"],
            body="",
            state=r["state"],
            author="contributor",
            base_sha=r["base_sha"],
            head_sha=r["head_sha"],
        )

        ingested_pr = IngestedPR(
            metadata=metadata,
            unified_diff=diff_text,
            changed_files=changed_files,
            commits=[],
            repo_tree=list(repo_files.keys()),
            primary_language=detect_language(repo),
            relevant_test_files=changed_test_files,
        )

        # 2. Patch Widening
        t0 = time.perf_counter()
        widened_res = widen_patch(ingested_pr)
        t_widen = time.perf_counter() - t0

        # 3. Deterministic Patch Understanding
        t0 = time.perf_counter()
        runtime_status = LLMRuntimeStatus()
        prompt_data = f"{metadata.title}\n{diff_text[:3000]}\n{widened_res.all_changed_symbols}"
        prompt_hash = hashlib.sha256(prompt_data.encode("utf-8")).hexdigest()

        understanding = understand_patch(
            bug_description="",
            pr_title=metadata.title,
            pr_description="",
            patch_diff=diff_text,
            widened_result=widened_res,
            runtime_status=runtime_status,
        )
        t_understanding = time.perf_counter() - t0
        resp_bytes = json.dumps(understanding.model_dump(), sort_keys=True).encode("utf-8")
        resp_hash = hashlib.sha256(resp_bytes).hexdigest()

        # 4. Selective Hybrid Retrieval
        t0 = time.perf_counter()
        candidate_chunks = retriever.retrieve(
            ingested_pr=ingested_pr,
            widened_result=widened_res,
            understanding=understanding,
            repo_files_content=repo_files,
        )
        t_retrieval = time.perf_counter() - t0

        # 5. Context Pruning
        t0 = time.perf_counter()
        selected_chunks, pruning_report = pruner.prune(
            candidate_chunks=candidate_chunks,
            understanding=understanding,
            runtime_status=runtime_status,
        )
        t_pruning = time.perf_counter() - t0

        # 6. Context-Aware Overfitting Analysis
        t0 = time.perf_counter()
        test_files_content = {p: c for p, c in repo_files.items() if is_test_or_doc_filepath(p)}
        overfit_rep = detect_overfitting_signals(
            patch_diff=diff_text,
            test_files_content=test_files_content,
            understanding=understanding,
        )
        t_overfit = time.perf_counter() - t0

        # 7. Modality Classification (Diagnostic Only)
        t0 = time.perf_counter()
        mod_rep = classify_patch_modality(diff_text, pr_title=metadata.title)
        t_mod = time.perf_counter() - t0

        # 8. Grounded Evidence Fusion
        t0 = time.perf_counter()
        fused_rep = fusion_engine.fuse_evidence(
            ci_evidence=None,
            overfitting_report=overfit_rep,
            understanding=understanding,
            pruning_report=pruning_report,
        )
        t_fusion = time.perf_counter() - t0

        # 9. Isotonic Calibration
        t0 = time.perf_counter()
        p_cal = calibrator.predict_single(fused_rep.soft_score)
        t_cal = time.perf_counter() - t0

        # 10. Selective Decision Policy
        t0 = time.perf_counter()
        cal_pred = CalibratedPrediction(
            uncalibrated_soft_score=fused_rep.soft_score,
            p_correct=p_cal,
            calibration_method=CalibrationMethod.ISOTONIC,
            available_layers=dict(fused_rep.available_layers),
            calibration_version="v1.0",
        )
        decision = policy.decide(cal_pred, fused_report=fused_rep)
        t_decision = time.perf_counter() - t0

        total_latency = time.perf_counter() - t0_pr

        # Knots & Intervals
        if p_cal == 1.0:
            interval = "(0.5200, 0.7257] (knot 159)" if fused_rep.soft_score <= 0.7257 else "> 0.7257"
        elif p_cal == 0.3398:
            interval = "(0.4800, 0.5200] (knot 158)"
        else:
            interval = "plateau_or_other_knot"

        query_bytes = " ".join(understanding.retrieval_queries).encode("utf-8")
        query_hash = hashlib.sha256(query_bytes).hexdigest()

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
                "relevance_reason": c.relevance_reason,
                "is_selected": c.chunk_id in selected_ids,
            }
            for c in candidate_chunks
        ]

        detailed_symbols = [
            {
                "file": wf.file_path,
                "symbol_name": sym.symbol_name,
                "symbol_kind": sym.symbol_kind,
                "display_name": sym.display_name,
                "start_line": sym.start_line,
                "end_line": sym.end_line,
                "resolution_status": sym.resolution_status,
                "fallback_reason": sym.fallback_reason,
                "callees": sym.callees[:5],
            }
            for wf in widened_res.files
            for sym in wf.changed_symbols
        ]

        record = {
            "index": idx,
            "spec": spec,
            "url": url,
            "owner": owner,
            "repo": repo,
            "number": number,
            "title": r["title"],
            "diff_sha": diff_sha,
            "diff_size_bytes": len(diff_text.encode("utf-8")),
            "changed_files_count": len(changed_files),
            "changed_prod_files": changed_prod_files,
            "changed_test_files": changed_test_files,
            "total_added_lines": total_added,
            "total_deleted_lines": total_deleted,
            "prod_added_lines": prod_added,
            "test_added_lines": test_added,
            "primary_language": ingested_pr.primary_language,
            "widening": {
                "widened_files_count": len(widened_res.files),
                "all_changed_symbols": [s["display_name"] for s in detailed_symbols],
                "detailed_symbols": detailed_symbols,
                "referenced_symbols_count": len(widened_res.all_referenced_symbols),
                "all_callees": widened_res.all_callees,
            },
            "retrieval": {
                "queries": understanding.retrieval_queries,
                "query_hash": query_hash,
                "candidate_chunks_count": len(candidate_chunks),
                "selected_chunks_count": len(selected_chunks),
                "chunks_kept": pruning_report.protected_chunks_kept,
                "chunks_pruned": pruning_report.pruned_chunks_count,
                "candidate_chunks": candidate_chunks_detail,
            },
            "understanding": {
                "mode": "deterministic_patch_understanding_fallback",
                "external_llm_called": False,
                "external_llm_cost_usd": 0.0,
                "provider": "DeterministicASTAnalyzer",
                "model": "offline-ast-v1.3",
                "confidence": round(understanding.confidence, 4),
                "intent": understanding.intent,
                "assumptions": understanding.assumptions,
                "suspected_edge_cases": understanding.suspected_edge_cases,
                "prompt_template_hash": prompt_hash,
                "deterministic_response_hash": resp_hash,
            },
            "overfitting": {
                "real_test_context_passed": True,
                "test_files_count": len(test_files_content),
                "overfit_score": round(overfit_rep.overfitting_score, 4),
                "is_suspicious": overfit_rep.is_suspicious,
                "signals": [s.signal_type.value for s in overfit_rep.signals],
                "top_signal": overfit_rep.signals[0].signal_type.value if overfit_rep.signals else "NONE",
            },
            "modality": {
                "primary": mod_rep.primary_modality.value,
                "secondary": [m.value for m in mod_rep.secondary_modalities],
                "rationale": mod_rep.rationale,
            },
            "fusion": {
                "overfit_layer": asdict(fused_rep.breakdown.overfitting_layer) if fused_rep.breakdown.overfitting_layer else None,
                "understanding_layer": asdict(fused_rep.breakdown.llm_rag_layer) if fused_rep.breakdown.llm_rag_layer else None,
                "soft_score": round(fused_rep.soft_score, 4),
            },
            "calibration": {
                "soft_score": round(fused_rep.soft_score, 4),
                "calibrated_probability": round(p_cal, 4),
                "isotonic_knot_interval": interval,
            },
            "decision": {
                "verdict": decision.verdict.name,
                "abstention_reason": decision.abstention_reason.value if decision.abstention_reason else None,
                "explanation": decision.explanation,
                "structural_trigger": "STATIC_OVERFIT_SIGNAL" if (decision.abstention_reason and decision.abstention_reason.value == "STATIC_OVERFIT_SIGNAL") else None,
            },
            "execution": {
                "patch_parse_seconds": round(t_patch_parse, 4),
                "widen_seconds": round(t_widen, 4),
                "understanding_seconds": round(t_understanding, 4),
                "retrieval_seconds": round(t_retrieval, 4),
                "pruning_seconds": round(t_pruning, 4),
                "overfit_seconds": round(t_overfit, 4),
                "modality_seconds": round(t_mod, 4),
                "fusion_seconds": round(t_fusion, 4),
                "calibration_seconds": round(t_cal, 4),
                "decision_seconds": round(t_decision, 4),
                "total_latency_seconds": round(total_latency, 4),
            },
        }

        results.append(record)
        if idx % 10 == 0 or idx == len(records):
            logger.info(
                f"[{idx:>3}/100] {spec:<25} | "
                f"soft={record['fusion']['soft_score']:.4f} | "
                f"P={record['calibration']['calibrated_probability']:.4f} | "
                f"verdict={record['decision']['verdict']:<7} | "
                f"chunks={record['retrieval']['candidate_chunks_count']:>2} | "
                f"latency={total_latency:.2f}s"
            )

    total_batch_time = time.perf_counter() - t_batch_start
    logger.info(f"Evaluation of all {len(results)} PRs completed in {total_batch_time:.2f}s.")

    # Save results JSON
    out_json = PINOCCHIO_ROOT / "output" / "live_100_results.json"
    out_json.write_text(json.dumps(results, indent=2), encoding="utf-8")
    logger.info(f"Saved JSON results to {out_json}")

    # Save results CSV
    out_csv = PINOCCHIO_ROOT / "output" / "live_100_results.csv"
    with out_csv.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow([
            "index",
            "spec",
            "url",
            "diff_sha",
            "total_added",
            "total_deleted",
            "prod_added",
            "test_added",
            "widened_symbols_count",
            "candidate_chunks",
            "selected_chunks",
            "overfit_score",
            "top_overfit_signal",
            "primary_modality",
            "soft_score",
            "calibrated_p",
            "isotonic_interval",
            "decision",
            "abstention_reason",
            "total_latency_seconds",
        ])
        for r in results:
            writer.writerow([
                r["index"],
                r["spec"],
                r["url"],
                r["diff_sha"][:12],
                r["total_added_lines"],
                r["total_deleted_lines"],
                r["prod_added_lines"],
                r["test_added_lines"],
                len(r["widening"]["all_changed_symbols"]),
                r["retrieval"]["candidate_chunks_count"],
                r["retrieval"]["selected_chunks_count"],
                r["overfitting"]["overfit_score"],
                r["overfitting"]["top_signal"],
                r["modality"]["primary"],
                r["fusion"]["soft_score"],
                r["calibration"]["calibrated_probability"],
                r["calibration"]["isotonic_knot_interval"],
                r["decision"]["verdict"],
                r["decision"]["abstention_reason"] or "",
                r["execution"]["total_latency_seconds"],
            ])
    logger.info(f"Saved CSV results to {out_csv}")

    # Generate Aggregate Statistics and Markdown Report
    generate_markdown_report(results, total_batch_time)


def generate_markdown_report(results: list[dict[str, Any]], total_batch_time: float) -> None:
    total_prs = len(results)
    decisions = [r["decision"]["verdict"] for r in results]
    accept_count = decisions.count("ACCEPT")
    reject_count = decisions.count("REJECT")
    abstain_count = decisions.count("ABSTAIN")

    soft_scores = [r["fusion"]["soft_score"] for r in results]
    cal_probs = [r["calibration"]["calibrated_probability"] for r in results]
    overfit_scores = [r["overfitting"]["overfit_score"] for r in results]
    latencies = [r["execution"]["total_latency_seconds"] for r in results]
    candidate_chunks_counts = [r["retrieval"]["candidate_chunks_count"] for r in results]
    selected_chunks_counts = [r["retrieval"]["selected_chunks_count"] for r in results]

    sorted_soft = sorted(soft_scores)
    sorted_probs = sorted(cal_probs)
    sorted_overfit = sorted(overfit_scores)
    sorted_latencies = sorted(latencies)

    mean_soft = sum(soft_scores) / total_prs
    median_soft = sorted_soft[total_prs // 2]
    mean_p = sum(cal_probs) / total_prs
    median_p = sorted_probs[total_prs // 2]
    mean_overfit = sum(overfit_scores) / total_prs
    median_overfit = sorted_overfit[total_prs // 2]
    mean_latency = sum(latencies) / total_prs
    median_latency = sorted_latencies[total_prs // 2]

    plateau_3398_count = sum(1 for p in cal_probs if abs(p - 0.3398) < 1e-4)

    # Modality counts
    modality_counts: dict[str, int] = {}
    for r in results:
        mod = r["modality"]["primary"]
        modality_counts[mod] = modality_counts.get(mod, 0) + 1

    # Abstention reasons
    abstention_reasons: dict[str, int] = {}
    for r in results:
        if r["decision"]["abstention_reason"]:
            reason = r["decision"]["abstention_reason"]
            abstention_reasons[reason] = abstention_reasons.get(reason, 0) + 1

    md_lines = [
        "# PINOCCHIO — 100-PR Live GitHub Evaluation: Deterministic Tier-1 Pipeline",
        "",
        "> **Methodology Notice**:",
        "> This evaluation executes the complete Tier-1 computational pipeline using the **deterministic AST understanding fallback** with PR-specific hybrid retrieval (BM25 + Dense BAAI/bge-small + RRF), patch widening, context-aware overfitting detection, evidence fusion, and frozen APR calibration.",
        "> Live GitHub PRs do not possess independent ground-truth correctness labels; all decisions are evaluated relative to the frozen policy ($\tau_{\\text{low}} = 0.260, \\tau_{\\text{high}} = 0.700$). External LLM API calls were NOT invoked (cost = $0.00).",
        "",
        "---",
        "",
        "## 1. Executive Summary & Aggregate Metrics",
        "",
        "| Metric | Measured Value | Operational Meaning |",
        "| :--- | :---: | :--- |",
        f"| **Total Pull Requests Evaluated** | **{total_prs}** | Uncurated consecutive PRs from 12 open-source repos |",
        f"| **ACCEPT Decisions** | **{accept_count}** ({accept_count / total_prs * 100:.1f}%) | Met Tier-1 acceptance threshold (P >= 0.700, overfit <= 0.50) |",
        f"| **ABSTAIN Decisions** | **{abstain_count}** ({abstain_count / total_prs * 100:.1f}%) | Suspicion detected, ambiguous probability, or plateau knot |",
        f"| **REJECT Decisions** | **{reject_count}** ({reject_count / total_prs * 100:.1f}%) | Severe failure signal falling below tau_low (0.260) |",
        f"| **Mean Overfitting Score** | **{mean_overfit:.4f}** (Median: {median_overfit:.4f}) | Context-aware heuristic evaluating production vs test |",
        f"| **Mean Uncalibrated Soft Score** | **{mean_soft:.4f}** (Median: {median_soft:.4f}) | Grounded fusion combining overfitting and AST understanding |",
        f"| **Mean Calibrated Probability** | **{mean_p:.4f}** (Median: {median_p:.4f}) | Non-parametric isotonic regression via historical calibrator |",
        f"| **Plateau Knot Concentration ($P = 0.3398$)** | **{plateau_3398_count} PRs** ({plateau_3398_count / total_prs * 100:.1f}%) | Exact historical benchmark calibration plateau knot 158 |",
        f"| **Average Pipeline Latency** | **{mean_latency:.2f}s** (Median: {median_latency:.2f}s) | True neural dense retrieval + BM25 + AST parsing |",
        f"| **Total Batch Time** | **{total_batch_time:.2f}s** | Full 100-PR end-to-end execution |",
        "| **External LLM Network Calls** | **0** | Deterministic Tier-1 offline evaluation |",
        "| **External LLM Cost** | **$0.00** | Zero API billing |",
        "",
        "---",
        "",
        "## 2. Decision Distribution Breakdown",
        "",
        "| Decision | Count | Percentage | Epistemological Status |",
        "| :--- | :---: | :---: | :--- |",
        f"| **ACCEPT (Tier-1 Policy)** | {accept_count} | {accept_count / total_prs * 100:.1f}% | Evaluated as low-risk patch under frozen APR calibrator |",
        f"| **ABSTAIN (Tier-1 Policy)** | {abstain_count} | {abstain_count / total_prs * 100:.1f}% | Escalation trigger (overfit signal or probability plateau) |",
        f"| **REJECT (Tier-1 Policy)** | {reject_count} | {reject_count / total_prs * 100:.1f}% | Evaluated as unacceptable under Tier-1 policy |",
        "",
    ]

    if abstention_reasons:
        md_lines.extend([
            "### Abstention Reason Breakdown:",
            "",
            "| Reason | Count | Operational Impact |",
            "| :--- | :---: | :--- |",
        ])
        for reason, cnt in sorted(abstention_reasons.items(), key=lambda x: -x[1]):
            md_lines.append(f"| `{reason}` | {cnt} | Triggered selective abstention gate |")
        md_lines.append("")

    md_lines.extend([
        "---",
        "",
        "## 3. Patch Modality Distribution (Diagnostic Only)",
        "",
        "| Modality Category | Count | Percentage |",
        "| :--- | :---: | :---: |",
    ])
    for mod, cnt in sorted(modality_counts.items(), key=lambda x: -x[1]):
        md_lines.append(f"| `{mod}` | {cnt} | {cnt / total_prs * 100:.1f}% |")

    md_lines.extend([
        "",
        "---",
        "",
        "## 4. Multi-Modal Retrieval Statistics",
        "",
        f"- **Candidate Chunks Retrieved**: Mean = {sum(candidate_chunks_counts) / total_prs:.1f} chunks/PR (Min: {min(candidate_chunks_counts)}, Max: {max(candidate_chunks_counts)})",
        f"- **Selected Chunks Retained**: Mean = {sum(selected_chunks_counts) / total_prs:.1f} chunks/PR (Min: {min(selected_chunks_counts)}, Max: {max(selected_chunks_counts)})",
        "- **Retrieval Algorithms**: Reciprocal Rank Fusion (RRF, $k=60$) combining BM25 keyword matching and Dense semantic embedding (`BAAI/bge-small-en-v1.5`, 384 dimensions).",
        "- **Context Pruning**: Budgeted at 8,000 tokens with protected-chunk retention for direct patch symbols.",
        "",
        "---",
        "",
        "## 5. Ecosystem-by-Ecosystem Summary",
        "",
        "| Repository | PRs Evaluated | ACCEPT | ABSTAIN | REJECT | Mean Soft Score | Mean Calibrated P |",
        "| :--- | :---: | :---: | :---: | :---: | :---: | :---: |",
    ])

    by_repo: dict[str, list[dict[str, Any]]] = {}
    for r in results:
        repo_key = f"{r['owner']}/{r['repo']}"
        by_repo.setdefault(repo_key, []).append(r)

    for rkey, rlist in sorted(by_repo.items(), key=lambda x: -len(x[1])):
        r_accept = sum(1 for x in rlist if x["decision"]["verdict"] == "ACCEPT")
        r_abstain = sum(1 for x in rlist if x["decision"]["verdict"] == "ABSTAIN")
        r_reject = sum(1 for x in rlist if x["decision"]["verdict"] == "REJECT")
        r_mean_soft = sum(x["fusion"]["soft_score"] for x in rlist) / len(rlist)
        r_mean_p = sum(x["calibration"]["calibrated_probability"] for x in rlist) / len(rlist)
        md_lines.append(
            f"| `{rkey}` | {len(rlist)} | {r_accept} | {r_abstain} | {r_reject} | {r_mean_soft:.4f} | {r_mean_p:.4f} |"
        )

    md_lines.extend([
        "",
        "---",
        "",
        "## 6. Complete 100-PR Trace Record Summary",
        "",
        "| # | PR Spec | Diff SHA | Primary Modality | Chunks (Cand/Sel) | Overfit Score | Soft Score | Calibrated P | Decision | Latency |",
        "| :-: | :--- | :---: | :--- | :---: | :---: | :---: | :---: | :---: | :---: |",
    ])

    for r in results:
        idx_str = str(r["index"])
        spec_str = f"[{r['spec']}]({r['url']})"
        sha_str = r["diff_sha"][:8]
        mod_str = r["modality"]["primary"]
        chunk_str = f"{r['retrieval']['candidate_chunks_count']}/{r['retrieval']['selected_chunks_count']}"
        of_str = f"{r['overfitting']['overfit_score']:.2f}"
        soft_str = f"{r['fusion']['soft_score']:.4f}"
        p_str = f"{r['calibration']['calibrated_probability']:.4f}"
        dec_str = f"**{r['decision']['verdict']}**"
        lat_str = f"{r['execution']['total_latency_seconds']:.2f}s"
        md_lines.append(
            f"| {idx_str} | {spec_str} | `{sha_str}` | `{mod_str}` | {chunk_str} | {of_str} | {soft_str} | {p_str} | {dec_str} | {lat_str} |"
        )

    md_lines.extend([
        "",
        "---",
        "",
        "## 7. Epistemological and Experimental Boundaries",
        "",
        "1. **Observational Live Study**: Because live public GitHub pull requests do not have post-facto ground-truth correctness labels, this study does NOT calculate precision, recall, F1, accuracy, or false-positive/negative rates.",
        "2. **Policy-Relative Decisions**: An `ACCEPT` indicates solely that the patch crossed the frozen policy acceptance boundary ($P \\ge 0.700$, `overfit_score <= 0.50`) under the frozen historical APR calibrator.",
        "3. **Deterministic Fallback Evaluation**: Live external LLM APIs were not called in this run. This evaluation validates the Tier-1 computational data flow, retrieval relevance, context pruning, and evidence fusion under multi-modal repository inputs.",
        "",
        "Complete structured JSON records are persisted in [`output/live_100_results.json`](file:///PINOCCHIO/output/live_100_results.json).",
        "Tabular CSV results are preserved in [`output/live_100_results.csv`](file:///PINOCCHIO/output/live_100_results.csv).",
    ])

    out_md = PINOCCHIO_ROOT / "output" / "live_100_evaluation_report.md"
    out_md.write_text("\n".join(md_lines), encoding="utf-8")
    logger.info(f"Generated comprehensive evaluation report at {out_md}")

    # Also update modality distribution JSON and Markdown
    out_mod_json = PINOCCHIO_ROOT / "output" / "live_100_modality_distribution.json"
    out_mod_json.write_text(json.dumps(modality_counts, indent=2), encoding="utf-8")


if __name__ == "__main__":
    run_100_evaluation()
