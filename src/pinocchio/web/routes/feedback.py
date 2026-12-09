"""Your judgement on a run: "Is this a real fix?" - so PINOCCHIO can be measured on real PRs.

    PUT    /api/portal/assessments/{id}/feedback   {"label": "real_fix", "note": "..."}
    DELETE /api/portal/assessments/{id}/feedback
    GET    /api/portal/feedback/summary            how often the verdicts agreed with your labels
    GET    /api/portal/feedback/export.csv         every labelled run, for research

The label is the person's answer to "is this a real fix?", not "was PINOCCHIO right?". With the
true answer stored, accuracy can be worked out later for any decision rule, not just the one
that ran. A label never changes a verdict.

Example: PINOCCHIO said ACCEPT and you answer "No" (not_real_fix) -> one decided run, wrong.
It said "no verdict" and you answer "Yes" -> counted under no_verdict, not as right or wrong.
"""

from __future__ import annotations

import csv
import io
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel, Field

from pinocchio.core.storage import StorageEngine
from pinocchio.web import access
from pinocchio.web.routes.portal import _now, current_user, get_storage

router = APIRouter(prefix="/portal", tags=["Feedback"])

LABELS = ("real_fix", "not_real_fix", "unsure")


class FeedbackRequest(BaseModel):
    label: Literal["real_fix", "not_real_fix", "unsure"]
    note: str = Field(default="", max_length=1000)


def _own_run(conn: Any, assessment_id: str, username: str) -> None:
    """Your own run, or a run of a project where you are owner or member (viewers only read)."""
    if not access.run_access(conn, assessment_id, username)["can_label"]:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Viewers can read this project's runs but not label them.")


def read_feedback(conn: Any, assessment_id: str, username: str) -> dict[str, Any] | None:
    row = conn.execute("SELECT label, note, updated_at FROM portal_feedback WHERE assessment_id = ? AND username = ?",
                       (assessment_id, username)).fetchone()
    return dict(row) if row else None


@router.put("/assessments/{assessment_id}/feedback")
def set_feedback(assessment_id: str, body: FeedbackRequest, user: dict[str, Any] = Depends(current_user),
                 storage: StorageEngine = Depends(get_storage)) -> dict[str, Any]:
    with storage.connection() as conn:
        _own_run(conn, assessment_id, user["username"])
        conn.execute(
            "INSERT INTO portal_feedback (assessment_id, username, label, note, updated_at) VALUES (?, ?, ?, ?, ?) "
            "ON CONFLICT (assessment_id, username) DO UPDATE SET label = excluded.label, note = excluded.note, "
            "updated_at = excluded.updated_at",
            (assessment_id, user["username"], body.label, body.note.strip(), _now().isoformat()))
        return read_feedback(conn, assessment_id, user["username"]) or {}


@router.delete("/assessments/{assessment_id}/feedback")
def clear_feedback(assessment_id: str, user: dict[str, Any] = Depends(current_user),
                   storage: StorageEngine = Depends(get_storage)) -> dict[str, Any]:
    with storage.connection() as conn:
        _own_run(conn, assessment_id, user["username"])
        conn.execute("DELETE FROM portal_feedback WHERE assessment_id = ? AND username = ?",
                     (assessment_id, user["username"]))
    return {"cleared": True}


def _labelled_runs(storage: StorageEngine, username: str) -> list[dict[str, Any]]:
    with storage.connection() as conn:
        return [dict(r) for r in conn.execute(
            "SELECT a.id, a.title, r.url, a.created_at, a.status, a.verdict, a.decision_rule, a.rule_score, "
            "f.label, f.note, f.updated_at FROM portal_feedback f "
            "JOIN portal_runs r ON r.assessment_id = f.assessment_id "  # your labels, also on teammates' project runs
            "JOIN assessments a ON a.id = f.assessment_id WHERE f.username = ? ORDER BY a.created_at",
            (username,))]


def summarise(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """How the verdicts compare with the labels. "unsure" labels are counted but never scored."""
    sure = [r for r in rows if r["label"] in ("real_fix", "not_real_fix")]
    decided = [r for r in sure if r["verdict"] in ("ACCEPT", "REJECT")]
    right = sum(1 for r in decided if (r["verdict"] == "ACCEPT") == (r["label"] == "real_fix"))
    return {
        "labelled": len(rows),
        "by_label": {lab: sum(1 for r in rows if r["label"] == lab) for lab in LABELS},
        "decided": len(decided),
        "right": right,
        "no_verdict": sum(1 for r in sure if r["verdict"] not in ("ACCEPT", "REJECT")),
    }


@router.get("/feedback/summary")
def feedback_summary(user: dict[str, Any] = Depends(current_user),
                     storage: StorageEngine = Depends(get_storage)) -> dict[str, Any]:
    return summarise(_labelled_runs(storage, user["username"]))


def _cell(value: Any) -> str:
    if isinstance(value, (int, float)):
        return str(value)  # numbers pass unchanged: a jury score of -0.25 must stay -0.25
    text = "" if value is None else str(value)
    # A cell starting with = + - @ would run as a formula when the file is opened in Excel.
    return "'" + text if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


@router.get("/feedback/export.csv")
def feedback_export(user: dict[str, Any] = Depends(current_user),
                    storage: StorageEngine = Depends(get_storage)) -> Response:
    cols = ["id", "url", "title", "created_at", "status", "verdict", "decision_rule", "rule_score",
            "label", "note", "updated_at"]
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(cols)
    for r in _labelled_runs(storage, user["username"]):
        writer.writerow([_cell(r[c]) for c in cols])
    return Response(out.getvalue(), media_type="text/csv; charset=utf-8",
                    headers={"Content-Disposition": 'attachment; filename="pinocchio-labels.csv"'})
