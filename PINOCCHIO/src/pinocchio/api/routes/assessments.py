"""Assessment Lifecycle Routes."""

from __future__ import annotations

import asyncio
import hashlib
import uuid
from typing import List, Optional
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, status

from pinocchio.api.models import (
    AssessmentCreateRequest,
    AssessmentDetailResponse,
    AssessmentSummaryResponse,
)
from pinocchio.api.services import AssessmentExecutionService
from pinocchio.storage.database import StorageEngine

router = APIRouter(prefix="/assessments", tags=["Assessments"])


def get_storage() -> StorageEngine:
    return StorageEngine.get_instance()


def get_execution_service(storage: StorageEngine = Depends(get_storage)) -> AssessmentExecutionService:
    return AssessmentExecutionService(storage=storage)


@router.post("", response_model=AssessmentDetailResponse, status_code=status.HTTP_201_CREATED)
async def create_assessment(
    req: AssessmentCreateRequest,
    background_tasks: BackgroundTasks,
    storage: StorageEngine = Depends(get_storage),
    service: AssessmentExecutionService = Depends(get_execution_service),
):
    """Creates a new patch assessment and triggers background verification pipeline."""
    assessment_id = f"asm_{uuid.uuid4().hex[:12]}"
    patch_bytes = req.patch_diff.encode("utf-8")
    patch_hash = hashlib.sha256(patch_bytes).hexdigest()

    created = storage.create_assessment(
        assessment_id=assessment_id,
        title=req.get_title(),
        patch_diff=req.patch_diff,
        patch_hash=patch_hash,
        project_id=req.project_id,
        repository_id=req.repository_id,
        issue_text=req.get_issue_text(),
        token_budget=req.token_budget,
        config_name=req.get_config_name(),
        ci_status=req.ci_status or "UNKNOWN",
    )

    # Dispatch pipeline asynchronously in background task
    background_tasks.add_task(service.run_assessment_async, assessment_id)

    return created


@router.post("/{assessment_id}/execute", response_model=AssessmentDetailResponse)
def execute_assessment(
    assessment_id: str,
    service: AssessmentExecutionService = Depends(get_execution_service),
    storage: StorageEngine = Depends(get_storage),
):
    """Executes an assessment synchronously and returns final assessment state."""
    assessment = storage.get_assessment(assessment_id)
    if not assessment:
        raise HTTPException(status_code=404, detail=f"Assessment '{assessment_id}' not found")
    
    service._execute_pipeline_sync(assessment_id)
    updated = storage.get_assessment(assessment_id)
    return updated


@router.get("", response_model=List[AssessmentSummaryResponse])
def list_assessments(
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    storage: StorageEngine = Depends(get_storage),
):
    """Lists patch assessments with pagination."""
    return storage.list_assessments(limit=limit, offset=offset)


@router.get("/{assessment_id}", response_model=AssessmentDetailResponse)
def get_assessment(assessment_id: str, storage: StorageEngine = Depends(get_storage)):
    """Retrieves full details of a specific assessment."""
    assessment = storage.get_assessment(assessment_id)
    if not assessment:
        raise HTTPException(status_code=404, detail=f"Assessment '{assessment_id}' not found")
    return assessment


@router.post("/{assessment_id}/cancel", status_code=status.HTTP_200_OK)
def cancel_assessment(assessment_id: str, storage: StorageEngine = Depends(get_storage)):
    """Cancels a pending or running assessment."""
    assessment = storage.get_assessment(assessment_id)
    if not assessment:
        raise HTTPException(status_code=404, detail=f"Assessment '{assessment_id}' not found")

    if assessment["status"] in ("COMPLETED", "FAILED", "CANCELLED"):
        return {"status": assessment["status"], "message": f"Assessment is already {assessment['status']}"}

    storage.update_assessment_status(
        assessment_id=assessment_id,
        status="CANCELLED",
        error_message="Execution cancelled by user",
    )
    return {"status": "CANCELLED", "message": f"Assessment {assessment_id} cancelled"}
