"""Your own model server: any OpenAI-style chat API at a base URL you choose.

Owner: Anurag (`llm/`).

Why a third provider: the team has its own model endpoint (an API key and a base
URL). Most model servers - LM Studio, vLLM, Ollama, LiteLLM, OpenRouter, a company
gateway - speak the same "chat completions" format OpenAI made common, so ONE client
covers all of them. It reuses `NvidiaClient`, which already speaks that format and
already handles retries, fallbacks, <think> blocks and the one correction round.

Settings, read from the environment (put them in PINOCCHIO/.env, never in code):

    PINOCCHIO_LLM_BASE_URL   e.g. https://my-server.example.com/v1   (or LLM_BASE_URL)
    PINOCCHIO_LLM_API_KEY    the key, if your server needs one        (or LLM_API_KEY)
    PINOCCHIO_LLM_MODEL      the model name your server expects       (or LLM_MODEL)
    PINOCCHIO_LLM_FALLBACKS  optional "model_a,model_b" to try when busy
    PINOCCHIO_LLM_TIMEOUT    seconds to wait for one answer (default 600)
    PINOCCHIO_LLM_MAX_TOKENS cap on thinking + answer tokens (default 6144)
    PINOCCHIO_LLM_THINKING   "off" asks the model to skip its thinking phase (sends
                             enable_thinking=false AND Qwen3's "/no_think"; measured:
                             works on Qwen3-14B, ignored by Bonsai-27B)
    PINOCCHIO_LLM_RETRIES    network retries (default 0 - see below)

Why these defaults (measured 4-5 Dec 2026 on a laptop running Bonsai-27B Q1 in
LM Studio): one jury answer took 270 s, of which ~3,000 tokens were thinking at
~17 tokens/s. With the old 180 s timeout the client gave up while the server was
still working, then RETRIED - so the laptop ran two generations at once, slowed to
~10 tokens/s and hit a KV-cache error. A local server keeps generating after the
client leaves, so a retry never helps it; retries are therefore off by default.

The base URL is used as given: the client calls  <base URL>/chat/completions.
A URL pasted WITH "/chat/completions" on the end is accepted and trimmed, because
that is the most common copy-paste mistake; nothing else is guessed (no "/v1" is
added), since servers differ and a guessed path fails in a confusing way.

Token counts come from the server's own `usage` report. A server that sends no
usage gets None, never an estimate: a made-up number in a cost table is worse
than a missing one.
"""

from __future__ import annotations

import os
from typing import Any

import httpx

from pinocchio.core.errors import LLMAuthError, LLMKeyMissing, LLMQuotaError, LLMRequestFailed
from pinocchio.jury.llm import base
from pinocchio.jury.llm.nvidia import NvidiaClient, _message

PROVIDER = "custom"
BASE_URL_ENV = ("PINOCCHIO_LLM_BASE_URL", "LLM_BASE_URL")
KEY_ENV = ("PINOCCHIO_LLM_API_KEY", "LLM_API_KEY")
MODEL_ENV = ("PINOCCHIO_LLM_MODEL", "LLM_MODEL")
FALLBACK_ENV = "PINOCCHIO_LLM_FALLBACKS"
NO_KEY = "no-key"
"""Sent when no key is set: local servers (LM Studio, Ollama) ignore the header."""


def _first(names: tuple[str, ...]) -> str:
    for name in names:
        value = os.environ.get(name, "").strip()
        if value:
            return value
    return ""


def is_configured() -> bool:
    """True when a base URL is set - the one setting that cannot be defaulted."""
    return bool(_first(BASE_URL_ENV))


def normalise_base_url(url: str) -> str:
    cleaned = url.strip().rstrip("/")
    for tail in ("/chat/completions", "/completions"):
        if cleaned.endswith(tail):
            cleaned = cleaned[: -len(tail)]
    if not cleaned.startswith(("http://", "https://")):
        raise LLMKeyMissing(
            f"PINOCCHIO_LLM_BASE_URL must start with http:// or https:// (got {url!r})"
        )
    return cleaned


def resolve_base_url() -> str:
    url = _first(BASE_URL_ENV)
    if not url:
        raise LLMKeyMissing(
            "no model server set. Add  PINOCCHIO_LLM_BASE_URL=https://.../v1  to PINOCCHIO/.env"
        )
    return normalise_base_url(url)


def resolve_api_key() -> str:
    return _first(KEY_ENV) or NO_KEY


def resolve_model(explicit: str | None) -> str:
    model = explicit or _first(MODEL_ENV)
    if not model:
        raise LLMKeyMissing(
            "no model name set. Add  PINOCCHIO_LLM_MODEL=<name your server expects>  to "
            "PINOCCHIO/.env (run `python scripts/check_llm.py --list` to see the names)"
        )
    return model


