"""The Gemini client, against a fake Google server — no key, no network, no cost."""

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
from pinocchio.jury.llm.gemini import (
    GeminiClient,
    resolve_api_key,
    resolve_fallbacks,
    resolve_model,
)

SCHEMA = {"type": "object", "properties": {"verdict": {"type": "string"}}, "required": ["verdict"]}


def _answer(
    text: str = '{"verdict": "SUPPORTS"}',
    *,
    finish: str = "STOP",
    thought: str | None = "I should look at the diff first.",
) -> dict[str, Any]:
    parts: list[dict[str, Any]] = []
    if thought is not None:
        parts.append({"text": thought, "thought": True})
    parts.append({"text": text})
    return {
        "candidates": [{"content": {"role": "model", "parts": parts}, "finishReason": finish}],
        "usageMetadata": {
            "promptTokenCount": 1200,
            "candidatesTokenCount": 85,
            "thoughtsTokenCount": 400,
            "totalTokenCount": 1685,
        },
        "modelVersion": "gemini-3.8-flash",
    }


class Google:
    """Records requests; answers from a list (last answer repeats)."""

    def __init__(self, *answers: httpx.Response) -> None:
        self.answers = list(answers)
        self.requests: list[httpx.Request] = []
        self.sleeps: list[float] = []

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        return self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]

    def client(self, **kwargs: Any) -> GeminiClient:
        return GeminiClient(
            "AIza-test-key",
            transport=httpx.MockTransport(self.handle),
            sleep=self.sleeps.append,
            **kwargs,
        )

    def body(self, index: int = 0) -> dict[str, Any]:
        return dict(json.loads(self.requests[index].content))


def test_request_has_the_documented_shape() -> None:
    google = Google(httpx.Response(200, json=_answer()))
    google.client().generate_json("rules", "evidence", SCHEMA)
    request = google.requests[0]
    assert request.url.path == "/v1beta/models/gemini-3.8-flash:generateContent"
    assert request.headers["x-goog-api-key"] == "AIza-test-key"
    assert "key=" not in str(request.url)  # the key never travels in the URL
    body = google.body()
    assert body["systemInstruction"] == {"parts": [{"text": "rules"}]}
    assert body["contents"] == [{"role": "user", "parts": [{"text": "evidence"}]}]
    config = body["generationConfig"]
    assert config["responseMimeType"] == "application/json"
    assert config["responseJsonSchema"] == SCHEMA
    assert config["thinkingConfig"] == {"thinkingLevel": "medium"}  # lowercase, as required
    assert "temperature" not in config


def test_thinking_off_sends_no_thinking_config() -> None:
    google = Google(httpx.Response(200, json=_answer()))
    google.client(thinking="off").generate_json("s", "p", SCHEMA)
    assert "thinkingConfig" not in google.body()["generationConfig"]


def test_unknown_thinking_level_is_refused() -> None:
    with pytest.raises(ValueError, match="thinking"):
        GeminiClient("k", thinking="minimal")


def test_answer_is_parsed_and_thoughts_are_left_out() -> None:
    google = Google(httpx.Response(200, json=_answer()))
    response = google.client().generate_json("s", "p", SCHEMA)
    assert response.data == {"verdict": "SUPPORTS"}
    assert response.text == '{"verdict": "SUPPORTS"}'
    assert (response.prompt_tokens, response.output_tokens) == (1200, 85)
    assert (response.thinking_tokens, response.total_tokens) == (400, 1685)
    assert response.model == "gemini-3.8-flash"
    assert response.tokens == {"prompt": 1200, "output": 85, "thinking": 400, "total": 1685}
    assert response.usage["thoughtsTokenCount"] == 400  # Google's own report kept verbatim


def test_json_wrapped_in_a_code_fence_is_accepted() -> None:
    fenced = '```json\n{"verdict": "AGAINST"}\n```'
    google = Google(httpx.Response(200, json=_answer(fenced)))
    assert google.client().generate_json("s", "p", SCHEMA).data == {"verdict": "AGAINST"}


def test_cut_off_answer_is_refused_but_its_cost_is_kept() -> None:
    google = Google(httpx.Response(200, json=_answer('{"verd', finish="MAX_TOKENS")))
    with pytest.raises(LLMBadOutput, match="MAX_TOKENS") as caught:
        google.client().generate_json("s", "p", SCHEMA)
    assert caught.value.usage["total"] == 1685


