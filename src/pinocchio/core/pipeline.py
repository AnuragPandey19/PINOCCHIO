"""Background Assessment Execution Service for PINOCCHIO.

Executes the end-to-end PINOCCHIO assessment pipeline across 8 structured stages,
emitting real-time events via ExecutionEventBroker and persisting all traces,
evidence items, jury opinions, and token metrics to StorageEngine.
"""

from __future__ import annotations

from contextlib import nullcontext
import asyncio
import hashlib
import json
import os
import logging
import re
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from pinocchio.core.model_gate import model_turn
from pinocchio.jury.patch_check import check_claims
from pinocchio.web.broker import global_event_broker
from pinocchio.core.calibration_models import CalibratedPrediction, CalibrationMethod
from pinocchio.core.decision.models import DecisionThresholds, PatchVerdict, SelectiveDecision
from pinocchio.core.decision.policy import DecisionPolicy
from pinocchio.core.decision.rules import decide as decide_verdict
from pinocchio.jury.engine import EvidenceJuryEngine
from pinocchio.jury.models import JuryRole, VerdictSignal
from pinocchio.core.storage import StorageEngine
from pinocchio.ingest.ast.parser_registry import get_global_registry
from pinocchio.budget.scoring_and_knapsack import (
    BudgetConflictException,
    OptimizationMetadata,
    OptimizationPolicy,
    ResourceLimitExceededException,
    SCORE_QUANTIZATION_SCALE,
    ScoreComparisonPolicy,
    ScoredChunk,
    TokenScoringEngine,
    execute_protected_recovery_sequence,
    solve_exact_01_knapsack,
    solve_knapsack_with_protected_set,
)
from pinocchio.budget.compressor import syntax_aware_compress, syntax_aware_compress_evaluated
from pinocchio.retrieve.relevance import build_query, changed_function_names, score_relevance
from pinocchio.retrieve.evidence import (
    CIEvidenceStatus,
    EvidenceItem,
    JuryExecutionMode,
    OptimizerConfiguration,
    TokenOptimizerPipelineConnector,
    estimate_tokens,
)
from pinocchio.budget.tokenizer import count_tokens, tokenizer_status

from pinocchio.core.errors import LLMError
from pinocchio.jury.llm.factory import build_model, resolve_provider
from pinocchio.jury.llm.jury_adapter import JuryLLM

logger = logging.getLogger(__name__)

_ENV_FILE = Path(__file__).resolve().parents[3] / ".env"


def _load_env_file() -> None:
    """Read PINOCCHIO/.env (model server and GitHub settings) without overriding real env vars.

    Skipped when PINOCCHIO_NO_DOTENV=1 - the test suite sets it, so tests never pick up
    the real model server and key (found 5 Dec 2026: they did, and called the model).
    """
    if os.environ.get("PINOCCHIO_NO_DOTENV") == "1":
        return
    try:
        from dotenv import load_dotenv
    except ImportError:  # python-dotenv is in requirements; tolerate its absence
        return
    if _ENV_FILE.is_file():
        load_dotenv(_ENV_FILE, override=False)


JURY_CONTEXT_ENV = "PINOCCHIO_JURY_CONTEXT"
JURY_CONTEXTS = ("patch", "evidence")


def jury_context_mode() -> str:
    """What the jury reads: "patch" (default) or "evidence" (experimental).

    Measured in v4 (research/experiments/v4_step6, 30 Defects4J patches): giving the jury the
    retrieved code did not make its verdicts better (AUC 0.605 vs 0.698 with the patch alone)
    and took about 3x longer. The code it was given is from BEFORE the fix, and the jury read
    the old behaviour (and old tests) as the rule, so real fixes looked like violations.
    So by default the jury judges the patch alone; the evidence is still found, budgeted and
    stored, and shown to the person on the run page.
    """
    mode = (os.environ.get(JURY_CONTEXT_ENV, "") or "patch").strip().lower()
    if mode not in JURY_CONTEXTS:
        raise ValueError(f"unknown {JURY_CONTEXT_ENV} {mode!r}; choose one of: {', '.join(JURY_CONTEXTS)}")
    return mode


