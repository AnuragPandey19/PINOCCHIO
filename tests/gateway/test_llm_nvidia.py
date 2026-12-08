"""The NVIDIA (OpenAI-style) client, against a fake server — no key, no network."""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest

from pinocchio.core.errors import (
    LLMAuthError,
    LLMBadOutput,
    LLMKeyMissing,
    LLMQuotaError,
    LLMRequestFailed,
    LLMUnavailable,
)
from pinocchio.jury.llm.base import extract_json_object
from pinocchio.jury.llm.nvidia import NvidiaClient, resolve_api_key, resolve_fallbacks

SCHEMA = {"type": "object", "properties": {"verdict": {"type": "string"}}, "required": ["verdict"]}


def _reply(content: str, *, finish: str = "stop", reasoning: int | None = 300) -> dict[str, Any]:
    usage: dict[str, Any] = {"prompt_tokens": 1000, "completion_tokens": 400, "total_tokens": 1400}
    if reasoning is not None:
        usage["completion_tokens_details"] = {"reasoning_tokens": reasoning}
    return {
        "model": "openai/gpt-oss-120b",
        "choices": [
            {"message": {"role": "assistant", "content": content}, "finish_reason": finish}
        ],
        "usage": usage,
    }


class Server:
    def __init__(self, *answers: httpx.Response) -> None:
        self.answers = list(answers)
        self.requests: list[httpx.Request] = []
        self.sleeps: list[float] = []

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]

    def client(self, **kwargs: Any) -> NvidiaClient:
        return NvidiaClient(
            "nvapi-test", transport=httpx.MockTransport(self.handle), sleep=self.sleeps.append,
            **kwargs,
        )  # fmt: skip

    def body(self, i: int = 0) -> dict[str, Any]:
        return dict(json.loads(self.requests[i].content))


def test_request_shape() -> None:
    server = Server(httpx.Response(200, json=_reply('{"verdict": "SUPPORTS"}')))
    server.client().generate_json("rules", "evidence", SCHEMA)
    request = server.requests[0]
    assert str(request.url) == "https://integrate.api.nvidia.com/v1/chat/completions"
    assert request.headers["authorization"] == "Bearer nvapi-test"
    body = server.body()
    assert body["model"] == "nvidia/nemotron-3-ultra-550b-a55b"
    assert body["messages"][0]["role"] == "system"
    assert body["messages"][0]["content"].startswith("rules")
    assert '"required"' in body["messages"][0]["content"]  # the schema is spelled out in words
    assert body["messages"][1] == {"role": "user", "content": "evidence"}
    assert "response_format" not in body  # not every hosted model accepts it (HTTP 400)
    assert body["chat_template_kwargs"] == {"enable_thinking": True}  # NVIDIA's own example
    assert (body["temperature"], body["top_p"]) == (1, 0.95)


def test_nemotron_thinking_off() -> None:
    server = Server(httpx.Response(200, json=_reply('{"verdict": "SUPPORTS"}')))
    client = server.client(thinking="off")
    client.generate_json("s", "p", SCHEMA)
    body = server.body()
    assert body["chat_template_kwargs"] == {"enable_thinking": False}
    assert body["temperature"] == 0 and "top_p" not in body
    assert client.thinking == "off"


def test_other_models_get_no_nemotron_fields() -> None:
    server = Server(httpx.Response(200, json=_reply('{"verdict": "SUPPORTS"}')))
    client = server.client(model="openai/gpt-oss-120b")
    client.generate_json("s", "p", SCHEMA)
    body = server.body()
    assert "chat_template_kwargs" not in body
    assert body["temperature"] == 0
    assert client.thinking == "model default"


def test_answer_and_tokens_are_normalised() -> None:
    server = Server(httpx.Response(200, json=_reply('{"verdict": "AGAINST"}')))
    response = server.client().generate_json("s", "p", SCHEMA)
    assert response.data == {"verdict": "AGAINST"}
    assert response.tokens == {"prompt": 1000, "output": 100, "thinking": 300, "total": 1400}


def test_thinking_and_chatter_around_the_json_are_ignored() -> None:
    content = (
        "<think>Let me look at the diff.</think>\nSure! Here it is:\n"
        '```json\n{"verdict": "UNCLEAR"}\n```'
    )
    server = Server(httpx.Response(200, json=_reply(content, reasoning=None)))
    response = server.client().generate_json("s", "p", SCHEMA)
    assert response.data == {"verdict": "UNCLEAR"}
    assert response.tokens["thinking"] == 0


