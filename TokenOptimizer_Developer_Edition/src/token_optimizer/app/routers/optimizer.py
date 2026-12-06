"""Core optimization execution router."""

from __future__ import annotations

import time
import uuid
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, HTTPException

from token_optimizer import (
    OptimizationOutcome,
    OptimizationStatus,
    OptimizerConfiguration,
    ScoredChunk,
    TokenOptimizer,
    __version__,
    estimate_tokens,
)
from token_optimizer.app.models import ChunkMetadata, OptimizeRequest, OptimizeResponse
from token_optimizer.app.storage import add_experiment_record

router = APIRouter(prefix="/api/optimizer", tags=["Optimizer"])


@router.post("/run", response_model=OptimizeResponse)
def run_optimization(req: OptimizeRequest) -> OptimizeResponse:
    """Executes real token optimization on provided code files or evidence chunks."""
    if req.token_budget < 0:
        raise HTTPException(
            status_code=400,
            detail="Token budget must be non-negative (>= 0).",
        )

    cfg_name = req.config.upper()
    try:
        config = OptimizerConfiguration[cfg_name]
    except KeyError:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid configuration '{req.config}'. Choose from: CONFIG_A, CONFIG_B, CONFIG_C, CONFIG_D, CONFIG_E.",
        )

    optimizer = TokenOptimizer(default_budget=req.token_budget, default_config=config)
    t0 = time.perf_counter()

    # Case A: User supplied custom ScoredChunks directly
    if req.custom_chunks is not None:
        raw_chunks = [
            ScoredChunk(
                chunk_id=c.get("chunk_id", f"chunk_{idx}"),
                content=c.get("content", ""),
                tokens=max(1, c.get("tokens") or estimate_tokens(c.get("content", ""))),
                category=c.get("category", "caller"),
                is_protected=bool(c.get("is_protected", False)),
                score=float(c.get("score", 1.0)),
            )
            for idx, c in enumerate(req.custom_chunks)
        ]
        outcome: OptimizationOutcome = optimizer.optimize_chunks(
            chunks=raw_chunks,
            token_budget=req.token_budget,
            use_compression=req.use_compression or (config == OptimizerConfiguration.CONFIG_D),
            language=req.language,
        )
        duration_ms = (time.perf_counter() - t0) * 1000

        sel_ids = set(c.chunk_id for c in outcome.selected_chunks)
        orig_tokens = sum(c.tokens for c in raw_chunks)
        ret_tokens = outcome.total_retained_tokens
        savings = orig_tokens - ret_tokens
        comp_pct = (savings / orig_tokens * 100) if orig_tokens > 0 else 0.0

        selected_metas = [
            ChunkMetadata(
                chunk_id=c.chunk_id,
                file_path=req.filename,
                symbol_name=c.chunk_id,
                tokens=c.tokens,
                category=str(c.category),
                is_protected=c.is_protected,
                score=c.score,
                content=c.content,
                compression_info=outcome.compression_details.get(c.chunk_id),
            )
            for c in outcome.selected_chunks
        ]

        excluded_metas = [
            ChunkMetadata(
                chunk_id=c.chunk_id,
                file_path=req.filename,
                symbol_name=c.chunk_id,
                tokens=c.tokens,
                category=str(c.category),
                is_protected=c.is_protected,
                score=c.score,
                content=c.content,
            )
            for c in raw_chunks
            if c.chunk_id not in sel_ids
        ]

        ser_md = "\n\n".join(
            [f"### Evidence Chunk: `{c.chunk_id}`\n```{req.language or 'python'}\n{c.content}\n```" for c in outcome.selected_chunks]
        )

        resp = OptimizeResponse(
            experiment_id=f"exp_{uuid.uuid4().hex[:10]}",
            timestamp=time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime()),
            package_version=__version__,
            status=outcome.status.value,
            is_compliant=outcome.is_compliant,
            requested_budget=req.token_budget,
            effective_budget=outcome.effective_budget or req.token_budget,
            original_tokens=orig_tokens,
            retained_tokens=ret_tokens,
            token_savings=savings,
            compression_pct=round(comp_pct, 2),
            overflow_tokens=outcome.overflow_tokens,
            runtime_ms=round(duration_ms, 2),
            selected_chunks=selected_metas,
            excluded_chunks=excluded_metas,
            serialized_markdown=ser_md,
            recovery_action=outcome.recovery_action,
            message=outcome.message,
        )
        add_experiment_record(resp.model_dump())
        return resp

    # Case B: Multi-file or single-file source optimization
    repo_files: Dict[str, str] = {}
    if req.repo_files is not None:
        repo_files = req.repo_files
    elif req.code is not None:
        repo_files = {req.filename: req.code}
    else:
        raise HTTPException(status_code=400, detail="Either 'code', 'repo_files', or 'custom_chunks' must be provided.")

    pipeline_res = optimizer.optimize_files(
        repo_files=repo_files,
        patch_diff=req.patch_diff,
        token_budget=req.token_budget,
        config=config,
        language=req.language,
    )
    duration_ms = (time.perf_counter() - t0) * 1000

    orig_tok = pipeline_res.input_tokens_raw
    ret_tok = pipeline_res.context_tokens_retained
    savings = orig_tok - ret_tok
    comp_pct = (savings / orig_tok * 100) if orig_tok > 0 else 0.0

    selected_metas = [
        ChunkMetadata(
            chunk_id=c.chunk_id,
            file_path=c.file_path,
            symbol_name=c.symbol_name,
            tokens=c.tokens,
            category=str(c.category),
            is_protected=c.is_protected,
            score=1.0 if c.is_protected else 0.5,
            content=c.content,
        )
        for c in pipeline_res.selected_items
    ]

    excluded_metas = [
        ChunkMetadata(
            chunk_id=c.chunk_id,
            file_path=c.file_path,
            symbol_name=c.symbol_name,
            tokens=c.tokens,
            category=str(c.category),
            is_protected=c.is_protected,
            score=0.5,
            content=c.content,
        )
        for c in pipeline_res.excluded_items
    ]

    status_str = pipeline_res.optimization_status.value if hasattr(pipeline_res.optimization_status, "value") else str(pipeline_res.optimization_status)

    resp = OptimizeResponse(
        experiment_id=f"exp_{uuid.uuid4().hex[:10]}",
        timestamp=time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime()),
        package_version=__version__,
        status=status_str,
        is_compliant=pipeline_res.is_compliant,
        requested_budget=req.token_budget,
        effective_budget=pipeline_res.effective_budget,
        original_tokens=orig_tok,
        retained_tokens=ret_tok,
        token_savings=savings,
        compression_pct=round(comp_pct, 2),
        overflow_tokens=pipeline_res.overflow_tokens,
        runtime_ms=round(duration_ms, 2),
        selected_chunks=selected_metas,
        excluded_chunks=excluded_metas,
        serialized_markdown=pipeline_res.serialized_markdown,
        recovery_action=pipeline_res.recovery_action,
        message="Optimization evaluated successfully.",
    )

    add_experiment_record(resp.model_dump())
    return resp
