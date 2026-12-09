"""Your runs in progress, and where each stands in the line for the model.

    GET /api/portal/queue

Example answer while three of your runs are going:
    {"runs": [
       {"id": "asm_a", "state": "model", ...},                 # using the model now
       {"id": "asm_b", "state": "waiting", "ahead": 1, ...},   # next in line
       {"id": "asm_c", "state": "preparing", "stage": "Retrieve related code", ...}],
     "others_in_line": 0}

Other people's runs are never named, only counted ("others_in_line").
"""

from __future__ import annotations

import json
from typing import Any

from fastapi import APIRouter, Depends

from pinocchio.core.model_gate import queue_state
from pinocchio.core.storage import StorageEngine
from pinocchio.web.routes.portal import current_user, get_storage

router = APIRouter(prefix="/portal", tags=["Queue"])


@router.get("/queue")
def my_queue(user: dict[str, Any] = Depends(current_user),
             storage: StorageEngine = Depends(get_storage)) -> dict[str, Any]:
    line = queue_state()
    with storage.connection() as conn:
        rows = [dict(r) for r in conn.execute(
            "SELECT a.id, a.title, a.status, a.created_at, r.url, t.stages_json, t.current_stage FROM portal_runs r "
            "JOIN assessments a ON a.id = r.assessment_id "
            "LEFT JOIN execution_traces t ON t.assessment_id = a.id "
            "WHERE r.username = ? AND a.status IN ('PENDING', 'RUNNING') ORDER BY a.created_at",
            (user["username"],))]
    mine = {r["id"] for r in rows}
    runs = []
    for r in rows:
        stages = json.loads(r.pop("stages_json") or "[]")
        current = r.pop("current_stage") or ""
        r["stage"] = current or (stages[-1].get("name") if stages else None)
        if r["id"] in line:
            pos = line.index(r["id"])
            r["state"], r["ahead"] = ("model", 0) if pos == 0 else ("waiting", pos)
        else:
            r["state"], r["ahead"] = ("preparing" if r["status"] == "RUNNING" else "queued"), None
        runs.append(r)
    return {"runs": runs, "others_in_line": sum(1 for x in line if x not in mine)}