def test_one_correction_round_when_no_json_came_back() -> None:
    server = Server(
        httpx.Response(200, json=_reply("I think the patch is fine.")),
        httpx.Response(200, json=_reply('{"verdict": "SUPPORTS"}')),
    )
    response = server.client().generate_json("s", "p", SCHEMA)
    assert response.data == {"verdict": "SUPPORTS"}
    assert len(server.requests) == 2
    retry = server.body(1)["messages"]
    assert retry[-2] == {"role": "assistant", "content": "I think the patch is fine."}
    assert "ONLY the JSON object" in retry[-1]["content"]
    assert response.tokens["total"] == 2800  # both calls are paid for and counted


def test_still_no_json_after_correction_is_reported_with_both_costs() -> None:
    server = Server(httpx.Response(200, json=_reply("no idea")))
    with pytest.raises(LLMBadOutput, match="also after one correction") as caught:
        server.client().generate_json("s", "p", SCHEMA)
    assert caught.value.usage["total"] == 2800


def test_cut_off_answer_is_not_retried() -> None:
    server = Server(httpx.Response(200, json=_reply('{"verd', finish="length")))
    with pytest.raises(LLMBadOutput, match="length"):
        server.client().generate_json("s", "p", SCHEMA)
    assert len(server.requests) == 1


def test_bad_key() -> None:
    server = Server(httpx.Response(401, json={"detail": "Authentication failed"}))
    with pytest.raises(LLMAuthError, match="build.nvidia.com"):
        server.client().generate_json("s", "p", SCHEMA)


def test_model_not_hosted_points_to_ping() -> None:
    server = Server(httpx.Response(404, json={"detail": "Function not found"}))
    with pytest.raises(LLMRequestFailed, match="llm-ping"):
        server.client().generate_json("s", "p", SCHEMA)


def test_rate_limit_respects_retry_after_then_gives_up() -> None:
    server = Server(httpx.Response(429, headers={"retry-after": "3"}, json={"detail": "Too many"}))
    with pytest.raises(LLMQuotaError):
        server.client().generate_json("s", "p", SCHEMA)
    assert server.sleeps == [3.0, 3.0, 3.0, 3.0]  # last model: 4 patient retries


def test_busy_model_falls_back() -> None:
    class ByModel(Server):
        def handle(self, request: httpx.Request) -> httpx.Response:
            self.requests.append(request)
            if json.loads(request.content)["model"] == "nvidia/nemotron-3-ultra-550b-a55b":
                return httpx.Response(503, json={"detail": "overloaded"})
            return httpx.Response(200, json=_reply('{"verdict": "SUPPORTS"}'))

    server = ByModel(httpx.Response(500))
    client = server.client(fallbacks=("openai/gpt-oss-120b",))
    response = client.generate_json("s", "p", SCHEMA)
    assert response.fallback_from == ("nvidia/nemotron-3-ultra-550b-a55b (busy, HTTP 503)",)


def test_every_model_busy() -> None:
    server = Server(httpx.Response(503, json={"detail": "overloaded"}))
    with pytest.raises(LLMUnavailable, match="every NVIDIA model"):
        server.client(fallbacks=("deepseek-ai/deepseek-v3.1",)).generate_json("s", "p", SCHEMA)


def test_list_models() -> None:
    server = Server(httpx.Response(200, json={"data": [{"id": "meta/llama-3.3-70b-instruct"}]}))
    assert server.client().list_models() == [{"id": "meta/llama-3.3-70b-instruct"}]
    assert server.requests[0].url.path == "/v1/models"


def test_key_and_fallbacks(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("NVIDIA_API_KEY", raising=False)
    with pytest.raises(LLMKeyMissing, match="setx NVIDIA_API_KEY"):
        resolve_api_key()
    monkeypatch.setenv("NVIDIA_API_KEY", "nvapi-x")
    assert resolve_api_key() == "nvapi-x"
    monkeypatch.delenv("PINOCCHIO_NVIDIA_FALLBACKS", raising=False)
    assert resolve_fallbacks("nvidia/nemotron-3-ultra-550b-a55b") == ()  # all guesses were dead
    monkeypatch.setenv("PINOCCHIO_NVIDIA_FALLBACKS", "a/b, c/d")
    assert resolve_fallbacks("nvidia/nemotron-3-ultra-550b-a55b") == ("a/b", "c/d")


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ('{"a": 1}', {"a": 1}),
        ('```json\n{"a": 1}\n```', {"a": 1}),
        ('Here you go: {"a": {"b": 2}} hope it helps', {"a": {"b": 2}}),
        ("[1, 2]", None),
        ("nothing here", None),
        ('{broken {"a": 1}', {"a": 1}),
    ],
)
def test_extract_json_object(text: str, expected: dict[str, Any] | None) -> None:
    assert extract_json_object(text) == expected


def _by_model(replies: dict[str, httpx.Response]) -> Server:
    class ByModel(Server):
        def handle(self, request: httpx.Request) -> httpx.Response:
            self.requests.append(request)
            return replies[json.loads(request.content)["model"]]

    return ByModel(httpx.Response(500))


