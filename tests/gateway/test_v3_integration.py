"""v3 integration: GitHub gateway -> repository + assessment -> 8 stages -> model jury.

Everything external is faked (GitHub via `fake_github`, the model server via
httpx.MockTransport), so this runs offline and proves the WIRING, not accuracy.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from pinocchio.core import pipeline as services
from pinocchio.web.routes import gateway as gateway_route
from pinocchio.core.models import CICheck
from pinocchio.ingest.github.bridge import (
    ci_status_from_checks,
    select_context_files,
    write_bundle_files,
)
from pinocchio.ingest.github.fetch import Gateway
from pinocchio.jury.llm.custom import CustomClient
from pinocchio.core.storage import StorageEngine
from tests.gateway.fake_github import BILLING_BEFORE, MERGE_BASE, add_tarball, shop_pull_request

PR = "https://github.com/acme/shop/pull/7"


def _check(conclusion: str | None, status: str = "completed") -> CICheck:
    return CICheck(name="job", source="check_run", status=status, conclusion=conclusion)


class TestCIStatus:
    def test_no_results_is_unknown_never_pass(self) -> None:
        assert ci_status_from_checks(()) == "UNKNOWN"

    def test_any_failure_is_fail(self) -> None:
        assert ci_status_from_checks((_check("success"), _check("failure"))) == "FAIL"

    def test_running_job_is_pending(self) -> None:
        assert ci_status_from_checks((_check("success"), _check(None, "in_progress"))) == "PENDING"

    def test_all_green_is_pass(self) -> None:
        assert ci_status_from_checks((_check("success"), _check("neutral"))) == "PASS"

    def test_cancelled_is_not_a_pass(self) -> None:
        assert ci_status_from_checks((_check("success"), _check("cancelled"))) == "UNKNOWN"


class TestContextSelection:
    def test_changed_then_tests_then_same_folder_sources(self) -> None:
        result = Gateway(shop_pull_request().client()).fetch_pull_request(PR)
        available = [
            "toy/billing.py", "toy/stats.py", "toy/old_name.py", "tests/test_billing.py",
            "tests/test_billing_edge.py", "docs/readme.md", "other/far.py",
        ]
        sel = select_context_files(result, available)
        assert sel.files[0] in {"toy/billing.py", "toy/old_name.py"}
        assert "tests/test_billing.py" in sel.files
        assert "toy/stats.py" in sel.files  # same folder, same language
        assert "other/far.py" not in sel.files and "docs/readme.md" not in sel.files
        assert all(sel.reasons[p] for p in sel.files)

    def test_limit_is_respected_and_reported(self) -> None:
        result = Gateway(shop_pull_request().client()).fetch_pull_request(PR)
        available = ["toy/billing.py"] + [f"toy/m{i}.py" for i in range(10)]
        sel = select_context_files(result, available, max_files=3)
        assert len(sel.files) == 3 and sel.truncated

    def test_bundle_files_written_without_created_files(self, tmp_path: Path) -> None:
        result = Gateway(shop_pull_request().client()).fetch_pull_request(PR)
        written = write_bundle_files(result, tmp_path)
        assert (tmp_path / "toy/billing.py").read_text() == BILLING_BEFORE
        assert "tests/test_new.py" not in written  # created by the patch: nothing before it


def _fake_model() -> CustomClient:
    answer = {
        role: {
            "verdict_signal": "SUPPORT",
            "confidence": 0.9,
            "reasoning_summary": f"{role}: handles the empty list",
            "claims": [],
            "evidence_refs": [],
        }
        for role in ("intent", "correctness", "overfitting", "edge_case")
    }

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "model": "own-model-v1",
                "choices": [{"message": {"content": json.dumps(answer)}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 1500, "completion_tokens": 200, "total_tokens": 1700},
            },
        )

    return CustomClient(
        "k", base_url="https://llm.example.com/v1", model="own-model-v1",
        transport=httpx.MockTransport(handler), sleep=lambda _s: None,
    )


@pytest.fixture
def app_client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> TestClient:
    storage = StorageEngine(db_path=str(tmp_path / "v3.db"))
    storage.initialize()
    monkeypatch.setattr(StorageEngine, "_instance", storage)
    monkeypatch.setattr(gateway_route, "DATA_DIR", tmp_path / "data")
    from pinocchio.web.app import app

    return TestClient(app)


def _stages(client: TestClient, asm_id: str) -> dict[str, Any]:
    trace = client.get(f"/api/assessments/{asm_id}/trace").json()
    stages = trace.get("stages") or trace.get("stages_json") or []
    return {s["name"]: s for s in stages}


class TestEndToEnd:
    @pytest.mark.parametrize("snapshot", [True, False])
    def test_pr_link_to_verdict_with_model_jury(
        self, app_client: TestClient, monkeypatch: pytest.MonkeyPatch, snapshot: bool
    ) -> None:
        fake = shop_pull_request()
        add_tarball(fake, MERGE_BASE, {
            "toy/billing.py": BILLING_BEFORE.encode(),
            "toy/stats.py": b"def mean(xs):\n    return sum(xs) / len(xs)\n",
            "tests/test_billing.py": b"def test_x():\n    assert True\n",
            "README.md": b"shop\n",
        })
        monkeypatch.setattr(gateway_route, "make_client", fake.client)
        monkeypatch.setattr(services, "build_model", lambda provider=None: _fake_model())
        monkeypatch.setattr(services, "resolve_provider", lambda explicit=None: "custom")

        res = app_client.post(
            "/api/gateway/fetch", json={"url": PR, "snapshot": snapshot, "execute": False}
        )
        assert res.status_code == 201, res.text
        body = res.json()
        assert body["ci_status"] == "FAIL"  # the fake PR has a failing ci/travis status
        assert body["context_source"] == ("snapshot" if snapshot else "bundle_only")
        assert "toy/billing.py" in [f["path"] for f in body["context_files"]]
        asm_id = body["assessment"]["id"]

        services.AssessmentExecutionService(StorageEngine.get_instance())._execute_pipeline_sync(asm_id)
        asm = app_client.get(f"/api/assessments/{asm_id}").json()
        assert asm["status"] == "COMPLETED", asm.get("error_message")
        assert asm["verdict"] in {"ACCEPT", "REJECT", "ABSTAIN"}

        stages = _stages(app_client, asm_id)
        jury = stages["Evidence Jury Deliberation"]
        assert jury["inputs"]["ci_status"] == "FAIL"
        llm = jury["metrics"]["llm"]
        assert llm["mode"] == "llm" and llm["models_used"] == ["own-model-v1"]
        assert llm["total_tokens"] == 1700 and llm["calls"] == 1
        decision = stages["Selective Policy Decision"]
        assert "UNCALIBRATED" in decision["metrics"]["p_correct_source"]
        assert stages["Token Budget Optimization & Knapsack"]["metrics"]["tokenizer"]

    def test_bad_link_is_a_400(self, app_client: TestClient) -> None:
        res = app_client.post("/api/gateway/fetch", json={"url": "https://example.com/not-github"})
        assert res.status_code == 400

    def test_status_reports_rules_only_when_no_model(self, app_client: TestClient) -> None:
        body = app_client.get("/api/gateway/status").json()
        assert body["llm"]["mode"] == "rules_only"
        assert "mode" in body["tokenizer"]


def test_tests_never_read_the_real_env_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Regression (5 Dec 2026): tests picked up PINOCCHIO/.env and called the real model."""
    import os

    assert os.environ.get("PINOCCHIO_NO_DOTENV") == "1"
    env = tmp_path / ".env"
    env.write_text("PINOCCHIO_LLM_BASE_URL=https://should-not-load.invalid/v1\n", encoding="utf-8")
    monkeypatch.setattr(services, "_ENV_FILE", env)
    services._load_env_file()
    assert "PINOCCHIO_LLM_BASE_URL" not in os.environ
