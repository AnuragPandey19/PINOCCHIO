"""Execution Trace, Evidence Inspection, Verdict, and Event Streaming Routes."""

from __future__ import annotations

from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse

from pinocchio.api.broker import global_event_broker
from pinocchio.api.models import (
    EvidenceItemResponse,
    ExecutionTraceResponse,
    JuryOpinionResponse,
    TokenMetricsResponse,
    VerdictResponse,
)
from pinocchio.storage.database import StorageEngine


def get_storage() -> StorageEngine:
    return StorageEngine.get_instance()


router = APIRouter(prefix="/assessments/{assessment_id}", tags=["Execution & Evidence"])
execution_router = APIRouter(prefix="/execution/{assessment_id}", tags=["Execution & Evidence"])


def _get_trace(assessment_id: str, storage: StorageEngine):
    trace = storage.get_execution_trace(assessment_id)
    if not trace:
        raise HTTPException(status_code=404, detail=f"Execution trace for '{assessment_id}' not found")
    return trace


def _get_evidence(assessment_id: str, storage: StorageEngine):
    return storage.get_evidence_items(assessment_id)


def _get_metrics(assessment_id: str, storage: StorageEngine):
    return storage.get_token_metrics(assessment_id)


def _get_jury(assessment_id: str, storage: StorageEngine):
    return storage.get_jury_opinions(assessment_id)


def _get_verdict(assessment_id: str, storage: StorageEngine):
    assessment = storage.get_assessment(assessment_id)
    if not assessment:
        raise HTTPException(status_code=404, detail=f"Assessment '{assessment_id}' not found")

    if assessment["status"] != "COMPLETED":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Assessment verdict is not ready (current status: {assessment['status']})",
        )

    opinions = storage.get_jury_opinions(assessment_id)
    token_metrics = storage.get_token_metrics(assessment_id)

    return VerdictResponse(
        assessment_id=assessment_id,
        verdict=assessment.get("verdict") or "ABSTAIN",
        confidence=assessment.get("confidence") or 0.0,
        p_correct=assessment.get("p_correct") or 0.0,
        explanation=assessment.get("explanation") or "Decision rendered by PINOCCHIO policy.",
        structural_triggers_fired=False,
        opinions=opinions,  # type: ignore
        token_metrics=token_metrics,  # type: ignore
        duration_ms=assessment.get("duration_ms") or 0.0,
        patch_hash=assessment.get("patch_hash") or "",
    )


# Register routes on router (/assessments/{id}/...)
@router.get("/trace", response_model=ExecutionTraceResponse)
def get_assessment_trace(assessment_id: str, storage: StorageEngine = Depends(get_storage)):
    return _get_trace(assessment_id, storage)


@router.get("/evidence", response_model=List[EvidenceItemResponse])
def get_assessment_evidence(assessment_id: str, storage: StorageEngine = Depends(get_storage)):
    return _get_evidence(assessment_id, storage)


@router.get("/token-metrics", response_model=Optional[TokenMetricsResponse])
@router.get("/metrics", response_model=Optional[TokenMetricsResponse])
def get_assessment_metrics(assessment_id: str, storage: StorageEngine = Depends(get_storage)):
    return _get_metrics(assessment_id, storage)


@router.get("/jury-opinions", response_model=List[JuryOpinionResponse])
@router.get("/jury", response_model=List[JuryOpinionResponse])
def get_assessment_jury(assessment_id: str, storage: StorageEngine = Depends(get_storage)):
    return _get_jury(assessment_id, storage)


@router.get("/verdict", response_model=VerdictResponse)
def get_assessment_verdict(assessment_id: str, storage: StorageEngine = Depends(get_storage)):
    return _get_verdict(assessment_id, storage)


@router.get("/events")
async def stream_assessment_events(assessment_id: str, storage: StorageEngine = Depends(get_storage)):
    assessment = storage.get_assessment(assessment_id)
    if not assessment:
        raise HTTPException(status_code=404, detail=f"Assessment '{assessment_id}' not found")

    return StreamingResponse(
        global_event_broker.subscribe(assessment_id),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


# Mirror on execution_router (/execution/{id}/...)
@execution_router.get("/trace")
def get_exec_trace(assessment_id: str, storage: StorageEngine = Depends(get_storage)):
    return _get_trace(assessment_id, storage)


@execution_router.get("/evidence", response_model=List[EvidenceItemResponse])
def get_exec_evidence(assessment_id: str, storage: StorageEngine = Depends(get_storage)):
    return _get_evidence(assessment_id, storage)


@execution_router.get("/token-metrics", response_model=Optional[TokenMetricsResponse])
@execution_router.get("/metrics", response_model=Optional[TokenMetricsResponse])
def get_exec_metrics(assessment_id: str, storage: StorageEngine = Depends(get_storage)):
    return _get_metrics(assessment_id, storage)


@execution_router.get("/jury-opinions", response_model=List[JuryOpinionResponse])
@execution_router.get("/jury", response_model=List[JuryOpinionResponse])
def get_exec_jury(assessment_id: str, storage: StorageEngine = Depends(get_storage)):
    return _get_jury(assessment_id, storage)


@execution_router.get("/verdict", response_model=VerdictResponse)
def get_exec_verdict(assessment_id: str, storage: StorageEngine = Depends(get_storage)):
    return _get_verdict(assessment_id, storage)


@execution_router.get("/events")
async def stream_exec_events(assessment_id: str, storage: StorageEngine = Depends(get_storage)):
    return await stream_assessment_events(assessment_id, storage)
