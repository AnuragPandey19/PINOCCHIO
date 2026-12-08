"""NVIDIA's hosted models (build.nvidia.com): a second provider beside Gemini.

Owner: Anurag (`llm/`).

Why a second provider: on the first live runs (5 Oct 2026) every Gemini Flash model
answered HTTP 503 "high demand" — a known, sometimes day-long Google problem, and
not something a quota or a better key fixes. A demo must not depend on one
company's servers at one minute.

NVIDIA serves many open models through the same request format OpenAI uses
("chat completions"), so this client would also work for any other service with
that format by changing `base_url`:

    POST https://integrate.api.nvidia.com/v1/chat/completions
    Authorization: Bearer nvapi-...
    {"model": "nvidia/nemotron-3-ultra-550b-a55b",
     "messages": [{"role": "system", "content": "<rules + required JSON shape>"},
                  {"role": "user",   "content": "<the evidence>"}],
     "max_tokens": 16384,
     "chat_template_kwargs": {"enable_thinking": true},   # Nemotron models only
     "temperature": 1, "top_p": 0.95}

Thinking (Nemotron only): NVIDIA's own example for this model switches reasoning on
with `chat_template_kwargs.enable_thinking` and uses temperature 1, top_p 0.95 —
reasoning models tend to loop when forced to temperature 0. `--thinking off` turns
reasoning off and uses temperature 0. Other models get temperature 0 and no extra
field, because a field a model does not know can be rejected.

Two honest differences from Gemini, handled here:

1. **The JSON shape is requested in words, not enforced by the server.** Hosted
   models differ in which "structured output" options they accept, and an
   unsupported option is an HTTP 400. So the schema is written into the system
   message, the reply is searched for the JSON object, and if none is found the
   model is asked ONCE to correct itself. The shape is then checked by our own
   validator (`verifier/checks.conform`), exactly as for Gemini.
2. **Reasoning models may show their thinking** inside <think>...</think> before
   the answer; that part is removed before looking for the JSON.

Free tier (October 2026): about 40 requests per minute per model and a starting
balance of credits. Not every model in NVIDIA's catalogue is actually hosted —
`pinocchio llm-models --provider nvidia` and `pinocchio llm-ping --provider nvidia`
show what works for your key.
"""

from __future__ import annotations

import json
import os
import re
import time
from collections.abc import Callable
from typing import Any

import httpx

from pinocchio.core.errors import (
    LLMAuthError,
    LLMBadOutput,
    LLMKeyMissing,
    LLMQuotaError,
    LLMRequestFailed,
)
from pinocchio.jury.llm import base
from pinocchio.jury.llm.base import LLMResponse, extract_json_object, with_fallbacks

API_ROOT = "https://integrate.api.nvidia.com/v1"
DEFAULT_MODEL = "nvidia/nemotron-3-ultra-550b-a55b"
"""NVIDIA's own reasoning model, shown with a free API endpoint on build.nvidia.com
(seen on Anurag's account, 6 Oct 2026)."""
DEFAULT_FALLBACKS: tuple[str, ...] = ()
"""Empty on purpose. Every guessed fallback was dead when tried from Anurag's key on
6 Oct 2026: openai/gpt-oss-120b and meta/llama-3.3-70b-instruct were retired ("end
of life"), deepseek-ai/deepseek-v3.1 was not hosted (404). Add models that
`pinocchio llm-ping --provider nvidia --model NAME` confirms, with
PINOCCHIO_NVIDIA_FALLBACKS="a,b". With both keys set, `--provider auto` falls back
to Gemini instead."""
KEY_ENV = ("NVIDIA_API_KEY",)
MODEL_ENV = "PINOCCHIO_NVIDIA_MODEL"
FALLBACK_ENV = "PINOCCHIO_NVIDIA_FALLBACKS"

_RETRYABLE = frozenset({429, 500, 502, 503, 504})
_THINK = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)

JSON_RULE = """

Reply with ONE JSON object and nothing else — no explanation before or after it, no \
markdown. It must match this JSON Schema (every "required" key present, "enum" values \
copied exactly):
"""


def resolve_api_key() -> str:
    for var in KEY_ENV:
        value = os.environ.get(var, "").strip()
        if value:
            return value
    raise LLMKeyMissing(
        "no NVIDIA API key found. Get one at https://build.nvidia.com (profile -> API keys), "
        'then in PowerShell run:  setx NVIDIA_API_KEY "nvapi-..."  and open a NEW PowerShell '
        "window"
    )


