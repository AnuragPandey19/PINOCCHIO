"""v4: by default the jury judges the patch alone; the evidence is still found and kept for people.

Why (research/experiments/v4_step6): with the retrieved code the jury was not better (AUC 0.605
vs 0.698 with the patch alone, 30 Defects4J patches) and ~3x slower; the code is from before the
fix, and the jury read the old behaviour as the rule.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from pinocchio.budget.scoring_and_knapsack import BudgetConflictException
from pinocchio.core import pipeline as services
from pinocchio.core.storage import StorageEngine

from tests.gateway.test_v3_integration import _fake_model
from tests.unit.test_model_fallback import DIFF


def _run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[dict, dict]:
    s = StorageEngine(db_path=tmp_path / "j.db")
    monkeypatch.setattr(StorageEngine, "_instance", s)
    monkeypatch.setattr(services, "resolve_provider", lambda explicit=None: "custom")
    monkeypatch.setattr(services, "build_model", lambda provider=None: _fake_model())
    s.create_assessment(assessment_id="asm_j", title="t", patch_diff=DIFF,
                        patch_hash=hashlib.sha256(DIFF.encode()).hexdigest(), token_budget=1500)
    services.AssessmentExecutionService(s)._execute_pipeline_sync("asm_j")
    with s.connection() as conn:
        stages = {st["name"]: st for st in json.loads(
            conn.execute("SELECT stages_json FROM execution_traces WHERE assessment_id='asm_j'").fetchone()[0])}
        stored = conn.execute("SELECT COUNT(*) FROM evidence_items WHERE assessment_id='asm_j'").fetchone()[0]
    a = s.get_assessment("asm_j")
    a["evidence_stored"] = stored
    return a, stages


def test_by_default_the_jury_reads_the_patch_alone(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(services.JURY_CONTEXT_ENV, raising=False)
    a, stages = _run(tmp_path, monkeypatch)
    jury = stages["Evidence Jury Deliberation"]["metrics"]
    assert a["status"] == "COMPLETED"
    assert (jury["jury_context"], jury["evidence_sent_to_jury"]) == ("patch", 0)
    assert a["evidence_stored"] > 0  # still found and kept for the person


def test_evidence_mode_sends_the_evidence(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(services.JURY_CONTEXT_ENV, "evidence")
    _a, stages = _run(tmp_path, monkeypatch)
    jury = stages["Evidence Jury Deliberation"]["metrics"]
    assert jury["jury_context"] == "evidence" and jury["evidence_sent_to_jury"] > 0


def _conflict(*_args, **_kwargs):
    # What the budget step reports when protected evidence splits into pieces that together do
    # not fit (PR runs in step 6: "UNSUPPORTED MULTI-BUNDLE RECOVERY ... 2039 tokens ...").
    raise BudgetConflictException("UNSUPPORTED MULTI-BUNDLE RECOVERY: Protected evidence (2039 tokens across 2 "
                                  "recovery bundles) exceeds single-bundle pipeline budget (1500 tokens).")


def test_evidence_over_budget_does_not_stop_a_patch_only_run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(services.JURY_CONTEXT_ENV, raising=False)
    monkeypatch.setattr(services.AssessmentExecutionService, "run_stage4_governed_knapsack", staticmethod(_conflict))
    a, stages = _run(tmp_path, monkeypatch)
    assert a["status"] == "COMPLETED", a.get("error_message")
    assert "larger than the budget" in stages["Token Budget Optimization & Knapsack"]["metrics"]["budget_note"]
    assert a["evidence_stored"] > 0


def test_evidence_over_budget_still_stops_an_evidence_run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(services.JURY_CONTEXT_ENV, "evidence")
    monkeypatch.setattr(services.AssessmentExecutionService, "run_stage4_governed_knapsack", staticmethod(_conflict))
    a, _ = _run(tmp_path, monkeypatch)
    assert a["status"] == "FAILED" and "budget" in (a["error_message"] or "").lower()


def test_unknown_mode_is_a_clear_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(services.JURY_CONTEXT_ENV, "everything")
    with pytest.raises(ValueError, match="patch, evidence"):
        services.jury_context_mode()