def test_not_json_is_refused() -> None:
    google = Google(httpx.Response(200, json=_answer("Sure! The patch looks fine.")))
    with pytest.raises(LLMBadOutput, match="not valid JSON"):
        google.client().generate_json("s", "p", SCHEMA)


def test_blocked_prompt_is_refused() -> None:
    google = Google(httpx.Response(200, json={"promptFeedback": {"blockReason": "SAFETY"}}))
    with pytest.raises(LLMBadOutput, match="SAFETY"):
        google.client().generate_json("s", "p", SCHEMA)


def test_bad_key() -> None:
    body = {"error": {"code": 400, "message": "API key not valid. Please pass a valid API key."}}
    google = Google(httpx.Response(400, json=body))
    with pytest.raises(LLMAuthError, match="aistudio"):
        google.client().generate_json("s", "p", SCHEMA)


def test_unknown_model_points_to_llm_models() -> None:
    google = Google(httpx.Response(404, json={"error": {"message": "models/x is not found"}}))
    with pytest.raises(LLMRequestFailed, match="pinocchio llm-models"):
        google.client(model="x").generate_json("s", "p", SCHEMA)


def test_other_400_keeps_googles_reason() -> None:
    body = {"error": {"message": 'Invalid JSON payload received. Unknown name "foo"'}}
    google = Google(httpx.Response(400, json=body))
    with pytest.raises(LLMRequestFailed, match="Unknown name"):
        google.client().generate_json("s", "p", SCHEMA)


def test_rate_limit_waits_as_told_then_succeeds() -> None:
    busy = {"error": {"message": "Quota exceeded", "details": [{"retryDelay": "17s"}]}}
    google = Google(httpx.Response(429, json=busy), httpx.Response(200, json=_answer()))
    google.client().generate_json("s", "p", SCHEMA)
    assert google.sleeps == [17.0]


def test_rate_limit_that_never_clears() -> None:
    google = Google(httpx.Response(429, json={"error": {"message": "Quota exceeded"}}))
    with pytest.raises(LLMQuotaError, match="Wait a minute"):
        google.client().generate_json("s", "p", SCHEMA)
    assert len(google.requests) == 5  # last model: first try + 4 patient retries


def test_overloaded_server_is_retried() -> None:
    google = Google(httpx.Response(503, text="overloaded"), httpx.Response(200, json=_answer()))
    assert google.client().generate_json("s", "p", SCHEMA).data["verdict"] == "SUPPORTS"


def test_key_comes_from_the_environment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    with pytest.raises(LLMKeyMissing, match="setx GEMINI_API_KEY"):
        resolve_api_key()
    monkeypatch.setenv("GOOGLE_API_KEY", " fallback ")
    assert resolve_api_key() == "fallback"
    monkeypatch.setenv("GEMINI_API_KEY", "primary")
    assert resolve_api_key() == "primary"


