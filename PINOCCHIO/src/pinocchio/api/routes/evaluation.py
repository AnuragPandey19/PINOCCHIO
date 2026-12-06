"""Research Benchmarks & Evaluation Lab Routes.

Supports exploring authorized T8 pilot instances, running benchmark experiments,
and computing empirical research metrics without exposing sealed ground truth.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any, Dict, List
from fastapi import APIRouter, Depends, HTTPException, Query, status

from pinocchio.api.models import (
    BenchmarkCohortItem,
    BenchmarkCohortResponse,
    EvaluationResultResponse,
    EvaluationRunRequest,
)
from pinocchio.common.t8_manifest_loader import PilotManifestLoader
from pinocchio.storage.database import StorageEngine
from token_optimizer.integration.pipeline_connector import (
    JuryExecutionMode,
    OptimizerConfiguration,
    PipelineIngestionData,
    TokenOptimizerPipelineConnector,
)

router = APIRouter(prefix="/evaluation", tags=["Evaluation Lab"])


def get_storage() -> StorageEngine:
    return StorageEngine.get_instance()


def get_manifest_loader() -> PilotManifestLoader:
    return PilotManifestLoader()


@router.get("/cohort", response_model=BenchmarkCohortResponse)
def list_benchmark_cohort(loader: PilotManifestLoader = Depends(get_manifest_loader)):
    """Lists authorized pilot instances from t8_pilot_execution_manifest.json."""
    instances = loader.load_manifest(loader.canonical_path)
    items = []
    for inst in instances.values():
        items.append(
            BenchmarkCohortItem(
                instance_id=inst.instance_id,
                defect_cluster_id=inst.defect_cluster_id,
                dataset_source=inst.dataset_source,
                dataset=inst.dataset_source,
                bug_report_ref=inst.bug_report_ref,
                language=inst.language,
                patch_token_count_cl100k=inst.patch_token_count_cl100k,
                canonical_test_commands=list(inst.canonical_test_commands),
            )
        )
    return BenchmarkCohortResponse(
        manifest_id=loader._loaded_manifest_id or "T8_PILOT_EXECUTION_MANIFEST_v2.5",
        total_instances=len(items),
        instances=items,
    )


@router.post("/run", response_model=EvaluationResultResponse)
def run_evaluation_experiment(
    req: EvaluationRunRequest,
    loader: PilotManifestLoader = Depends(get_manifest_loader),
    storage: StorageEngine = Depends(get_storage),
):
    """Executes evaluation experiment on authorized pilot instances."""
    instances = loader.load_manifest(loader.canonical_path)
    target_ids = req.instance_ids or list(instances.keys())[:5]  # Default to first 5 for pilot responsiveness

    for tid in target_ids:
        if tid not in instances:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"SECURITY VIOLATION: Instance '{tid}' is not in authorized pilot allowlist",
            )

    connector = TokenOptimizerPipelineConnector(execution_mode=JuryExecutionMode.OFFLINE_TEST)
    config_enum = (
        OptimizerConfiguration.CONFIG_D
        if "D_" in req.config_name
        else (
            OptimizerConfiguration.CONFIG_B
            if "B_" in req.config_name
            else (OptimizerConfiguration.CONFIG_A if "A_" in req.config_name else OptimizerConfiguration.CONFIG_C)
        )
    )

    runs: List[Dict[str, Any]] = []
    accept_count = 0
    reject_count = 0
    abstain_count = 0
    total_tokens = 0
    total_latency = 0.0

    for tid in target_ids:
        inst = instances[tid]
        start_t = time.perf_counter()

        # Build mock repo file from patch targets
        repo_files = {f"{inst.bug_report_ref}.java": f"// Benchmark target\n" + inst.candidate_patch_diff}
        ingestion = PipelineIngestionData(
            instance_id=inst.instance_id,
            patch_diff=inst.candidate_patch_diff,
            repo_files=repo_files,
            issue_text=f"Fix issue described in {inst.bug_report_ref}",
            token_budget=req.token_budget,
            language=inst.language,
        )

        res = connector.execute_pipeline(ingestion, config=config_enum)
        duration_ms = round((time.perf_counter() - start_t) * 1000, 2)
        total_latency += duration_ms
        total_tokens += res.context_tokens_retained

        verdict = res.verdict or "ABSTAIN"
        if verdict == "ACCEPT":
            accept_count += 1
        elif verdict == "REJECT":
            reject_count += 1
        else:
            abstain_count += 1

        runs.append(
            {
                "instance_id": inst.instance_id,
                "bug_report_ref": inst.bug_report_ref,
                "cluster_id": inst.defect_cluster_id,
                "verdict": verdict,
                "confidence": res.confidence,
                "retained_tokens": res.context_tokens_retained,
                "duration_ms": duration_ms,
            }
        )

    n = len(target_ids)
    return EvaluationResultResponse(
        total_instances=n,
        completed=n,
        failed=0,
        accept_count=accept_count,
        reject_count=reject_count,
        abstain_count=abstain_count,
        avg_tokens_used=round(total_tokens / max(1, n), 1),
        avg_latency_ms=round(total_latency / max(1, n), 1),
        runs=runs,
    )
