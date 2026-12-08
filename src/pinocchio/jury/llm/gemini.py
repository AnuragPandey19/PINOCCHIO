"""Google Gemini: send a prompt, get JSON of a fixed shape back, with its exact cost.

Owner: Anurag (`llm/`).

Raw REST over httpx, for the same reason as the GitHub client: no hidden retries,
no hidden prompts, and every token figure comes from Google's own usage report
(`usageMetadata`), never from an estimate (`Rules.md` R3.1).

The request (checked against Google's documentation and a project already using
gemini-3.8-flash this way, October 2026):

    POST https://generativelanguage.googleapis.com/v1beta/models/<model>:generateContent
    x-goog-api-key: <key>
    {
      "systemInstruction": {"parts": [{"text": "<rules for the model>"}]},
      "contents": [{"role": "user", "parts": [{"text": "<the evidence>"}]}],
      "generationConfig": {
        "responseMimeType": "application/json",
        "responseJsonSchema": {<the exact shape the answer must have>},
        "thinkingConfig": {"thinkingLevel": "medium"},
        "maxOutputTokens": 16384
      }
    }

Notes that cost someone a debugging session, kept here so they cost nobody else one:

* `thinkingLevel` must be lowercase ("low", "medium", "high"); "minimal" is rejected
  by gemini-3.8-flash.
* No `temperature`: Google's guidance for Gemini 3.x is to leave sampling alone.
* The schema may only use the supported JSON-Schema subset — no `minLength`,
  `maxLength` or `uniqueItems` (they cause an HTTP 400). Stricter rules are checked
  in our own code after the answer arrives.
* `maxOutputTokens` includes the model's thinking, so it is set generously; an
  answer cut off by it is reported, never silently parsed.

Busy models (first live run, 2026-10-05): gemini-3.8-flash answered HTTP 503 "This
model is currently experiencing high demand". A demo cannot depend on one model
being free at that minute, so when a model is busy (503/500/502/504) or out of
quota (429), the client moves on to the next model in `fallbacks` and the answer
records which model actually replied and which ones it skipped. For evaluation
runs, where every instance must be judged by the same model, use `--no-fallback`.
"""

from __future__ import annotations

import json
import os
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
from pinocchio.jury.llm.base import JSONModel, LLMResponse, strip_fences, with_fallbacks

__all__ = ["DEFAULT_MODEL", "GeminiClient", "JSONModel", "LLMResponse"]

API_ROOT = "https://generativelanguage.googleapis.com"
DEFAULT_MODEL = "gemini-3.8-flash"
"""Newest stable Flash model in October 2026, and free of charge on the free tier."""
DEFAULT_FALLBACKS = ("gemini-3.7-flash", "gemini-3.5-flash")
"""Older stable Flash models, also on the free tier; used only when the main one is busy."""
KEY_ENV = ("GEMINI_API_KEY", "GOOGLE_API_KEY")
MODEL_ENV = "PINOCCHIO_GEMINI_MODEL"
FALLBACK_ENV = "PINOCCHIO_GEMINI_FALLBACKS"
THINKING_LEVELS = ("low", "medium", "high", "off")

_RETRYABLE = frozenset({429, 500, 502, 503, 504})


def resolve_api_key() -> str:
    for var in KEY_ENV:
        value = os.environ.get(var, "").strip()
        if value:
            return value
    raise LLMKeyMissing(
        "no Gemini API key found. Get one at https://aistudio.google.com/apikey, then in "
        'PowerShell run:  setx GEMINI_API_KEY "your-key"  and open a NEW PowerShell window'
    )


def resolve_model(explicit: str | None) -> str:
    return explicit or os.environ.get(MODEL_ENV, "").strip() or DEFAULT_MODEL


def resolve_fallbacks(primary: str, *, enabled: bool = True) -> tuple[str, ...]:
    """Models to try if `primary` is busy: env PINOCCHIO_GEMINI_FALLBACKS ("a,b") or defaults."""
    return base.resolve_fallbacks(primary, DEFAULT_FALLBACKS, FALLBACK_ENV, enabled=enabled)


