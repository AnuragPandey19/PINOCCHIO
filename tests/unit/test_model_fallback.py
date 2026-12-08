"""v4: when the model is not used, PINOCCHIO says so and does not give a verdict.

v3 problem this guards against: with LM Studio closed, the four reviewers silently fell back
to fixed rules, the run said "ACCEPT - looks like a real fix" with 100% support, and the site
labelled the rule answers "model". The fallback was not even stored.
"""

from __future__ import annotations

import hashlib
import sqlite3
from pathlib import Path

import httpx
import pytest

from pinocchio.core import pipeline as services
from pinocchio.core.storage import StorageEngine
from pinocchio.jury.agents import PatchIntentAgent
from pinocchio.jury.engine import EvidenceJuryEngine
from pinocchio.jury.llm.custom import CustomClient
from pinocchio.jury.models import JuryRole

from tests.gateway.test_v3_integration import _fake_model

DIFF = """--- a/calc.py
+++ b/calc.py
@@ -1,2 +1,3 @@
 def add(a, b):
+    if a is None: return b
     return a + b
"""


def _broken_model() -> CustomClient:
    """A model server that is down: every request fails to connect."""
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    return CustomClient("k", base_url="http://127.0.0.1:1234/v1", model="qwen", transport=httpx.MockTransport(handler),
                        sleep=lambda _s: None)


# --------------------------------------------------------------------------- jurors
def test_juror_without_a_model_says_why() -> None:
    op = PatchIntentAgent().evaluate(patch_diff=DIFF)
    assert op.is_fallback is True
    assert op.fallback_reason == "no model configured"


def test_juror_whose_model_call_fails_records_the_error() -> None:
    def failing(_prompt: str) -> str:
        raise ConnectionError("connection refused")

    op = PatchIntentAgent(llm_callable=failing).evaluate(patch_diff=DIFF)
    assert op.is_fallback is True
    assert op.fallback_reason == "model call failed: ConnectionError: connection refused"


def test_reason_survives_the_grounding_audit() -> None:
    # The grounding check rebuilds every opinion; the reason must not be lost there.
    report = EvidenceJuryEngine().evaluate_patch(patch_diff=DIFF, evidence_pool={"c1": "def add(a, b): ..."})
    reviewers = [o for o in report.opinions if o.role != JuryRole.EVIDENCE_GROUNDING]
    assert len(reviewers) == 4
    assert all(o.is_fallback and o.fallback_reason == "no model configured" for o in reviewers)


# --------------------------------------------------------------------------- storage
def test_storage_keeps_who_answered(tmp_path: Path) -> None:
    s = StorageEngine(db_path=tmp_path / "a.db")
    s.create_assessment(assessment_id="asm_1", title="t", patch_diff=DIFF, patch_hash="h")
    s.store_jury_opinions("asm_1", [
        {"role": "PATCH_INTENT", "verdict_signal": "SUPPORT", "confidence": 0.9, "is_fallback": False, "model_name": "qwen"},
        {"role": "CORRECTNESS", "verdict_signal": "SUPPORT", "confidence": 0.7, "is_fallback": True,
         "model_name": "deterministic_rule_engine", "fallback_reason": "no model configured"},
    ])
    got = {o["role"]: o for o in s.get_jury_opinions("asm_1")}
    assert (got["PATCH_INTENT"]["is_fallback"], got["PATCH_INTENT"]["model_name"]) == (0, "qwen")
    assert (got["CORRECTNESS"]["is_fallback"], got["CORRECTNESS"]["fallback_reason"]) == (1, "no model configured")


def test_old_database_gets_the_new_columns_and_old_rows_stay_unknown(tmp_path: Path) -> None:
    db = tmp_path / "v3.db"
    with sqlite3.connect(db) as conn:  # the v3 table, with one stored opinion
        conn.execute("""CREATE TABLE jury_opinions (id INTEGER PRIMARY KEY AUTOINCREMENT, assessment_id TEXT NOT NULL,
            role TEXT NOT NULL, verdict_signal TEXT NOT NULL, confidence REAL NOT NULL DEFAULT 0.0,
            reasoning_summary TEXT NOT NULL DEFAULT '', claims_json TEXT NOT NULL DEFAULT '[]',
            evidence_refs_json TEXT NOT NULL DEFAULT '[]')""")
        conn.execute("INSERT INTO jury_opinions (assessment_id, role, verdict_signal) VALUES ('old', 'PATCH_INTENT', 'SUPPORT')")
    StorageEngine(db_path=db)  # opening it runs the migration
    with sqlite3.connect(db) as conn:
        cols = {r[1] for r in conn.execute("PRAGMA table_info(jury_opinions)")}
        row = conn.execute("SELECT is_fallback, model_name, fallback_reason FROM jury_opinions").fetchone()
    assert {"is_fallback", "model_name", "fallback_reason"} <= cols
    assert row == (None, None, None)  # not recorded in v3: unknown, never guessed


# --------------------------------------------------------------------------- the verdict
def _run(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, model: CustomClient | None) -> dict:
    s = StorageEngine(db_path=tmp_path / "run.db")
    monkeypatch.setattr(StorageEngine, "_instance", s)
    if model is not None:
        monkeypatch.setattr(services, "resolve_provider", lambda explicit=None: "custom")
        monkeypatch.setattr(services, "build_model", lambda provider=None: model)
    s.create_assessment(assessment_id="asm_run", title="t", patch_diff=DIFF,
                        patch_hash=hashlib.sha256(DIFF.encode()).hexdigest(), token_budget=1500)
    services.AssessmentExecutionService(s)._execute_pipeline_sync("asm_run")
    a = s.get_assessment("asm_run")
    a["jury"] = s.get_jury_opinions("asm_run")
    return a


def test_no_model_means_no_verdict(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    a = _run(tmp_path, monkeypatch, model=None)
    assert a["status"] == "COMPLETED"
    assert (a["verdict"], a["confidence"]) == ("ABSTAIN", 0.0)
    assert "model was not used for 4 of 4 reviewers (no model configured)" in a["explanation"]
    reviewers = [o for o in a["jury"] if o["role"] != "EVIDENCE_GROUNDING"]
    assert all(o["is_fallback"] == 1 for o in reviewers)


def test_model_server_down_means_no_verdict_and_says_why(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    a = _run(tmp_path, monkeypatch, model=_broken_model())
    assert (a["verdict"], a["confidence"]) == ("ABSTAIN", 0.0)
    assert "model call failed" in a["explanation"]


def test_working_model_is_not_overridden(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    a = _run(tmp_path, monkeypatch, model=_fake_model())
    assert "model was not used" not in a["explanation"]
    reviewers = [o for o in a["jury"] if o["role"] != "EVIDENCE_GROUNDING"]
    assert len(reviewers) == 4
    assert all(o["is_fallback"] == 0 and o["model_name"] == "own-model-v1" for o in reviewers)
