"""GET /api/setup/check - is this machine ready? See pinocchio.core.setup_check."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends

from pinocchio.core.setup_check import run_checks
from pinocchio.web.routes.portal import current_user

router = APIRouter(prefix="/setup", tags=["Setup"])


@router.get("/check")
def setup_check(_user: dict[str, Any] = Depends(current_user)) -> dict[str, Any]:
    return run_checks()