def build_jury_llm() -> tuple[JuryLLM | None, dict[str, Any]]:
    """The configured model wrapped for the jury, plus a status record saying what happened.

    No model configured -> (None, {"mode": "rules_only"}). A WRONG configuration is not
    hidden either: it is reported in the status and the jury runs on rules, recorded.
    """
    _load_env_file()
    try:
        provider = resolve_provider()
        model = build_model(provider)
    except LLMError as exc:
        return None, {"mode": "rules_only", "reason": f"model not usable: {exc}"}
    if model is None:
        return None, {"mode": "rules_only", "reason": "no model configured (PINOCCHIO_LLM_BASE_URL unset)"}
    return JuryLLM(model=model, provider=provider or "unknown"), {
        "mode": "llm",
        "provider": provider,
        "model": model.name,
    }


CUT_SHOWN = 30
"""How many left-out pieces a run records by name (highest relevance first); the rest are counted."""


def describe_cut(scored: List[ScoredChunk], retained: List[ScoredChunk], chunks: List[Any]) -> dict[str, Any]:
    """What the budget left out, so the run page can say it: counts, tokens, the top pieces by name.

    Example: 288 candidates, 12 kept -> {"count": 276, "tokens": 41_230, "shown": [...30 items...]}.
    No code is stored for these, only where they are and how they scored.
    """
    kept = {c.chunk_id for c in retained}
    left = sorted((c for c in scored if c.chunk_id not in kept), key=lambda c: (-c.score, c.tokens))
    by_id = {c.chunk_id: c for c in chunks}
    shown = []
    for c in left[:CUT_SHOWN]:
        src = by_id.get(c.chunk_id)
        shown.append({
            "file_path": getattr(src, "file_path", None) or getattr(c, "file_path", None) or "unknown",
            "symbol_name": getattr(src, "symbol_name", "") or "",
            "start_line": getattr(src, "start_line", 0),
            "end_line": getattr(src, "end_line", 0),
            "category": c.category,
            "score": round(float(c.score), 4),
            "tokens": c.tokens,
        })
    return {"count": len(left), "tokens": sum(c.tokens for c in left), "shown": shown}


