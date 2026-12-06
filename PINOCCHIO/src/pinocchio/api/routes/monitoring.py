"""Monitoring, Dashboard and Settings routes for PINOCCHIO API."""

from fastapi import APIRouter, HTTPException, Depends
from typing import Dict, Any, List
import os
import sys
import platform
import threading
try:
    import psutil
except ImportError:
    psutil = None

from pinocchio.release_identity import APPLICATION_VERSION, get_release_identity
from pinocchio.storage.database import StorageEngine
from pinocchio.api.models import (
    DashboardSummary, SystemHealth, SettingsModel, SettingUpdate
)

router = APIRouter(tags=["monitoring"])

def get_storage() -> StorageEngine:
    return StorageEngine.get_instance()

@router.get("/dashboard", response_model=DashboardSummary)
async def get_dashboard(storage: StorageEngine = Depends(get_storage)):
    """Retrieve real aggregated dashboard metrics."""
    return storage.get_dashboard_summary()

@router.get("/system/health", response_model=SystemHealth)
async def get_system_health(storage: StorageEngine = Depends(get_storage)):
    """Retrieve comprehensive system health, resource utilization and database metrics."""
    db_path = storage.db_path
    db_size_bytes = os.path.getsize(db_path) if os.path.exists(db_path) else 0
    
    # Check model provider availability
    llm_providers = {
        "gemini": bool(os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")),
        "openai": bool(os.getenv("OPENAI_API_KEY")),
        "anthropic": bool(os.getenv("ANTHROPIC_API_KEY")),
        "local_fallback": True
    }
    
    # Process & system metrics
    try:
        process = psutil.Process()
        memory_info = process.memory_info()
        uptime_seconds = int(psutil.time.time() - process.create_time())
        cpu_pct = process.cpu_percent(interval=None)
    except Exception:
        memory_info = None
        uptime_seconds = 0
        cpu_pct = 0.0
        
    summary = storage.get_dashboard_summary()
    release_id = get_release_identity()

    return SystemHealth(
        status="healthy",
        version=release_id["release_tag"],
        release_identity=release_id,
        python_version=platform.python_version(),
        platform=platform.platform(),
        database={
            "path": db_path,
            "size_bytes": db_size_bytes,
            "connected": True,
            "wal_mode": True
        },
        llm_providers=llm_providers,
        uptime_seconds=uptime_seconds,
        system_resources={
            "cpu_percent": cpu_pct,
            "memory_rss_mb": round((memory_info.rss / (1024 * 1024)), 2) if memory_info else 0.0,
            "active_threads": threading.active_count()
        },
        execution_counts={
            "total_assessments": summary.get("total_assessments", 0),
            "total_projects": summary.get("project_count", 0),
            "total_repositories": summary.get("repository_count", 0)
        }
    )

import threading

@router.get("/settings", response_model=SettingsModel)
async def get_settings(storage: StorageEngine = Depends(get_storage)):
    """Retrieve current system settings."""
    raw = storage.get_all_settings()
    return SettingsModel(
        default_token_budget=int(raw.get("default_token_budget", 2000)),
        default_optimizer_config=raw.get("default_optimizer_config", "config_c"),
        decision_threshold_accept=float(raw.get("decision_threshold_accept", 0.75)),
        decision_threshold_reject=float(raw.get("decision_threshold_reject", 0.60)),
        active_model_provider=raw.get("active_model_provider", "deterministic_engine"),
        auto_run_adversarial_tests=raw.get("auto_run_adversarial_tests", "true").lower() == "true",
        theme=raw.get("theme", "dark"),
        max_evidence_items=int(raw.get("max_evidence_items", 25))
    )

@router.post("/settings", response_model=SettingsModel)
async def update_settings(update: SettingUpdate, storage: StorageEngine = Depends(get_storage)):
    """Update system settings."""
    for key, val in update.model_dump(exclude_unset=True).items():
        if val is not None:
            storage.set_setting(key, str(val))
    return await get_settings(storage)