def resolve_model(explicit: str | None) -> str:
    return explicit or os.environ.get(MODEL_ENV, "").strip() or DEFAULT_MODEL


def resolve_fallbacks(primary: str, *, enabled: bool = True) -> tuple[str, ...]:
    return base.resolve_fallbacks(primary, DEFAULT_FALLBACKS, FALLBACK_ENV, enabled=enabled)


class NvidiaClient:
    """Chat-completions client for NVIDIA's hosted models. Thread-safe like GeminiClient."""

    retryable_statuses: frozenset[int] = _RETRYABLE
    """HTTP statuses worth sending the same request again for (busy / overloaded)."""

    def __init__(
        self,
        api_key: str,
        *,
        model: str = DEFAULT_MODEL,
        fallbacks: tuple[str, ...] = (),
        base_url: str = API_ROOT,
        thinking: str = "medium",
        max_tokens: int = 16384,
        transport: httpx.BaseTransport | None = None,
        timeout: float = 180.0,
        max_retries: int = 2,
        sleep: Callable[[float], None] = time.sleep,
        patience: bool = True,
        provider: str = "NVIDIA",
    ) -> None:
        self._provider = provider
        """Name used in messages; `custom.CustomClient` reuses this class for any OpenAI-style API."""
        self._key = api_key
        self._model = model
        self._fallbacks = tuple(m for m in fallbacks if m != model)
        self._base_url = base_url
        self._thinking_on = thinking != "off"
        self._max_tokens = max_tokens
        self._transport = transport
        self._timeout = timeout
        self._max_retries = max_retries
        self._sleep = sleep
        self._patience = patience
        """False when another provider follows (ChainModel): don't wait long, hand over."""

    @property
    def name(self) -> str:
        return self._model

    @property
    def thinking(self) -> str:
        if not _is_nemotron(self._model):
            return "model default"
        return "on" if self._thinking_on else "off"

    def generate_json(self, system: str, prompt: str, schema: dict[str, Any]) -> LLMResponse:
        messages: list[dict[str, str]] = [
            {"role": "system", "content": system + JSON_RULE + json.dumps(schema, indent=1)},
            {"role": "user", "content": prompt},
        ]

        def one(model: str, patient: bool) -> LLMResponse:
            started = time.perf_counter()
            payload = self._chat(model, messages, patient)
            try:
                return parse_chat_response(payload, model, time.perf_counter() - started)
            except LLMBadOutput as first:
                if not first.raw or "stopped early" in first.problem:
                    raise
                # One correction round: show the model its reply and ask for the JSON only.
                retry = [
                    *messages,
                    {"role": "assistant", "content": first.raw},
                    {
                        "role": "user",
                        "content": "That reply did not contain one valid JSON object. Reply "
                        "again with ONLY the JSON object, matching the schema.",
                    },
                ]
                second = self._chat(model, retry, patient)
                try:
                    response = parse_chat_response(second, model, time.perf_counter() - started)
                except LLMBadOutput as again:
                    raise LLMBadOutput(
                        again.problem + " (also after one correction request)",
                        again.raw,
                        _add(first.usage, again.usage),
                    ) from again
                return LLMResponse(
                    data=response.data,
                    text=response.text,
                    model=response.model,
                    usage={"first_try": payload.get("usage"), "correction": second.get("usage")},
                    seconds=response.seconds,
                    finish_reason=response.finish_reason,
                    tokens=_add(first.usage, response.tokens),
                )

        return with_fallbacks(
            (self._model, *self._fallbacks), one, self._provider, patience=self._patience
        )

    def list_models(self) -> list[dict[str, Any]]:
        """Every model id in NVIDIA's catalogue (not all are hosted — use llm-ping to test one)."""
        body = self._send("GET", "/models", None, patient=True)
        return [m for m in body.get("data", []) if isinstance(m, dict)]

    # -- internals -------------------------------------------------------------

    def _chat(self, model: str, messages: list[dict[str, str]], patient: bool) -> dict[str, Any]:
        body: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "max_tokens": self._max_tokens,
            "temperature": 0,
            "stream": False,
        }
        if _is_nemotron(model):
            body["chat_template_kwargs"] = {"enable_thinking": self._thinking_on}
            if self._thinking_on:
                body["temperature"], body["top_p"] = 1, 0.95  # NVIDIA's own settings
        return self._send("POST", "/chat/completions", body, patient=patient)

    def _send(
        self, method: str, path: str, body: dict[str, Any] | None, *, patient: bool
    ) -> dict[str, Any]:
        attempt = 0
        while True:
            try:
                with httpx.Client(
                    base_url=self._base_url,
                    timeout=self._timeout,
                    transport=self._transport,
                    headers={"Authorization": f"Bearer {self._key}", "Accept": "application/json"},
                ) as http:
                    response = http.request(method, path, json=body)
            except httpx.TransportError as exc:
                if attempt < self._max_retries:
                    attempt += 1
                    self._sleep(float(2**attempt))
                    continue
                raise LLMRequestFailed(None, f"network error: {exc}") from exc
            limit, wait = base.busy_retry_plan(patient, self._max_retries)
            if response.status_code in self.retryable_statuses and attempt < limit:
                delay = _retry_after(response) or wait(attempt)
                if patient or delay <= base.PATIENCE_SECONDS:
                    attempt += 1
                    self._sleep(min(delay, 60.0))
                    continue
            if response.status_code >= 400:
                raise self._error(response, body)
            data = response.json()
            if not isinstance(data, dict):
                raise LLMBadOutput("response body is not a JSON object", raw=response.text[:500])
            return data

    def _error(self, response: httpx.Response, body: dict[str, Any] | None) -> Exception:
        status = response.status_code
        message = _message(response)
        model = (body or {}).get("model", "")
        if status in (401, 403):
            return LLMAuthError(
                f"NVIDIA rejected the API key ({message}). Check NVIDIA_API_KEY, or make a new "
                "key at https://build.nvidia.com"
            )
        if status == 404:
            return LLMRequestFailed(
                404,
                f"model {model!r} is not available ({message}) — run "
                "`pinocchio llm-models --provider nvidia` and `pinocchio llm-ping` to find one "
                "that is hosted",
            )
        if status in (402, 429):
            return LLMQuotaError(
                f"NVIDIA rate limit or credits reached ({message}). Wait a minute and retry"
            )
        return LLMRequestFailed(status, message)