EOL = {"detail": "The model 'openai/gpt-oss-120b' has reached its end of life on "
       "2026-09-03T08:00:00Z and is no longer available."}  # fmt: skip


def test_retired_model_is_skipped_wherever_it_is() -> None:
    """Real case (6 Oct 2026): NVIDIA retired openai/gpt-oss-120b; the run must go on."""
    server = _by_model(
        {
            "nvidia/nemotron-3-ultra-550b-a55b": httpx.Response(503, json={"detail": "busy"}),
            "openai/gpt-oss-120b": httpx.Response(410, json=EOL),
            "deepseek-ai/deepseek-v3.1": httpx.Response(
                200, json=_reply('{"verdict": "SUPPORTS"}')
            ),
        }
    )
    client = server.client(fallbacks=("openai/gpt-oss-120b", "deepseek-ai/deepseek-v3.1"))
    response = client.generate_json("s", "p", SCHEMA)
    assert response.fallback_from == (
        "nvidia/nemotron-3-ultra-550b-a55b (busy, HTTP 503)",
        "openai/gpt-oss-120b (retired)",
    )


def test_end_of_life_message_counts_as_retired_even_with_another_status() -> None:
    server = _by_model(
        {
            "openai/gpt-oss-120b": httpx.Response(400, json=EOL),
            "deepseek-ai/deepseek-v3.1": httpx.Response(200, json=_reply('{"verdict": "UNCLEAR"}')),
        }
    )
    client = server.client(model="openai/gpt-oss-120b", fallbacks=("deepseek-ai/deepseek-v3.1",))
    assert client.generate_json("s", "p", SCHEMA).fallback_from == (
        "openai/gpt-oss-120b (retired)",
    )


def test_error_after_skips_names_the_skipped_models() -> None:
    server = _by_model(
        {
            "nvidia/nemotron-3-ultra-550b-a55b": httpx.Response(503, json={"detail": "busy"}),
            "deepseek-ai/deepseek-v3.1": httpx.Response(400, json={"detail": "bad field"}),
        }
    )
    client = server.client(fallbacks=("deepseek-ai/deepseek-v3.1",))
    with pytest.raises(
        LLMRequestFailed,
        match=r"tried before it: nvidia/nemotron-3-ultra-550b-a55b \(busy, HTTP 503\)",
    ):
        client.generate_json("s", "p", SCHEMA)


def test_tests_cannot_reach_the_real_network() -> None:
    """The safety net in tests/conftest.py itself."""
    with pytest.raises(RuntimeError, match="must not use the real network"):
        NvidiaClient("nvapi-x", max_retries=0).generate_json("s", "p", SCHEMA)


def test_busy_main_model_is_waited_for_when_every_fallback_is_dead() -> None:
    """Real case (6 Oct 2026): Nemotron busy, deepseek-v3.1 404, llama-3.3 retired.
    The old code gave up without ever waiting for the one model that was alive."""
    calls = {"n": 0}

    class Real(Server):
        def handle(self, request: httpx.Request) -> httpx.Response:
            self.requests.append(request)
            model = json.loads(request.content)["model"]
            if model == "deepseek-ai/deepseek-v3.1":
                return httpx.Response(404, json={"detail": "Function not found"})
            if model == "meta/llama-3.3-70b-instruct":
                return httpx.Response(410, json={"detail": "reached its end of life"})
            calls["n"] += 1
            if calls["n"] <= 4:  # busy for the quick pass and the first patient retry
                return httpx.Response(503, json={"detail": "Service temporarily overloaded"})
            return httpx.Response(200, json=_reply('{"verdict": "SUPPORTS"}'))

    server = Real(httpx.Response(500))
    client = server.client(fallbacks=("deepseek-ai/deepseek-v3.1", "meta/llama-3.3-70b-instruct"))
    response = client.generate_json("s", "p", SCHEMA)
    assert response.data == {"verdict": "SUPPORTS"}
    assert response.fallback_from == (
        "nvidia/nemotron-3-ultra-550b-a55b (busy, HTTP 503)",
        "deepseek-ai/deepseek-v3.1 (not hosted, HTTP 404)",
        "meta/llama-3.3-70b-instruct (retired)",
        "waited for nvidia/nemotron-3-ultra-550b-a55b",
    )
    assert server.sleeps[-1] == 5.0  # the patient pass waited before it answered


def test_nothing_alive_at_all() -> None:
    server = _by_model(
        {
            "nvidia/nemotron-3-ultra-550b-a55b": httpx.Response(410, json=EOL),
            "deepseek-ai/deepseek-v3.1": httpx.Response(404, json={"detail": "nope"}),
        }
    )
    client = server.client(fallbacks=("deepseek-ai/deepseek-v3.1",))
    with pytest.raises(LLMUnavailable, match="no NVIDIA model is available"):
        client.generate_json("s", "p", SCHEMA)
