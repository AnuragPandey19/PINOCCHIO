"""Custom Test Case Builder router."""

from __future__ import annotations

import time
import uuid
from typing import Any, Dict, List

from fastapi import APIRouter, HTTPException

from token_optimizer import OptimizerConfiguration, TokenOptimizer
from token_optimizer.app.models import CustomTestCase
from token_optimizer.app.storage import (
    delete_custom_test_case,
    get_custom_test_cases,
    save_custom_test_case,
)

router = APIRouter(prefix="/api/custom-cases", tags=["Custom Cases"])


@router.get("", response_model=List[CustomTestCase])
def list_custom_cases() -> List[CustomTestCase]:
    """Returns all locally saved custom test cases."""
    return [CustomTestCase(**c) for c in get_custom_test_cases()]


@router.post("", response_model=CustomTestCase)
def create_or_update_case(case: CustomTestCase) -> CustomTestCase:
    """Creates or updates a custom test case."""
    if not case.case_id:
        case.case_id = f"case_{uuid.uuid4().hex[:8]}"
    if not case.created_at:
        case.created_at = time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime())
    save_custom_test_case(case.model_dump())
    return case


@router.delete("/{case_id}")
def delete_case(case_id: str):
    """Deletes a custom test case by ID."""
    ok = delete_custom_test_case(case_id)
    if not ok:
        raise HTTPException(status_code=404, detail=f"Case {case_id} not found.")
    return {"status": "DELETED", "case_id": case_id}


@router.post("/{case_id}/run", response_model=CustomTestCase)
def run_single_case(case_id: str) -> CustomTestCase:
    """Executes a single custom test case and updates its last run result."""
    cases = get_custom_test_cases()
    found = next((c for c in cases if c.get("case_id") == case_id), None)
    if not found:
        raise HTTPException(status_code=404, detail=f"Case {case_id} not found.")

    case = CustomTestCase(**found)
    cfg = OptimizerConfiguration[case.config]
    opt = TokenOptimizer(default_budget=case.token_budget, default_config=cfg)

    t0 = time.perf_counter()
    res = opt.optimize_files(
        repo_files={"main": case.source_code},
        patch_diff=case.patch_diff,
        token_budget=case.token_budget,
        config=cfg,
        language=case.language,
    )
    dur_ms = (time.perf_counter() - t0) * 1000

    actual_status = res.optimization_status.value if hasattr(res.optimization_status, "value") else str(res.optimization_status)
    passed = (actual_status == case.expected_status)
    if case.expected_max_tokens and res.context_tokens_retained > case.expected_max_tokens:
        passed = False

    case.last_run_result = {
        "executed_at": time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime()),
        "passed": passed,
        "actual_status": actual_status,
        "retained_tokens": res.context_tokens_retained,
        "original_tokens": res.input_tokens_raw,
        "overflow_tokens": res.overflow_tokens,
        "runtime_ms": round(dur_ms, 2),
    }

    save_custom_test_case(case.model_dump())
    return case