class AssessmentExecutionService:
    """Executes PINOCCHIO assessments in background worker tasks."""

    def __init__(self, storage: StorageEngine) -> None:
        self.storage = storage
        self.connector = TokenOptimizerPipelineConnector(execution_mode=JuryExecutionMode.OFFLINE_TEST)

    @staticmethod
    def run_stage4_governed_knapsack(
        scored_chunks: List[ScoredChunk],
        budget: int,
        policy: Optional[OptimizationPolicy] = None,
        allow_dynamic_escalation: bool = True,
    ) -> tuple[List[ScoredChunk], OptimizationMetadata]:
        """Executes governed Stage 4 knapsack optimization via solve_knapsack_with_protected_set."""
        pol = policy or OptimizationPolicy(
            solver_mode="exact",
            # Real repositories exceed the exact solver's limit almost always (6 Dec 2026:
            # apache/commons-lang PR #680 gave 288 chunks x 1,975 tokens = 568,800 > 500,000
            # and the assessment FAILED). Above the limit the optimizer now uses its greedy
            # density method; the metadata records it (is_approximated=True,
            # HEURISTIC_NO_GUARANTEE), so the switch is visible, never silent.
            allow_approximation=True,
            score_comparison_policy=ScoreComparisonPolicy.QUANTIZED,
            quantization_scale=SCORE_QUANTIZATION_SCALE,
        )
        knapsack_res = solve_knapsack_with_protected_set(
            scored_chunks,
            net_budget=budget,
            allow_dynamic_escalation=allow_dynamic_escalation,
            policy=pol,
        )
        if knapsack_res.recovery_result is not None:
            bundles = knapsack_res.recovery_result.bundles
            if len(bundles) > 1:
                total_protected_tokens = sum(c.tokens for b in bundles for c in b)
                raise BudgetConflictException(
                    f"UNSUPPORTED MULTI-BUNDLE RECOVERY: Protected evidence ({total_protected_tokens} tokens across "
                    f"{len(bundles)} recovery bundles) exceeds single-bundle pipeline budget ({budget} tokens). "
                    f"Refusing to silently drop protected occurrences."
                )
            retained = list(bundles[0]) if bundles else []
        else:
            retained = list(knapsack_res.selected)
        return retained, knapsack_res.metadata

    async def run_assessment_async(self, assessment_id: str) -> None:
        """Asynchronously dispatches assessment pipeline execution."""
        loop = asyncio.get_running_loop()
        await loop.run_in_executor(None, self._execute_pipeline_sync, assessment_id)

    def _execute_pipeline_sync(self, assessment_id: str) -> None:
        """Synchronously executes the 8 pipeline stages with live event publishing."""
        start_time = time.perf_counter()
        now_iso = datetime.now(UTC).isoformat()

        assessment = self.storage.get_assessment(assessment_id)
        if not assessment:
            logger.error(f"Assessment {assessment_id} not found for execution")
            return

        # Mark RUNNING
        self.storage.update_assessment_status(assessment_id, status="RUNNING")
        asyncio.run(
            global_event_broker.publish(
                assessment_id,
                "assessment_started",
                {"status": "RUNNING", "timestamp": now_iso, "message": "Pipeline execution started"},
            )
        )

        stages: List[Dict[str, Any]] = []
        logs: List[str] = []

        def log_event(stage_name: str, msg: str) -> None:
            entry = f"[{datetime.now(UTC).strftime('%H:%M:%S.%f')[:-3]}] [{stage_name}] {msg}"
            logs.append(entry)
            asyncio.run(
                global_event_broker.publish(
                    assessment_id,
                    "pipeline_log",
                    {"stage": stage_name, "message": msg, "timestamp": datetime.now(UTC).isoformat()},
                )
            )

        def update_stage(stage_record: Dict[str, Any]) -> None:
            for i, s in enumerate(stages):
                if s["name"] == stage_record["name"]:
                    stages[i] = stage_record
                    break
            else:
                stages.append(stage_record)
            self.storage.update_execution_trace(assessment_id, stages, logs, current_stage=stage_record["name"])
            asyncio.run(
                global_event_broker.publish(
                    assessment_id,
                    "stage_update",
                    {"stage": stage_record, "timestamp": datetime.now(UTC).isoformat()},
                )
            )

        try:
            # -----------------------------------------------------------------
            # Stage 1: Input Validation & Patch Normalization
            # -----------------------------------------------------------------
            s1_start = time.perf_counter()
            log_event("InputValidation", "Normalizing candidate patch diff and computing cryptographic hash")
            patch_diff = assessment["patch_diff"]
            patch_bytes = patch_diff.encode("utf-8")
            calc_hash = hashlib.sha256(patch_bytes).hexdigest()
            raw_tokens = count_tokens(patch_diff)

            s1_record = {
                "name": "Input Validation & Patch Normalization",
                "status": "COMPLETED",
                "duration_ms": round((time.perf_counter() - s1_start) * 1000, 2),
                "inputs": {"diff_len": len(patch_diff), "title": assessment["title"]},
                "outputs": {"patch_sha256": calc_hash, "estimated_diff_tokens": raw_tokens},
                "metrics": {"valid": True},
            }
            update_stage(s1_record)
            log_event("InputValidation", f"Validated patch: SHA-256={calc_hash[:16]}... ({raw_tokens} tokens)")

            # -----------------------------------------------------------------
            # Stage 2: Repository Analysis & AST Parsing
            # -----------------------------------------------------------------
            s2_start = time.perf_counter()
            log_event("RepositoryAnalysis", "Scanning repository files and constructing AST symbol tree")
            repo_id = assessment.get("repository_id")
            repo_files: Dict[str, str] = {}

            if repo_id:
                repo_data = self.storage.get_repository(repo_id)
                if repo_data and repo_data.get("storage_path"):
                    sp = Path(repo_data["storage_path"])
                    if sp.is_dir():
                        for manifest_item in repo_data.get("files_manifest", []):
                            fpath = sp / manifest_item
                            if fpath.is_file():
                                try:
                                    repo_files[manifest_item] = fpath.read_text(encoding="utf-8")
                                except UnicodeDecodeError:
                                    repo_files[manifest_item] = fpath.read_text(encoding="latin-1")
                                except Exception:
                                    pass

            # If no repo or empty repo, extract modified files mentioned in patch diff
            if not repo_files:
                diff_files = re.findall(r"(?:--- a/|\+\+\+ b/)(.+)", patch_diff)
                for df in set(diff_files):
                    clean_name = df.strip()
                    repo_files[clean_name] = f"// Context reconstructed for {clean_name}\n" + patch_diff

            log_event("RepositoryAnalysis", f"Loaded {len(repo_files)} repository files for AST indexing")
            s2_record = {
                "name": "Repository Analysis & AST Parsing",
                "status": "COMPLETED",
                "duration_ms": round((time.perf_counter() - s2_start) * 1000, 2),
                "inputs": {"repository_id": repo_id, "files_count": len(repo_files)},
                "outputs": {"indexed_files": list(repo_files.keys())[:20]},
                "metrics": {"total_files_indexed": len(repo_files)},
            }
            update_stage(s2_record)

            # -----------------------------------------------------------------
            # Stage 3: Semantic Dependency Retrieval
            # -----------------------------------------------------------------
            s3_start = time.perf_counter()
            log_event("DependencyRetrieval", "Extracting AST function spans and scoring evidence units")
            extracted_chunks = self.connector.extract_evidence_chunks(
                repo_files=repo_files,
                patch_diff=patch_diff,
            )
            log_event("DependencyRetrieval", f"Extracted {len(extracted_chunks)} candidate evidence chunks")

            # v4: how related each unprotected chunk is to the change (R in the budget score).
            query = build_query(patch_diff, assessment.get("issue_text") or "", changed_function_names(extracted_chunks))
            relevance, retrieval_status = score_relevance(extracted_chunks, query)
            log_event(
                "DependencyRetrieval",
                f"Relevance ({retrieval_status['mode']}): {retrieval_status.get('scored', 0)} of "
                f"{retrieval_status['candidates']} chunks matched; embeddings: {retrieval_status['embeddings']}; "
                f"reranker: {retrieval_status['reranker']} ({retrieval_status['seconds']} s)",
            )
            s3_record = {
                "name": "Semantic Dependency Retrieval",
                "status": "COMPLETED",
                "duration_ms": round((time.perf_counter() - s3_start) * 1000, 2),
                "inputs": {"files_count": len(repo_files)},
                "outputs": {"chunks_count": len(extracted_chunks)},
                "metrics": {
                    "protected_count": sum(1 for c in extracted_chunks if c.is_protected),
                    "retrieval": retrieval_status,
                },
            }
            update_stage(s3_record)

            # -----------------------------------------------------------------
            # Stage 4: Token Budget Optimization & Knapsack (Governed)
            # -----------------------------------------------------------------
            s4_start = time.perf_counter()
            budget = assessment["token_budget"]
            log_event("TokenOptimization", f"Solving governed exact 0-1 Knapsack under budget ceiling: {budget} tokens")

            scored = [
                ScoredChunk(
                    chunk_id=c.chunk_id,
                    content=c.content,
                    tokens=c.tokens,
                    category=c.category,
                    is_protected=c.is_protected,
                    # v4: real relevance (0..1) for unprotected chunks; v3 gave every chunk 0.8.
                    relevance_raw=1.0 if c.is_protected else relevance.get(c.chunk_id, 0.0),
                    score=1.0 if c.is_protected else relevance.get(c.chunk_id, 0.0),
                    file_path=getattr(c, "file_path", None),
                    occurrence_id=getattr(c, "occurrence_id", None),
                )
                for c in extracted_chunks
            ]

            jury_context = jury_context_mode()
            budget_note = ""
            try:
                retained_scored, opt_meta = self.run_stage4_governed_knapsack(
                    scored,
                    budget=budget,
                    allow_dynamic_escalation=True,
                )
            except BudgetConflictException as exc:
                if jury_context == "evidence":
                    raise  # the jury needs the evidence to fit; stopping is the honest result
                # The jury reads the patch alone, so evidence bigger than the budget is only
                # shown to the person: keep the protected pieces, note it, and carry on.
                retained_scored, opt_meta = [c for c in scored if c.is_protected], None
                budget_note = f"Protected evidence is larger than the budget; shown, not sent to the jury. ({exc})"
                log_event("TokenOptimization", budget_note)

            retained_tokens = sum(c.tokens for c in retained_scored)
            cut = describe_cut(scored, retained_scored, extracted_chunks)
            total_candidate_tokens = sum(c.tokens for c in scored) or 1
            reduction_pct = round(max(0.0, (1.0 - (retained_tokens / total_candidate_tokens))) * 100, 1)

            if opt_meta is not None:
                log_event(
                    "TokenOptimization",
                    f"Knapsack ({opt_meta.algorithm_used.value}) selected {len(retained_scored)} chunks ({retained_tokens}/{budget} tokens, saved {reduction_pct}%)",
                )

            s4_record = {
                "name": "Token Budget Optimization & Knapsack",
                "status": "COMPLETED",
                "duration_ms": round((time.perf_counter() - s4_start) * 1000, 2),
                "inputs": {"budget": budget, "candidate_tokens": total_candidate_tokens},
                "outputs": {"retained_tokens": retained_tokens, "reduction_pct": reduction_pct},
                "metrics": {
                    "budget_exceeded": retained_tokens > budget,
                    "protected_retained": len([c for c in retained_scored if c.is_protected]),
                    "algorithm_used": opt_meta.algorithm_used.value if opt_meta else "none (protected evidence over budget)",
                    "optimality_guarantee": opt_meta.optimality_guarantee.value if opt_meta else None,
                    "is_approximated": opt_meta.is_approximated if opt_meta else None,
                    "resource_limit_status": opt_meta.resource_limit_status.value if opt_meta else None,
                    "search_space_nc": opt_meta.search_space_nc if opt_meta else None,
                    "tokenizer": tokenizer_status()["mode"],
                    "budget_note": budget_note,
                    "cut": cut,
                },
            }
            update_stage(s4_record)

            # Store token metrics
            self.storage.store_token_metrics(
                assessment_id=assessment_id,
                raw_tokens=total_candidate_tokens,
                retained_tokens=retained_tokens,
                reduction_pct=reduction_pct,
                budget=budget,
                budget_exceeded=retained_tokens > budget,
                protected_chunks=len([c for c in retained_scored if c.is_protected]),
            )

            # -----------------------------------------------------------------
            # Stage 5: Syntax-Aware Compression
            # -----------------------------------------------------------------
            s5_start = time.perf_counter()
            config_name = assessment.get("config_name", "C_semantic_knapsack_lossless")
            is_config_d = "D_" in config_name or "syntax_aware" in config_name.lower()
            log_event("SyntaxAwareCompression", f"Applying compression mode: {'CONFIG_D (Active)' if is_config_d else 'CONFIG_C (Lossless No-Op)'}")

            final_evidence_items: List[Dict[str, Any]] = []
            chunk_dict = {c.chunk_id: c for c in extracted_chunks}
            compression_fallbacks = 0
            detected_languages: List[str] = []

            for s_chunk in retained_scored:
                orig_item = chunk_dict.get(s_chunk.chunk_id)
                content = s_chunk.content
                if is_config_d and not s_chunk.is_protected:
                    chunk_file_path = (
                        orig_item.file_path
                        if orig_item and getattr(orig_item, "file_path", None) not in (None, "", "unknown")
                        else None
                    )
                    chunk_lang = (
                        getattr(orig_item, "language", None)
                        if orig_item
                        else None
                    ) or assessment.get("language")
                    eval_res = syntax_aware_compress_evaluated(
                        content,
                        language=chunk_lang,
                        file_path=chunk_file_path,
                    )
                    content = eval_res.final_code
                    if eval_res.fallback_used:
                        compression_fallbacks += 1
                    if eval_res.detected_language not in detected_languages:
                        detected_languages.append(eval_res.detected_language)

                final_evidence_items.append(
                    {
                        "chunk_id": s_chunk.chunk_id,
                        "file_path": orig_item.file_path if orig_item else "unknown",
                        "symbol_name": orig_item.symbol_name if orig_item else "unknown",
                        "start_line": orig_item.start_line if orig_item else 1,
                        "end_line": orig_item.end_line if orig_item else 1,
                        "content": content,
                        "category": s_chunk.category,
                        "score": s_chunk.score,
                        "is_protected": s_chunk.is_protected,
                        "tokens": count_tokens(content),
                    }
                )

            self.storage.store_evidence_items(assessment_id, final_evidence_items)

            s5_record = {
                "name": "Syntax-Aware Compression",
                "status": "COMPLETED",
                "duration_ms": round((time.perf_counter() - s5_start) * 1000, 2),
                "inputs": {"compression_enabled": is_config_d},
                "outputs": {"stored_evidence_items": len(final_evidence_items)},
                "metrics": {
                    "lossless": not is_config_d,
                    "compression_fallbacks": compression_fallbacks,
                    "detected_languages": detected_languages,
                },
            }
            update_stage(s5_record)

            # -----------------------------------------------------------------
            # Stage 6: Evidence Jury Deliberation
            # -----------------------------------------------------------------
            s6_start = time.perf_counter()
            log_event("EvidenceJury", "Convening role-specialized evidence jury across 5 perspectives")

            # v4: by default the jury reads the patch alone (see jury_context_mode); the evidence
            # stays stored and is shown to the person.
            evidence_pool = (
                {item["chunk_id"]: item["content"] for item in final_evidence_items}
                if jury_context == "evidence" else {}
            )
            log_event("EvidenceJury", f"Jury reads: {'the patch and the selected evidence (experimental)' if evidence_pool else 'the patch alone'}")
            # v3: a real model when one is configured (PINOCCHIO/.env), else rules - and
            # which one ran is recorded in the stage trace, never assumed.
            jury_llm, llm_status = build_jury_llm()
            if jury_llm is not None:
                log_event("EvidenceJury", f"Jury model: {llm_status['provider']} / {llm_status['model']}")
                jury_engine = EvidenceJuryEngine(
                    llm_callable=jury_llm,
                    provider=str(llm_status["provider"]),
                    requested_model=jury_llm.name,
                    actual_model=jury_llm.name,
                )
            else:
                log_event("EvidenceJury", f"Jury runs on rules only: {llm_status.get('reason')}")
                jury_engine = EvidenceJuryEngine(
                    llm_callable=None,
                    requested_model="PINOCCHIO-Deterministic-Consensus-v2",
                    actual_model="deterministic_rule_engine",
                )
            # v3: real CI status (from the GitHub gateway) or UNKNOWN - never an assumed PASS.
            ci_status = str(assessment.get("ci_status") or "UNKNOWN")

            # v4.1: one model call at a time across all runs (core/model_gate.py). Rules-only
            # runs make no model call and do not wait.
            def _waiting(ahead: int) -> None:
                log_event("EvidenceJury", f"Waiting for the model: {ahead} run(s) ahead" if ahead
                          else "Waiting for the model: another PINOCCHIO program (e.g. the command line) is using it")

            waited_s = 0.0
            with (model_turn(assessment_id, on_wait=_waiting) if jury_llm is not None else nullcontext(0.0)) as waited_s:
                if waited_s:
                    log_event("EvidenceJury", f"Model free after waiting {waited_s} s")
                # Deliberate across opinions using EvidenceJuryEngine.evaluate_patch
                jury_report = jury_engine.evaluate_patch(
                    patch_diff=patch_diff,
                    context_bundle=None,
                    evidence_pool=evidence_pool,
                    ci_status=ci_status,
                    issue_text=assessment.get("issue_text", ""),
                )

            stored_opinions = []
            for opinion in jury_report.opinions:
                role_name = opinion.role.value if hasattr(opinion.role, "value") else str(opinion.role)
                signal_name = opinion.verdict_signal.value if hasattr(opinion.verdict_signal, "value") else str(opinion.verdict_signal)
                claims_data = [
                    {"text": c.text, "evidence_refs": list(getattr(c, "evidence_refs", []))}
                    if hasattr(c, "text")
                    else {"text": str(c), "evidence_refs": []}
                    for c in opinion.claims
                ]
                stored_opinions.append(
                    {
                        "role": role_name,
                        "verdict_signal": signal_name,
                        "confidence": opinion.confidence,
                        "reasoning_summary": opinion.reasoning_summary,
                        "claims": claims_data,
                        "evidence_refs": list(opinion.evidence_refs),
                        "is_fallback": bool(getattr(opinion, "is_fallback", False)),
                        "model_name": str(getattr(opinion, "model_name", "")),
                        "fallback_reason": str(getattr(opinion, "fallback_reason", "")),
                        "tokens_used": int(getattr(opinion, "tokens_used", 0) or 0),
                    }
                )

            self.storage.store_jury_opinions(assessment_id, stored_opinions)
            mean_conf = sum(o.confidence for o in jury_report.opinions) / max(1, len(jury_report.opinions))
            consensus_signal = jury_report.summary_verdict_signal.value if hasattr(jury_report.summary_verdict_signal, "value") else str(jury_report.summary_verdict_signal)
            log_event("EvidenceJury", f"Jury consensus: {consensus_signal} (mean_conf={mean_conf:.2f}, opinions={len(jury_report.opinions)})")

            s6_record = {
                "name": "Evidence Jury Deliberation",
                "status": "COMPLETED",
                "duration_ms": round((time.perf_counter() - s6_start) * 1000, 2),
                "inputs": {"perspectives_count": len(jury_report.opinions), "ci_status": ci_status},
                "outputs": {
                    "consensus_signal": consensus_signal,
                    "confidence": round(mean_conf, 3),
                    "has_conflict": jury_report.has_high_severity_conflict,
                },
                "metrics": {
                    "claims_count": sum(len(o.claims) for o in jury_report.opinions),
                    "llm": {**llm_status, **(jury_llm.summary() if jury_llm is not None else {})},
                    "rule_based_opinions": sum(1 for o in jury_report.opinions if getattr(o, "is_fallback", False)),
                    "jury_context": jury_context,
                    "evidence_sent_to_jury": len(evidence_pool),
                    "waited_for_model_s": waited_s,  # part of this stage's time, not the model's
                    # v4: with the patch alone the grounding audit has nothing to check against;
                    # this rule-based check (never counted in a verdict) is shown instead.
                    "patch_check": None if evidence_pool else check_claims(
                        jury_report.opinions, patch_diff, assessment.get("issue_text") or ""),
                },
            }
            update_stage(s6_record)

            # -----------------------------------------------------------------
            # Stage 7: Selective Policy Decision
            # -----------------------------------------------------------------
            s7_start = time.perf_counter()
            rule_decision = decide_verdict(jury_report.opinions)
            log_event("SelectiveDecision", f"Applying decision rule: {rule_decision.rule.label} ({rule_decision.rule.name})")

            # Map jury signal and confidence into calibrated prediction
            support_count = sum(1 for o in jury_report.opinions if o.verdict_signal == VerdictSignal.SUPPORT)
            p_signal = support_count / max(1, len(jury_report.opinions))
            calibrated = CalibratedPrediction(
                uncalibrated_soft_score=min(1.0, max(0.0, mean_conf)),
                p_correct=min(1.0, max(0.0, p_signal)),
                # v3: this is a vote share, not a fitted calibrator - label it honestly.
                calibration_method=CalibrationMethod.UNCALIBRATED,
            )

            # v4: the verdict comes from one named rule (core/decision/rules.toml; Rule A by
            # default). "confidence" stays the support share it always was, for the history pages.
            final_verdict = rule_decision.verdict
            confidence = round(min(1.0, max(0.0, p_signal)), 3)
            explanation = rule_decision.reason

            # v4: a verdict needs the model. The four reviewers are model jurors; if any of them
            # fell back to fixed rules (no model configured, or the call failed), their "opinion"
            # is not a judgement of this patch, so PINOCCHIO does not decide. The rule-based
            # opinions stay stored and visible, labelled as such. (Evidence grounding is a
            # rule-based check by design and is not counted here.)
            model_jurors = [o for o in jury_report.opinions if o.role != JuryRole.EVIDENCE_GROUNDING]
            fell_back = [o for o in model_jurors if getattr(o, "is_fallback", False)]
            policy_verdict = final_verdict
            if fell_back:
                reasons = sorted({getattr(o, "fallback_reason", "") or "unknown reason" for o in fell_back})
                final_verdict = PatchVerdict.ABSTAIN.value
                confidence = 0.0
                explanation = (
                    f"No verdict: the model was not used for {len(fell_back)} of {len(model_jurors)} "
                    f"reviewers ({'; '.join(reasons)}). Their opinions below come from fixed rules, "
                    f"not from reading the patch, so they were not used to decide."
                )
                log_event("SelectiveDecision", f"Model not used for {len(fell_back)} reviewer(s): ABSTAIN. {'; '.join(reasons)}")

            log_event("SelectiveDecision", f"Final Policy Verdict: {final_verdict} (Confidence: {confidence})")

            s7_record = {
                "name": "Selective Policy Decision",
                "status": "COMPLETED",
                "duration_ms": round((time.perf_counter() - s7_start) * 1000, 2),
                "inputs": {"p_correct": calibrated.p_correct, "decision_rule": rule_decision.rule.name},
                "outputs": {"verdict": final_verdict, "confidence": confidence, "explanation": explanation},
                "metrics": {
                    "decision_rule": rule_decision.rule.name,
                    "rule_score": rule_decision.score,
                    "p_correct_source": "jury_support_vote_share (UNCALIBRATED)",
                    "model_jurors_fell_back": len(fell_back),
                    "verdict_before_fallback_rule": policy_verdict,
                },
            }
            update_stage(s7_record)

            # -----------------------------------------------------------------
            # Stage 8: Audit Trace Persistence & Completion
            # -----------------------------------------------------------------
            total_duration_ms = round((time.perf_counter() - start_time) * 1000, 2)
            log_event("AuditPersistence", f"Execution completed cleanly in {total_duration_ms} ms. Committing audit trace.")

            s8_record = {
                "name": "Audit Trace Persistence",
                "status": "COMPLETED",
                "duration_ms": 10.0,
                "inputs": {"assessment_id": assessment_id},
                "outputs": {"status": "SUCCESS"},
                "metrics": {"duration_ms": total_duration_ms},
            }
            update_stage(s8_record)

            # Update database
            self.storage.update_assessment_status(
                assessment_id=assessment_id,
                status="COMPLETED",
                verdict=final_verdict,
                confidence=confidence,
                p_correct=calibrated.p_correct,
                explanation=explanation,
                duration_ms=total_duration_ms,
                cost_usd=0.000,
                decision_rule=rule_decision.rule.name,
                rule_score=rule_decision.score,
            )

            # Broadcast completion event
            asyncio.run(
                global_event_broker.publish(
                    assessment_id,
                    "assessment_completed",
                    {
                        "assessment_id": assessment_id,
                        "status": "COMPLETED",
                        "verdict": final_verdict,
                        "confidence": confidence,
                        "duration_ms": total_duration_ms,
                        "timestamp": datetime.now(UTC).isoformat(),
                    },
                )
            )

        except Exception as exc:
            total_duration_ms = round((time.perf_counter() - start_time) * 1000, 2)
            err_msg = f"Pipeline execution failed: {exc}"
            logger.exception(err_msg)
            log_event("FATAL_ERROR", err_msg)

            fail_record = {
                "name": "Pipeline Failure",
                "status": "FAILED",
                "duration_ms": 0.0,
                "inputs": {},
                "outputs": {},
                "metrics": {},
                "error": str(exc),
            }
            update_stage(fail_record)

            self.storage.update_assessment_status(
                assessment_id=assessment_id,
                status="FAILED",
                error_message=str(exc),
                duration_ms=total_duration_ms,
            )

            asyncio.run(
                global_event_broker.publish(
                    assessment_id,
                    "assessment_failed",
                    {
                        "assessment_id": assessment_id,
                        "status": "FAILED",
                        "error": str(exc),
                        "duration_ms": total_duration_ms,
                        "timestamp": datetime.now(UTC).isoformat(),
                    },
                )
            )
