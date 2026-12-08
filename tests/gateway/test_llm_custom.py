"""Your own model server (`llm/custom.py`), the provider choice (`llm/factory.py`)
and the jury adapter (`llm/jury_adapter.py`) - all against fake servers."""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest

from pinocchio.core.errors import LLMAuthError, LLMKeyMissing, LLMRequestFailed
from pinocchio.jury.engine import EvidenceJuryEngine
from pinocchio.jury.llm import custom, factory
from pinocchio.jury.llm.custom import CustomClient
from pinocchio.jury.llm.jury_adapter import JuryLLM

ROLES = ("intent", "correctness", "overfitting", "edge_case")


def _chat(content: str, usage: dict[str, Any] | None = None, model: str = "qwen3-14b") -> dict[str, Any]:
    body: dict[str, Any] = {
        "model": model,
        "choices": [{"message": {"content": content}, "finish_reason": "stop"}],
    }
    if usage is not None:
        body["usage"] = usage
    return body


def _client(handler: Any, **kwargs: Any) -> CustomClient:
    return CustomClient(
        "secret-key",
        base_url="https://llm.example.com/v1",
        model="qwen3-14b",
        transport=httpx.MockTransport(handler),
        sleep=lambda _s: None,
        **kwargs,
    )


class TestSettings:
    def test_base_url_is_required(self) -> None:
        with pytest.raises(LLMKeyMissing, match="PINOCCHIO_LLM_BASE_URL"):
            custom.resolve_base_url()

    def test_model_is_required(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("PINOCCHIO_LLM_BASE_URL", "https://llm.example.com/v1")
        with pytest.raises(LLMKeyMissing, match="PINOCCHIO_LLM_MODEL"):
            custom.from_environment()

    def test_chat_completions_suffix_is_trimmed(self) -> None:
        assert custom.normalise_base_url("https://x.dev/v1/chat/completions/") == "https://x.dev/v1"

    def test_no_v1_is_guessed(self) -> None:
        assert custom.normalise_base_url("https://x.dev") == "https://x.dev"

    def test_url_without_scheme_is_refused(self) -> None:
        with pytest.raises(LLMKeyMissing, match="http"):
            custom.normalise_base_url("x.dev/v1")

    def test_short_env_names_also_work(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("LLM_BASE_URL", "https://llm.example.com/v1")
        monkeypatch.setenv("LLM_API_KEY", "k")
        monkeypatch.setenv("LLM_MODEL", "m")
        client = custom.from_environment()
        assert client.name == "m"

    def test_missing_key_is_allowed_for_local_servers(self) -> None:
        assert custom.resolve_api_key() == custom.NO_KEY


class TestFactory:
    def test_nothing_configured_means_no_model(self) -> None:
        assert factory.resolve_provider() is None
        assert factory.build_model() is None

    def test_own_server_wins_in_auto(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("NVIDIA_API_KEY", "nvapi-x")
        monkeypatch.setenv("PINOCCHIO_LLM_BASE_URL", "https://llm.example.com/v1")
        assert factory.resolve_provider() == "custom"

    def test_off_switches_the_model_off(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("PINOCCHIO_LLM_BASE_URL", "https://llm.example.com/v1")
        monkeypatch.setenv("PINOCCHIO_LLM_PROVIDER", "off")
        assert factory.build_model() is None

    def test_unknown_provider_is_refused(self) -> None:
        with pytest.raises(Exception, match="unknown provider"):
            factory.resolve_provider("openai-ish")


class TestCustomClient:
    def test_sends_openai_request_with_key_and_reads_usage(self) -> None:
        seen: dict[str, Any] = {}

        def handler(request: httpx.Request) -> httpx.Response:
            seen["url"] = str(request.url)
            seen["auth"] = request.headers["authorization"]
            seen["body"] = json.loads(request.content)
            return httpx.Response(
                200,
                json=_chat(
                    '{"verdict_signal": "SUPPORT"}',
                    {"prompt_tokens": 120, "completion_tokens": 30, "total_tokens": 150},
                ),
            )

        response = _client(handler).generate_json("sys", "judge this", {"type": "object"})
        assert seen["url"] == "https://llm.example.com/v1/chat/completions"
        assert seen["auth"] == "Bearer secret-key"
        assert seen["body"]["model"] == "qwen3-14b"
        assert response.data == {"verdict_signal": "SUPPORT"}
        assert response.tokens == {"prompt": 120, "output": 30, "thinking": 0, "total": 150}

    def test_think_block_is_removed_before_parsing(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json=_chat('<think>hmm</think>{"ok": true}'))

        assert _client(handler).generate_json("s", "p", {}).data == {"ok": True}

    def test_missing_usage_stays_missing_not_estimated(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(200, json=_chat('{"ok": true}', usage=None))

        assert _client(handler).generate_json("s", "p", {}).total_tokens is None

    def test_bad_key_names_the_setting(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(401, json={"error": {"message": "invalid key"}})

        with pytest.raises(LLMAuthError, match="PINOCCHIO_LLM_API_KEY"):
            _client(handler).generate_json("s", "p", {})

    def test_wrong_path_names_the_base_url(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(404, json={"error": {"message": "no route"}})

        with pytest.raises(LLMRequestFailed, match="PINOCCHIO_LLM_BASE_URL"):
            _client(handler).generate_json("s", "p", {})


def _consolidated_answer() -> str:
    return json.dumps(
        {
            role: {
                "verdict_signal": "OPPOSE" if role == "overfitting" else "SUPPORT",
                "confidence": 0.8,
                "reasoning_summary": f"{role} view",
                "claims": [],
                "evidence_refs": [],
            }
            for role in ROLES
        }
    )


class TestJuryAdapter:
    def test_jury_uses_the_model_and_records_real_tokens(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                json=_chat(
                    _consolidated_answer(),
                    {"prompt_tokens": 900, "completion_tokens": 103, "total_tokens": 1003},
                    model="qwen3-14b-q4",
                ),
            )

        llm = JuryLLM(model=_client(handler), provider="custom")
        engine = EvidenceJuryEngine(llm_callable=llm, provider="custom", actual_model=llm.name)
        report = engine.evaluate_patch(
            patch_diff="--- a/x.py\n+++ b/x.py\n@@ -1 +1 @@\n-a\n+b\n",
            evidence_pool={"x.py::f": "def f():\n    return 1\n"},
            ci_status="UNKNOWN",
        )
        model_opinions = [o for o in report.opinions if not o.is_fallback]
        assert len(model_opinions) == 4
        assert sum(o.tokens_used for o in model_opinions) == 1003
        assert {o.model_name for o in model_opinions} == {"qwen3-14b-q4"}
        summary = llm.summary()
        assert summary["calls"] == 1 and summary["total_tokens"] == 1003
        assert summary["models_used"] == ["qwen3-14b-q4"]

    def test_failed_call_is_logged_and_jury_falls_back_to_rules(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(401, json={"error": {"message": "nope"}})

        llm = JuryLLM(model=_client(handler), provider="custom")
        engine = EvidenceJuryEngine(llm_callable=llm, provider="custom", actual_model=llm.name)
        report = engine.evaluate_patch(
            patch_diff="--- a/x.py\n+++ b/x.py\n@@ -1 +1 @@\n-a\n+b\n", ci_status="UNKNOWN"
        )
        assert llm.summary()["failed_calls"] >= 1
        assert all(o.is_fallback for o in report.opinions if o.role.value != "EVIDENCE_GROUNDING")


class TestSlowLocalServerSettings:
    """Measured on a laptop: 270 s per jury answer. Defaults must not give up or double-load."""

    def _env(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setenv("PINOCCHIO_LLM_BASE_URL", "https://llm.example.com/v1")
        monkeypatch.setenv("PINOCCHIO_LLM_MODEL", "m")

    def test_defaults_wait_long_and_do_not_retry(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self._env(monkeypatch)
        client = custom.from_environment()
        assert client._timeout == 600.0 and client._max_retries == 0 and client._max_tokens == 6144

    def test_settings_are_read_from_env(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self._env(monkeypatch)
        monkeypatch.setenv("PINOCCHIO_LLM_TIMEOUT", "900")
        monkeypatch.setenv("PINOCCHIO_LLM_MAX_TOKENS", "2048")
        client = custom.from_environment()
        assert client._timeout == 900.0 and client._max_tokens == 2048

    def test_bad_number_is_refused(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self._env(monkeypatch)
        monkeypatch.setenv("PINOCCHIO_LLM_TIMEOUT", "ten minutes")
        with pytest.raises(LLMKeyMissing, match="PINOCCHIO_LLM_TIMEOUT"):
            custom.from_environment()

    def test_thinking_off_is_sent_to_the_server(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self._env(monkeypatch)
        monkeypatch.setenv("PINOCCHIO_LLM_THINKING", "off")
        seen: dict[str, Any] = {}

        def handler(request: httpx.Request) -> httpx.Response:
            seen.update(json.loads(request.content))
            return httpx.Response(200, json=_chat('{"ok": true}'))

        client = custom.from_environment(transport=httpx.MockTransport(handler))
        client.generate_json("s", "p", {})
        assert seen["chat_template_kwargs"] == {"enable_thinking": False}
        assert seen["messages"][-1]["content"].endswith("/no_think")
        assert not seen["messages"][0]["content"].endswith("/no_think")
        assert client.thinking == "off"

    def test_thinking_left_alone_by_default(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self._env(monkeypatch)
        seen: dict[str, Any] = {}

        def handler(request: httpx.Request) -> httpx.Response:
            seen.update(json.loads(request.content))
            return httpx.Response(200, json=_chat('{"ok": true}'))

        custom.from_environment(transport=httpx.MockTransport(handler)).generate_json("s", "p", {})
        assert "chat_template_kwargs" not in seen


def test_custom_server_gateway_errors_are_not_resent() -> None:
    """A 502/504 from the tunnel must not start a second copy of a request LM Studio is still running."""
    import httpx

    from pinocchio.jury.llm.custom import CustomClient

    sent: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(1)
        return httpx.Response(502, json={"error": "bad gateway"})

    client = CustomClient("k", base_url="http://x/v1", model="m", transport=httpx.MockTransport(handler),
                          max_retries=0, sleep=lambda s: None)
    try:
        client.generate_json("s", "hi", {"type": "object"})
    except Exception:
        pass
    assert len(sent) == 1