def parse_chat_response(payload: dict[str, Any], model: str, seconds: float) -> LLMResponse:
    """Turn a chat-completions response into an `LLMResponse`, refusing anything incomplete."""
    usage = payload.get("usage") or {}
    tokens = _normalise(usage)
    choices = payload.get("choices") or []
    if not choices:
        raise LLMBadOutput("the model returned no answer", usage=tokens)
    first = choices[0]
    finish = first.get("finish_reason")
    content = str((first.get("message") or {}).get("content") or "")
    if finish == "length":
        raise LLMBadOutput("the answer stopped early (finish_reason=length)", content, tokens)
    visible = _THINK.sub("", content).strip()
    data = extract_json_object(visible)
    if data is None:
        raise LLMBadOutput("the answer contains no valid JSON object", content, tokens)
    return LLMResponse(
        data=data,
        text=visible,
        model=str(payload.get("model") or model),
        usage=usage,
        seconds=round(seconds, 2),
        finish_reason=finish,
        tokens=tokens,
    )


def _normalise(usage: dict[str, Any]) -> dict[str, int]:
    """OpenAI-style usage -> shared names. completion_tokens INCLUDES reasoning tokens."""
    tokens: dict[str, int] = {}
    if isinstance(usage.get("prompt_tokens"), int):
        tokens["prompt"] = usage["prompt_tokens"]
    details = usage.get("completion_tokens_details") or {}
    reasoning = details.get("reasoning_tokens") if isinstance(details, dict) else None
    thinking = reasoning if isinstance(reasoning, int) else 0
    if isinstance(usage.get("completion_tokens"), int):
        tokens["output"] = usage["completion_tokens"] - thinking
        tokens["thinking"] = thinking
    if isinstance(usage.get("total_tokens"), int):
        tokens["total"] = usage["total_tokens"]
    return tokens


def _is_nemotron(model: str) -> bool:
    return "nemotron" in model.lower()


def _add(a: dict[str, int], b: dict[str, int]) -> dict[str, int]:
    return {k: a.get(k, 0) + b.get(k, 0) for k in {*a, *b}}


def _message(response: httpx.Response) -> str:
    try:
        body = response.json()
    except ValueError:
        return response.text[:300]
    if isinstance(body, dict):
        error = body.get("error")
        if isinstance(error, dict) and error.get("message"):
            return str(error["message"])[:500]
        for key in ("detail", "message", "title"):
            if isinstance(body.get(key), str):
                return str(body[key])[:500]
    return response.text[:300]


def _retry_after(response: httpx.Response) -> float | None:
    value = response.headers.get("retry-after", "")
    try:
        return float(value) if value else None
    except ValueError:
        return None
