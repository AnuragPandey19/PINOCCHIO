"""PINOCCHIO Steps 1–3 Preparation Pipeline.

Orchestrates:
1. GitHub Ingestion & Patch Widener
2. Selective Retriever (BM25 + Dense FAISS + RRF)
3. Context / Pruning Layer (Relevance, Protection, Token Budget)
-> Produces the final context.md file.
"""

from __future__ import annotations

import hashlib
import logging
from pathlib import Path
from typing import Any

from pinocchio_research.analysis.overfitting import detect_overfitting_signals
from pinocchio.core.runtime_status import LLMRuntimeStatus
from pinocchio_research.context.bundle import ContextBundle
from pinocchio_research.context.markdown_writer import write_context_markdown
from pinocchio_research.context.okf_writer import write_okf_knowledge
from pinocchio_research.ingestion.input_normalizer import normalize_inputs
from pinocchio.ingest.pr_models import IngestedPR
from pinocchio_research.pruning.pruner import ContextPruner
from pinocchio.retrieve.chunker import CodeAwareChunker
from pinocchio.retrieve.selective import SelectiveRetriever
from pinocchio.ingest.widen.llm_understanding import understand_patch
from pinocchio.ingest.widen.patch_widener import widen_patch

logger = logging.getLogger(__name__)