def test_model_choice(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("PINOCCHIO_GEMINI_MODEL", raising=False)
    assert resolve_model(None) == "gemini-3.8-flash"
    monkeypatch.setenv("PINOCCHIO_GEMINI_MODEL", "gemini-3.1-flash-lite")
    assert resolve_model(None) == "gemini-3.1-flash-lite"
    assert resolve_model("gemini-3.7-flash") == "gemini-3.7-flash"


def test_list_models_keeps_only_text_models_and_follows_pages() -> None:
    first = {
        "models": [
            {"name": "models/gemini-3.8-flash", "supportedGenerationMethods": ["generateContent"]},
            {"name": "models/embedding", "supportedGenerationMethods": ["embedContent"]},
        ],
        "nextPageToken": "page2",
    }
    lite = {
        "name": "models/gemini-3.1-flash-lite",
        "supportedGenerationMethods": ["generateContent"],
    }
    second = {"models": [lite]}
    google = Google(httpx.Response(200, json=first), httpx.Response(200, json=second))
    names = [m["name"] for m in google.client().list_models()]
    assert names == ["models/gemini-3.8-flash", "models/gemini-3.1-flash-lite"]
    assert google.requests[1].url.params["pageToken"] == "page2"


# -- busy models: fall back (first live run, 2026-10-05: gemini-3.8-flash gave HTTP 503) --

BUSY = {"error": {"code": 503, "message": "This model is currently experiencing high demand."}}


class ByModel(Google):
    """Answers per model: the URL path names the model."""

    def __init__(self, replies: dict[str, httpx.Response]) -> None:
        super().__init__(httpx.Response(500))
        self.replies = replies

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        model = request.url.path.split("/models/", 1)[1].split(":", 1)[0]
        return self.replies[model]

    def models_called(self) -> list[str]:
        return [r.url.path.split("/models/", 1)[1].split(":", 1)[0] for r in self.requests]


def test_busy_model_falls_back_and_says_so() -> None:
    google = ByModel(
        {
            "gemini-3.8-flash": httpx.Response(503, json=BUSY),
            "gemini-3.7-flash": httpx.Response(
                200, json={**_answer(), "modelVersion": "gemini-3.7-flash"}
            ),
        }
    )
    client = google.client(fallbacks=("gemini-3.7-flash",))
    response = client.generate_json("s", "p", SCHEMA)
    assert response.model == "gemini-3.7-flash"
    assert response.fallback_from == ("gemini-3.8-flash (busy, HTTP 503)",)
    assert google.models_called() == ["gemini-3.8-flash"] * 3 + ["gemini-3.7-flash"]
    assert sum(google.sleeps) <= 3  # short retries before giving up on a busy model


def test_quota_with_a_long_wait_falls_back_at_once() -> None:
    quota = {"error": {"message": "Quota exceeded", "details": [{"retryDelay": "45s"}]}}
    google = ByModel(
        {
            "gemini-3.8-flash": httpx.Response(429, json=quota),
            "gemini-3.7-flash": httpx.Response(200, json=_answer()),
        }
    )
    google.client(fallbacks=("gemini-3.7-flash",)).generate_json("s", "p", SCHEMA)
    assert google.sleeps == []  # did not sit out 45 seconds when another model was free


def test_everything_busy_is_one_clear_error() -> None:
    google = ByModel(
        {
            "gemini-3.8-flash": httpx.Response(503, json=BUSY),
            "gemini-3.7-flash": httpx.Response(503, json=BUSY),
        }
    )
    with pytest.raises(
        LLMUnavailable,
        match=r"gemini-3\.8-flash \(busy, HTTP 503\), gemini-3\.7-flash \(busy, HTTP 503\), "
        r"gemini-3\.8-flash again after waiting",
    ):
        google.client(fallbacks=("gemini-3.7-flash",)).generate_json("s", "p", SCHEMA)


def test_bad_request_does_not_fall_back() -> None:
    """A 400 means OUR request is wrong; another model would reject it too."""
    bad = httpx.Response(400, json={"error": {"message": "Unknown name"}})
    google = ByModel(
        {"gemini-3.8-flash": bad, "gemini-3.7-flash": httpx.Response(200, json=_answer())}
    )
    with pytest.raises(LLMRequestFailed, match="Unknown name"):
        google.client(fallbacks=("gemini-3.7-flash",)).generate_json("s", "p", SCHEMA)
    assert google.models_called() == ["gemini-3.8-flash"]


def test_fallback_the_key_cannot_use_is_skipped() -> None:
    google = ByModel(
        {
            "gemini-3.8-flash": httpx.Response(503, json=BUSY),
            "gemini-3.7-flash": httpx.Response(404, json={"error": {"message": "not found"}}),
            "gemini-3.5-flash": httpx.Response(200, json=_answer()),
        }
    )
    client = google.client(fallbacks=("gemini-3.7-flash", "gemini-3.5-flash"))
    response = client.generate_json("s", "p", SCHEMA)
    assert response.fallback_from == (
        "gemini-3.8-flash (busy, HTTP 503)",
        "gemini-3.7-flash (not hosted, HTTP 404)",
    )


def test_fallback_list(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("PINOCCHIO_GEMINI_FALLBACKS", raising=False)
    assert resolve_fallbacks("gemini-3.8-flash") == ("gemini-3.7-flash", "gemini-3.5-flash")
    assert resolve_fallbacks("gemini-3.7-flash") == ("gemini-3.5-flash",)  # never itself
    assert resolve_fallbacks("gemini-3.8-flash", enabled=False) == ()
    monkeypatch.setenv("PINOCCHIO_GEMINI_FALLBACKS", "gemini-3.1-flash-lite, gemini-3.1-flash-lite")
    assert resolve_fallbacks("gemini-3.8-flash") == ("gemini-3.1-flash-lite",)


def test_last_model_waits_longer_for_an_overload_to_pass() -> None:
    """Real case (5-6 Oct 2026): free endpoints answered 503 for minutes at a time."""
    busy = httpx.Response(503, json=BUSY)
    google = Google(busy, busy, busy, busy, httpx.Response(200, json=_answer()))
    google.client().generate_json("s", "p", SCHEMA)  # no fallbacks: this is the last model
    assert google.sleeps == [5.0, 10.0, 20.0, 40.0]
