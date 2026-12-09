"""The setup check: each check says ok / warn / fail with a fix, and never shows a secret."""

from __future__ import annotations

import json

import pytest

from pinocchio.core import setup_check as sc

LM = "http://127.0.0.1:1234/v1"


def _model_env(monkeypatch: pytest.MonkeyPatch, model: str = "qwen3-14b") -> None:
    monkeypatch.setenv("PINOCCHIO_LLM_PROVIDER", "custom")
    monkeypatch.setenv("PINOCCHIO_LLM_BASE_URL", LM)
    monkeypatch.setenv("PINOCCHIO_LLM_MODEL", model)


def _no_network(url, headers, timeout):  # noqa: ANN001
    raise ConnectionError("refused")


def test_no_model_configured_is_a_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("PINOCCHIO_LLM_BASE_URL", "LLM_BASE_URL", "PINOCCHIO_LLM_PROVIDER",
                 "NVIDIA_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    check = sc.check_model(_no_network)
    assert check.status == "fail"
    assert "ABSTAIN" in check.message
    assert "PINOCCHIO_LLM_BASE_URL" in check.fix


def test_model_server_down(monkeypatch: pytest.MonkeyPatch) -> None:
    _model_env(monkeypatch)
    check = sc.check_model(_no_network)
    assert check.status == "fail"
    assert "not answering" in check.message
    assert LM in check.message


def test_model_server_up_but_model_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    _model_env(monkeypatch)
    seen = {}

    def get(url, headers, timeout):  # noqa: ANN001
        seen["url"] = url
        return 200, {"data": [{"id": "llama-3-8b"}, {"id": "phi-4"}]}

    check = sc.check_model(get)
    assert seen["url"] == f"{LM}/models"
    assert check.status == "fail"
    assert "qwen3-14b" in check.message and "llama-3-8b" in check.message


def test_tunnel_up_but_model_server_off(monkeypatch: pytest.MonkeyPatch) -> None:
    _model_env(monkeypatch)
    check = sc.check_model(lambda u, h, t: (502, None))
    assert check.status == "fail"
    assert "tunnel" in check.message and "/v1" not in check.fix


def test_model_ready(monkeypatch: pytest.MonkeyPatch) -> None:
    _model_env(monkeypatch)
    check = sc.check_model(lambda u, h, t: (200, {"data": [{"id": "qwen3-14b"}]}))
    assert check.status == "ok"


def test_model_key_is_sent_but_never_shown(monkeypatch: pytest.MonkeyPatch) -> None:
    _model_env(monkeypatch)
    monkeypatch.setenv("PINOCCHIO_LLM_API_KEY", "sk-secret-123")
    sent = {}

    def get(url, headers, timeout):  # noqa: ANN001
        sent.update(headers)
        return 401, None

    check = sc.check_model(get)
    assert sent["Authorization"] == "Bearer sk-secret-123"
    assert check.status == "fail"
    assert "sk-secret-123" not in json.dumps(check.__dict__)


def test_github_without_token_is_a_warning(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sc, "http_get", _no_network)
    from pinocchio.web import auth

    monkeypatch.setattr(auth, "resolve_token", lambda: None)
    check = sc.check_github(_no_network)
    assert check.status == "warn"
    assert "60 requests" in check.message


def test_github_bad_token_fails_and_is_not_shown(monkeypatch: pytest.MonkeyPatch) -> None:
    from pinocchio.web import auth

    monkeypatch.setattr(auth, "resolve_token", lambda: auth.TokenSource("ghp_secret", "GITHUB_TOKEN"))
    check = sc.check_github(lambda u, h, t: (401, None))
    assert check.status == "fail"
    assert "ghp_secret" not in json.dumps(check.__dict__)


def test_github_good_token(monkeypatch: pytest.MonkeyPatch) -> None:
    from pinocchio.web import auth

    monkeypatch.setattr(auth, "resolve_token", lambda: auth.TokenSource("ghp_x", "GITHUB_TOKEN"))
    body = {"resources": {"core": {"remaining": 4990, "limit": 5000}}}
    check = sc.check_github(lambda u, h, t: (200, body))
    assert check.status == "ok"
    assert "4,990" in check.message


def test_retrieval_models_not_needed_in_bm25_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PINOCCHIO_RETRIEVAL", "bm25")
    assert sc.check_retrieval_models(lambda name: False).status == "ok"


def test_retrieval_models_missing_in_full_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PINOCCHIO_RETRIEVAL", "full")
    check = sc.check_retrieval_models(lambda name: "bge" in name)
    assert check.status == "warn"
    assert "ms-marco" in check.message and "bge" not in check.message


def test_retrieval_models_cached(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PINOCCHIO_RETRIEVAL", "full")
    assert sc.check_retrieval_models(lambda name: True).status == "ok"


def test_data_dir_writable(monkeypatch: pytest.MonkeyPatch, tmp_path) -> None:  # noqa: ANN001
    monkeypatch.setenv("PINOCCHIO_DATA_DIR", str(tmp_path / "d"))
    assert sc.check_data_dir().status == "ok"
    assert list((tmp_path / "d").iterdir()) == []  # the test file is cleaned up


def test_run_checks_ready_only_without_failures(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("PINOCCHIO_LLM_BASE_URL", "LLM_BASE_URL", "PINOCCHIO_LLM_PROVIDER",
                 "NVIDIA_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    from pinocchio.web import auth

    monkeypatch.setattr(auth, "resolve_token", lambda: None)
    result = sc.run_checks(_no_network)
    keys = [c["key"] for c in result["checks"]]
    assert keys == ["env", "model", "github", "github_sign_in", "tokenizer", "retrieval", "data"]
    assert result["ready"] is False  # no model


def test_setup_route_is_where_the_website_calls_it() -> None:
    """The page's api() prefixes /api/portal (found 9 Dec 2026: the route was at /api/setup and
    the page got 404). Check both that the route exists there and that the page asks for it."""
    from pathlib import Path

    from fastapi.testclient import TestClient

    from pinocchio.web.app import app

    assert TestClient(app).get("/api/portal/setup/check").status_code == 401  # exists, needs sign-in
    page = (Path(__file__).resolve().parents[2] / "src/pinocchio/web/static/site.html").read_text(encoding="utf-8")
    assert 'fetch("/api/portal"+path' in page
    assert 'api("/setup/check")' in page