def prepare_context(
    repo: str | None = None,
    pr_number: int | None = None,
    patch: str | Path | None = None,
    repo_path: str | Path | None = None,
    bug_report: str | Path | None = None,
    tests: str | Path | None = None,
    ci: str | Path | None = None,
    history: str | Path | None = None,
    token_budget: int = 8000,
    github_token: str | None = None,
    llm_callable: Any | None = None,
    enable_llm_pruning: bool = False,
    output_path: Path | str = "context.md",
    ingested_pr_override: IngestedPR | None = None,
    local_repo_files: dict[str, str] | None = None,
    llm_api_key: str | None = None,
    llm_model: str | None = None,
    llm_base_url: str | None = None,
    okf_dir: Path | str | None = None,
) -> ContextBundle:
    """Run Steps 1–3 of the PINOCCHIO verification pipeline.

    Supports Automatic GitHub PR mode, Manual mode, and Hybrid overrides.
    Produces an optimized context bundle, writes context.md, and optionally exports OKF format.
    """
    repo_desc = f"{repo} PR #{pr_number}" if repo and pr_number else f"manual patch ({patch})"
    logger.info(f"Starting PINOCCHIO context preparation for {repo_desc}")

    runtime_status = LLMRuntimeStatus(
        llm_pruning_enabled=enable_llm_pruning,
        embedding_model="BAAI/bge-small-en-v1.5",
        reranker_model="cross-encoder/ms-marco-MiniLM-L-6-v2",
        prompt_version="v1.3",
    )

    client = None
    if llm_callable is None:
        try:
            from pinocchio.core.llm_client import LLMClient

            client = LLMClient(api_key=llm_api_key, model=llm_model, base_url=llm_base_url)
            if client.is_available:
                llm_callable = client.complete
                runtime_status.enabled = True
                runtime_status.provider = client.provider_name
                runtime_status.requested_model = client.model
                runtime_status.actual_model = client.last_actual_model
        except Exception as exc:
            runtime_status.fallback_used = True
            runtime_status.last_error = str(exc)
    else:
        runtime_status.enabled = True
        runtime_status.provider = "CustomCallable"

    # =========================================================================
    # Step 1: Ingestion & Patch Widener (GitHub / Manual / Hybrid)
    # =========================================================================
    if ingested_pr_override is not None:
        ingested_pr = ingested_pr_override
    else:
        ingested_pr = normalize_inputs(
            repo=repo,
            pr_number=pr_number,
            patch_path=patch,
            repo_path=repo_path,
            bug_report_path=bug_report,
            tests_path=tests,
            ci_path=ci,
            history_path=history,
            github_token=github_token,
        )

    logger.info(
        f"Normalized Input [Mode: {ingested_pr.metadata.input_mode}]: {ingested_pr.metadata.title}"
    )

    # 1.1 Patch Widener
    widened_result = widen_patch(ingested_pr)
    logger.info(
        f"Step 1 Widener: {len(widened_result.all_changed_symbols)} changed symbol(s), "
        f"{len(widened_result.all_callees)} callee(s), {len(widened_result.all_callers)} caller(s)"
    )

    # 1.2 LLM Patch Understanding (with deterministic fallback)
    understanding = understand_patch(
        bug_description=ingested_pr.metadata.issue_text,
        pr_title=ingested_pr.metadata.title,
        pr_description=ingested_pr.metadata.body,
        patch_diff=ingested_pr.unified_diff,
        widened_result=widened_result,
        llm_callable=llm_callable,
        runtime_status=runtime_status,
        llm_client=client,
    )
    logger.info(f"Step 1 Understanding: {understanding.patch_summary}")

    # =========================================================================
    # Step 2: Selective Retrieval (BM25 + Dense FAISS + RRF)
    # =========================================================================
    # Collect available repository file contents
    repo_files: dict[str, str] = {}
    if local_repo_files:
        repo_files.update(local_repo_files)
    elif ingested_pr.metadata.source_repo_path:
        base_dir = Path(ingested_pr.metadata.source_repo_path)
        for rel_path in ingested_pr.repo_tree:
            full_path = base_dir / rel_path
            if full_path.is_file():
                try:
                    repo_files[rel_path] = full_path.read_text(encoding="utf-8")
                except UnicodeDecodeError:
                    repo_files[rel_path] = full_path.read_text(encoding="latin-1")
                except Exception:
                    pass

    for f in ingested_pr.changed_files:
        content = f.head_content or f.base_content or f.patch_diff
        if content and f.filename not in repo_files:
            repo_files[f.filename] = content

    retriever = SelectiveRetriever(
        chunker=CodeAwareChunker(),
        rrf_k=60,
        dense_model_name="BAAI/bge-small-en-v1.5",
    )
    candidate_chunks = retriever.retrieve(
        ingested_pr=ingested_pr,
        widened_result=widened_result,
        understanding=understanding,
        repo_files_content=repo_files,
    )
    logger.info(f"Step 2 Retrieval: Retrieved {len(candidate_chunks)} candidate chunk(s)")

    # =========================================================================
    # Step 3: Context / Pruning Layer
    # =========================================================================
    pruner = ContextPruner(
        max_context_tokens=token_budget,
        enable_llm_pruning=enable_llm_pruning,
    )
    selected_chunks, pruning_report = pruner.prune(
        candidate_chunks=candidate_chunks,
        understanding=understanding,
        llm_callable=llm_callable,
        budget_override=token_budget,
        runtime_status=runtime_status,
    )
    logger.info(
        f"Step 3 Pruning: tokens {pruning_report.tokens_before} -> "
        f"{pruning_report.tokens_after}, chunks {pruning_report.chunks_before} -> "
        f"{pruning_report.chunks_after} under budget {token_budget}"
    )

    # =========================================================================
    # Overfitting Signal Detection & Evidence Synthesis
    # =========================================================================
    test_files_content = {
        path: content for path, content in repo_files.items() if "test" in path.lower()
    }
    overfitting_report = detect_overfitting_signals(
        patch_diff=ingested_pr.unified_diff,
        test_files_content=test_files_content,
        understanding=understanding,
    )
    logger.info(
        f"Overfitting Analysis: score={overfitting_report.overfitting_score:.2f}, "
        f"suspicious={overfitting_report.is_suspicious}, signals={len(overfitting_report.signals)}"
    )

    # =========================================================================
    # Final Output: Optimized Context Bundle & context.md
    # =========================================================================
    patch_hash = (
        hashlib.sha256(ingested_pr.unified_diff.encode("utf-8")).hexdigest()[:16]
        if ingested_pr.unified_diff
        else "unknown"
    )
    runtime_status.patch_hash = patch_hash

    bundle = ContextBundle.create(
        ingested_pr=ingested_pr,
        widened_result=widened_result,
        understanding=understanding,
        selected_chunks=selected_chunks,
        pruning_report=pruning_report,
        token_budget=token_budget,
        overfitting_report=overfitting_report,
        runtime_status=runtime_status,
        patch_hash=patch_hash,
    )

    out_file = write_context_markdown(bundle, output_path=output_path)
    logger.info(f"Generated official context file at {out_file.resolve()}")

    if okf_dir is not None:
        write_okf_knowledge(bundle, output_dir=okf_dir)
        logger.info(f"Exported OKF knowledge representation to {Path(okf_dir).resolve()}")

    return bundle