def resolve_fallbacks(primary: str, *, enabled: bool = True) -> tuple[str, ...]:
    return base.resolve_fallbacks(primary, (), FALLBACK_ENV, enabled=enabled)


class CustomClient(NvidiaClient):
    """`NvidiaClient` pointed at your server, with messages that name your settings."""

    retryable_statuses: frozenset[int] = frozenset({429})
    """Only "rate limited" is retried. Found 5 Dec 2026: on a slow run (4.8 tokens/s) a
    gateway error came back while LM Studio was still writing the answer; the client
    re-sent the request, the server ran the old and new copies side by side, a new copy
    arrived every ~5 minutes, and 4 parallel answers filled the shared 8192-token cache
    until every one died with "Context size has been exceeded" (943 s per patch, 0
    tokens). A self-hosted server keeps working on a request the client gave up on, so
    re-sending never helps it - it only doubles the load. 5xx is now an immediate error
    (recorded; the patch is retried on the next run)."""

    def __init__(self, api_key: str, *, base_url: str, model: str, **kwargs: Any) -> None:
        kwargs.setdefault("thinking", "model default")
        self._thinking_mode = "off" if kwargs["thinking"] == "off" else "model default"
        super().__init__(api_key, model=model, base_url=base_url, provider=PROVIDER, **kwargs)

    @property
    def thinking(self) -> str:
        return self._thinking_mode

    def _chat(self, model: str, messages: list[dict[str, str]], patient: bool) -> dict[str, Any]:
        """OpenAI-style request. With thinking "off", ask Qwen-family templates to skip it.

        `chat_template_kwargs.enable_thinking` is honoured by llama.cpp / LM Studio / vLLM
        for Qwen3-style models; servers that do not know it ignore it. Whether it worked
        is visible afterwards in the reported thinking-token count, not assumed.
        """
        body: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "max_tokens": self._max_tokens,
            "temperature": 0,
            "stream": False,
        }
        if self._thinking_mode == "off":
            body["chat_template_kwargs"] = {"enable_thinking": False}
            # LM Studio ignored the field above (measured 5 Dec 2026); Qwen3 models
            # honour the "/no_think" soft switch at the end of the user's message.
            body["messages"] = [
                {**m, "content": m["content"] + "\n/no_think"} if i == len(messages) - 1 and m["role"] == "user" else m
                for i, m in enumerate(messages)
            ]
        return self._send("POST", "/chat/completions", body, patient=patient)

    def _error(self, response: httpx.Response, body: dict[str, Any] | None) -> Exception:
        status = response.status_code
        message = _message(response)
        model = (body or {}).get("model", "")
        if status in (401, 403):
            return LLMAuthError(
                f"your model server rejected the key ({message}). Check PINOCCHIO_LLM_API_KEY"
            )
        if status == 404:
            return LLMRequestFailed(
                404,
                f"not found at {self._base_url} for model {model!r} ({message}). Check "
                "PINOCCHIO_LLM_BASE_URL (usually ends in /v1) and PINOCCHIO_LLM_MODEL",
            )
        if status in (402, 429):
            return LLMQuotaError(f"your model server is rate-limiting ({message}). Wait and retry")
        return LLMRequestFailed(status, message)


def _env_number(name: str, default: float) -> float:
    raw = os.environ.get(name, "").strip()
    if not raw:
        return default
    try:
        value = float(raw)
    except ValueError as exc:
        raise LLMKeyMissing(f"{name} must be a number (got {raw!r})") from exc
    if value < 0:
        raise LLMKeyMissing(f"{name} must not be negative (got {raw!r})")
    return value


def from_environment(model: str | None = None, *, fallback: bool = True, **kwargs: Any) -> CustomClient:
    primary = resolve_model(model)
    kwargs.setdefault("timeout", _env_number("PINOCCHIO_LLM_TIMEOUT", 600.0))
    kwargs.setdefault("max_tokens", int(_env_number("PINOCCHIO_LLM_MAX_TOKENS", 6144)))
    kwargs.setdefault("max_retries", int(_env_number("PINOCCHIO_LLM_RETRIES", 0)))
    kwargs.setdefault("thinking", "off" if os.environ.get("PINOCCHIO_LLM_THINKING", "").strip().lower() in {"off", "0", "false", "no"} else "model default")
    return CustomClient(
        resolve_api_key(),
        base_url=resolve_base_url(),
        model=primary,
        fallbacks=resolve_fallbacks(primary, enabled=fallback),
        **kwargs,
    )