class GeminiClient:
    """Sends generateContent requests. Safe to use from two threads at once
    (each call opens its own connection), which is how the two checks run together."""

    def __init__(
        self,
        api_key: str,
        *,
        model: str = DEFAULT_MODEL,
        fallbacks: tuple[str, ...] = (),
        thinking: str = "medium",
        max_output_tokens: int = 16384,
        transport: httpx.BaseTransport | None = None,
        timeout: float = 180.0,
        max_retries: int = 2,
        sleep: Callable[[float], None] = time.sleep,
        patience: bool = True,
    ) -> None:
        if thinking not in THINKING_LEVELS:
            raise ValueError(f"thinking must be one of {THINKING_LEVELS}, got {thinking!r}")
        self._key = api_key
        self._model = model
        self._fallbacks = tuple(m for m in fallbacks if m != model)
        self._thinking = thinking
        self._max_output_tokens = max_output_tokens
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
        return self._thinking

    def generate_json(self, system: str, prompt: str, schema: dict[str, Any]) -> LLMResponse:
        config: dict[str, Any] = {
            "responseMimeType": "application/json",
            "responseJsonSchema": schema,
            "maxOutputTokens": self._max_output_tokens,
        }
        if self._thinking != "off":
            config["thinkingConfig"] = {"thinkingLevel": self._thinking}
        body = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": config,
        }

        def one(model: str, patient: bool) -> LLMResponse:
            started = time.perf_counter()
            path = f"/v1beta/models/{model}:generateContent"
            payload = self._send("POST", path, body, patient=patient)
            return parse_generate_response(payload, model, time.perf_counter() - started)

        return with_fallbacks(
            (self._model, *self._fallbacks), one, "Google", patience=self._patience
        )

    def list_models(self) -> list[dict[str, Any]]:
        """Models this key may call with generateContent (answers "which model can I use?")."""
        models: list[dict[str, Any]] = []
        token: str | None = None
        for _ in range(20):
            params = {"pageSize": "100", **({"pageToken": token} if token else {})}
            page = self._send("GET", "/v1beta/models", None, params=params)
            models.extend(
                m
                for m in page.get("models", [])
                if "generateContent" in m.get("supportedGenerationMethods", [])
            )
            token = page.get("nextPageToken")
            if not token:
                break
        return models

    # -- internals -------------------------------------------------------------

    def _send(
        self,
        method: str,
        path: str,
        body: dict[str, Any] | None,
        *,
        params: dict[str, str] | None = None,
        patient: bool = True,
    ) -> dict[str, Any]:
        """One request with retries. Not `patient`: a long wait is skipped (a fallback exists)."""
        attempt = 0
        while True:
            try:
                with httpx.Client(
                    base_url=API_ROOT,
                    timeout=self._timeout,
                    transport=self._transport,
                    headers={"x-goog-api-key": self._key},
                ) as http:
                    response = http.request(method, path, json=body, params=params)
            except httpx.TransportError as exc:
                if attempt < self._max_retries:
                    attempt += 1
                    self._sleep(float(2**attempt))
                    continue
                raise LLMRequestFailed(None, f"network error: {exc}") from exc
            limit, wait = base.busy_retry_plan(patient, self._max_retries)
            if response.status_code in _RETRYABLE and attempt < limit:
                delay = _retry_delay(response) or wait(attempt)
                if patient or delay <= base.PATIENCE_SECONDS:
                    attempt += 1
                    self._sleep(delay)
                    continue
            if response.status_code >= 400:
                raise self._error(response, path)
            data = response.json()
            if not isinstance(data, dict):
                raise LLMBadOutput("response body is not a JSON object", raw=response.text[:500])
            return data

    def _error(self, response: httpx.Response, path: str) -> Exception:
        status = response.status_code
        model = path.split("/models/", 1)[1].split(":", 1)[0] if "/models/" in path else ""
        message = _google_message(response)
        if (
            status in (401, 403)
            or "API_KEY_INVALID" in response.text
            or "API key not valid" in message
        ):
            return LLMAuthError(
                f"Google rejected the API key ({message}). Check GEMINI_API_KEY, or make a new "
                "key at https://aistudio.google.com/apikey"
            )
        if status == 404:
            return LLMRequestFailed(
                404,
                f"model {model!r} not found for this key ({message}) — run "
                "`pinocchio llm-models` to see which models you can use",
            )
        if status == 429:
            return LLMQuotaError(
                f"rate limit or free-tier quota reached ({message}). Wait a minute and retry, "
                "or use --thinking low to spend fewer tokens"
            )
        return LLMRequestFailed(status, message)


def parse_generate_response(payload: dict[str, Any], model: str, seconds: float) -> LLMResponse:
    """Turn Google's response into an `LLMResponse`, refusing anything incomplete."""
    usage = {k: v for k, v in (payload.get("usageMetadata") or {}).items() if isinstance(v, int)}
    tokens = _normalise(usage)
    feedback = payload.get("promptFeedback") or {}
    if feedback.get("blockReason"):
        raise LLMBadOutput(f"Google blocked the prompt ({feedback['blockReason']})", usage=tokens)
    candidates = payload.get("candidates") or []
    if not candidates:
        raise LLMBadOutput("Google returned no answer", usage=tokens)
    first = candidates[0]
    finish = first.get("finishReason")
    parts = (first.get("content") or {}).get("parts") or []
    text = "".join(str(p.get("text", "")) for p in parts if not p.get("thought"))
    if finish not in (None, "STOP"):
        raise LLMBadOutput(f"the answer stopped early (finishReason={finish})", text, tokens)
    try:
        data = json.loads(strip_fences(text))
    except ValueError as exc:
        raise LLMBadOutput(f"the answer is not valid JSON ({exc})", text, tokens) from exc
    if not isinstance(data, dict):
        raise LLMBadOutput("the answer is JSON but not an object", text, tokens)
    return LLMResponse(
        data=data,
        text=text,
        model=str(payload.get("modelVersion") or model),
        usage=usage,
        seconds=round(seconds, 2),
        finish_reason=finish,
        tokens=tokens,
    )


def _normalise(usage: dict[str, int]) -> dict[str, int]:
    """Google's names -> the shared names in `base` (thinking is reported separately)."""
    names = {
        "prompt": "promptTokenCount",
        "output": "candidatesTokenCount",
        "thinking": "thoughtsTokenCount",
        "total": "totalTokenCount",
    }
    return {ours: usage[theirs] for ours, theirs in names.items() if theirs in usage}


def _google_message(response: httpx.Response) -> str:
    try:
        body = response.json()
    except ValueError:
        return response.text[:300]
    error = body.get("error") if isinstance(body, dict) else None
    if isinstance(error, dict) and error.get("message"):
        return str(error["message"])[:500]
    return response.text[:300]


def _retry_delay(response: httpx.Response) -> float | None:
    """Google says how long to wait in error.details[].retryDelay, e.g. "17s"."""
    try:
        details = response.json().get("error", {}).get("details", [])
    except (ValueError, AttributeError):
        return None
    for detail in details if isinstance(details, list) else []:
        delay = detail.get("retryDelay") if isinstance(detail, dict) else None
        if isinstance(delay, str) and delay.endswith("s"):
            try:
                return min(float(delay[:-1]), 60.0)
            except ValueError:
                return None
    return None
