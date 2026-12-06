"""Experiment history router."""

from __future__ import annotations

from typing import Any, Dict, List

from fastapi import APIRouter, HTTPException

from token_optimizer.app.storage import (
    clear_experiment_history,
    get_experiment_by_id,
    get_experiment_history,
)

router = APIRouter(prefix="/api/history", tags=["History"])


@router.get("", response_model=List[Dict[str, Any]])
def list_history() -> List[Dict[str, Any]]:
    """Returns local history of recent optimization experiments."""
    return get_experiment_history()


@router.get("/{experiment_id}")
def get_single_experiment(experiment_id: str) -> Dict[str, Any]:
    """Retrieves full details of a single experiment by ID."""
    rec = get_experiment_by_id(experiment_id)
    if not rec:
        raise HTTPException(status_code=404, detail=f"Experiment {experiment_id} not found.")
    return rec


@router.post("/clear")
def clear_history():
    """Clears all local experiment history records."""
    clear_experiment_history()
    return {"status": "CLEARED"}
