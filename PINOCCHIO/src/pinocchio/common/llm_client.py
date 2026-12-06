"""LLM Client supporting OpenRouter, Groq, Gemini, and OpenAI-compatible endpoints.

Supports free-tier models including:
- OpenRouter free models:
  - meta-llama/llama-3.3-70b-instruct:free
  - google/gemini-2.0-flash-exp:free
  - qwen/qwen-2.5-coder-32b-instruct:free
  - deepseek/deepseek-r1:free
- Groq free models:
  - llama-3.3-70b-versatile
  - llama-3.1-8b-instant
- Google Gemini free-tier (OpenAI-compatible REST endpoint):
  - gemini-2.0-flash
  - gemini-1.5-flash
- Local / Ollama:
  - http://localhost:11434/v1

Reads API key from:
1. Explicit argument `api_key` or CLI `--llm-api-key`
2. Environment variables: `OPENROUTER_API_KEY`, `GROQ_API_KEY`, `GEMINI_API_KEY`,
   `GOOGLE_API_KEY`, `OPENAI_API_KEY`, `LLM_API_KEY`
3. Local `.env` file automatically loaded on startup
"""

from __future__ import annotations

import logging
import os
import re
import socket
import time
from typing import Any

import requests

try:
    from dotenv import load_dotenv

    if os.environ.get("PINOCCHIO_NO_DOTENV") != "1":  # v3: tests never read .env
        load_dotenv()
except ImportError:
    pass

logger = logging.getLogger(__name__)

# Resilient connection fallback for integrate.api.nvidia.com
_KNOWN_FALLBACK_IPS: dict[str, str] = {
    "integrate.api.nvidia.com": "99.83.136.103",
}
_orig_getaddrinfo = socket.getaddrinfo


def _resilient_getaddrinfo(host: Any, port: Any, *args: Any, **kwargs: Any) -> Any:
    try:
        return _orig_getaddrinfo(host, port, *args, **kwargs)
    except socket.gaierror:
        if isinstance(host, str) and host in _KNOWN_FALLBACK_IPS:
            return _orig_getaddrinfo(_KNOWN_FALLBACK_IPS[host], port, *args, **kwargs)
        raise


socket.getaddrinfo = _resilient_getaddrinfo

# Defaults
DEFAULT_OPENROUTER_BASE_URL = "https://openrouter.ai/api/v1"
DEFAULT_OPENROUTER_MODEL = "openrouter/free"

DEFAULT_GROQ_BASE_URL = "https://api.groq.com/openai/v1"
DEFAULT_GROQ_MODEL = "llama-3.3-70b-versatile"

DEFAULT_GEMINI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai"
DEFAULT_GEMINI_MODEL = "gemini-2.0-flash"

DEFAULT_NVIDIA_BASE_URL = "https://integrate.api.nvidia.com/v1"
DEFAULT_NVIDIA_MODEL = "meta/llama-3.2-11b-vision-instruct"


def sanitize_secrets(text: str) -> str:
    """Mask potential secrets and bearer tokens from error strings and logs."""
    # Redact Bearer tokens
    sanitized = re.sub(r"Bearer\s+[A-Za-z0-9_\-\.]+", "Bearer [REDACTED]", text)
    # Redact raw API keys if present (sk-or-..., gsk_..., AIza..., nvapi-...)
    sanitized = re.sub(r"(sk-or-v1-[a-f0-9]{20,})", "[REDACTED_OPENROUTER_KEY]", sanitized)
    sanitized = re.sub(r"(gsk_[a-zA-Z0-9]{20,})", "[REDACTED_GROQ_KEY]", sanitized)
    sanitized = re.sub(r"(nvapi-[A-Za-z0-9_\-]{20,})", "[REDACTED_NVIDIA_KEY]", sanitized)
    return re.sub(r"(AIza[a-zA-Z0-9_\-]{20,})", "[REDACTED_GEMINI_KEY]", sanitized)


class LLMClient:
    """Client for querying LLMs via OpenRouter, Groq, Gemini, or OpenAI-compatible REST APIs."""

    def __init__(
        self,
        api_key: str | None = None,
        model: str | None = None,
        base_url: str | None = None,
        timeout_seconds: int = 45,
    ) -> None:
        # Detect key from explicit arg or environment variables
        if api_key is not None:
            resolved_key = api_key
        else:
            resolved_key = (
                os.environ.get("OPENROUTER_API_KEY")
                or os.environ.get("NVIDIA_API_KEY")
                or os.environ.get("GROQ_API_KEY")
                or os.environ.get("GEMINI_API_KEY")
                or os.environ.get("GOOGLE_API_KEY")
                or os.environ.get("OPENAI_API_KEY")
                or os.environ.get("LLM_API_KEY")
                or ""
            )
        self.api_key = resolved_key.strip() if resolved_key else None

        # Determine provider characteristics
        self.provider_name, detected_base_url, detected_model = self._detect_provider(self.api_key)

        provider_base_url = None
        provider_model = None
        if self.provider_name == "OpenRouter":
            provider_base_url = os.environ.get("OPENROUTER_BASE_URL")
            provider_model = os.environ.get("OPENROUTER_MODEL")
        elif self.provider_name == "NVIDIA":
            provider_base_url = os.environ.get("NVIDIA_BASE_URL")
            provider_model = os.environ.get("NVIDIA_MODEL")
        elif self.provider_name == "Groq":
            provider_base_url = os.environ.get("GROQ_BASE_URL")
            provider_model = os.environ.get("GROQ_MODEL")
        elif self.provider_name == "Gemini":
            provider_base_url = os.environ.get("GEMINI_BASE_URL")
            provider_model = os.environ.get("GEMINI_MODEL")

        self.base_url = (
            base_url or os.environ.get("LLM_BASE_URL") or provider_base_url or detected_base_url
        ).rstrip("/")

        self.model = model or os.environ.get("LLM_MODEL") or provider_model or detected_model
        self.timeout_seconds = timeout_seconds
        self.max_retries = int(os.environ.get("PINOCCHIO_LLM_MAX_RETRIES", "2"))
        self.initial_backoff = float(os.environ.get("PINOCCHIO_LLM_INITIAL_BACKOFF", "2.0"))
        self.backoff_factor = float(os.environ.get("PINOCCHIO_LLM_BACKOFF_FACTOR", "2.5"))

        # Runtime observability tracking
        self.last_actual_model: str = "unknown"
        self.last_latency_ms: float = 0.0
        self.last_request_id: str | None = None
        self.last_usage: dict[str, int] | None = None
        self.total_prompt_tokens: int = 0
        self.total_completion_tokens: int = 0
        self.total_reported_tokens: int = 0
        self.call_history: list[dict[str, Any]] = []
        self.calls_count: int = 0
        self.successful_calls: int = 0
        self.failed_calls: int = 0
        self.last_error: str | None = None

        # Backup keys for automatic failover/rotation
        self.backup_keys: list[str] = []
        if self.provider_name == "NVIDIA":
            for env_name in ("NVIDIA_API_KEY_2", "NVIDIA_API_KEY_3", "NVIDIA_API_KEY_4"):
                bk = os.environ.get(env_name)
                if bk and bk.strip() and bk.strip() != self.api_key:
                    self.backup_keys.append(bk.strip())

    @staticmethod
    def _detect_provider(key: str | None) -> tuple[str, str, str]:
        """Detect provider, base URL, and model from API key or env."""
        if not key:
            return "None", DEFAULT_OPENROUTER_BASE_URL, DEFAULT_OPENROUTER_MODEL

        # NVIDIA NIM key (typically starts with 'nvapi-')
        if key.startswith("nvapi-"):
            return "NVIDIA", DEFAULT_NVIDIA_BASE_URL, DEFAULT_NVIDIA_MODEL

        # Groq key (typically starts with 'gsk_')
        if key.startswith("gsk_"):
            return "Groq", DEFAULT_GROQ_BASE_URL, DEFAULT_GROQ_MODEL

        # Google Gemini key (typically starts with 'AIza')
        if key.startswith("AIza"):
            return "Gemini", DEFAULT_GEMINI_BASE_URL, DEFAULT_GEMINI_MODEL

        # OpenRouter key (typically starts with 'sk-or-')
        if key.startswith("sk-or-"):
            return "OpenRouter", DEFAULT_OPENROUTER_BASE_URL, DEFAULT_OPENROUTER_MODEL

        # If key is generic, check environment variables to infer provider
        if os.environ.get("NVIDIA_API_KEY") and not os.environ.get("OPENROUTER_API_KEY"):
            return "NVIDIA", DEFAULT_NVIDIA_BASE_URL, DEFAULT_NVIDIA_MODEL
        if os.environ.get("GROQ_API_KEY") and not os.environ.get("OPENROUTER_API_KEY"):
            return "Groq", DEFAULT_GROQ_BASE_URL, DEFAULT_GROQ_MODEL
        has_gemini = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
        if has_gemini and not os.environ.get("OPENAI_API_KEY"):
            return "Gemini", DEFAULT_GEMINI_BASE_URL, DEFAULT_GEMINI_MODEL

        return "OpenRouter", DEFAULT_OPENROUTER_BASE_URL, DEFAULT_OPENROUTER_MODEL

    @property
    def is_available(self) -> bool:
        """Return True if an API key is configured."""
        return bool(self.api_key and self.api_key.strip())

    def complete(self, prompt: str, system_prompt: str | None = None) -> str:
        """Send prompt to the chat completion endpoint and return the response text."""
        if not self.is_available:
            msg = (
                "LLM API key not configured. Set OPENROUTER_API_KEY, NVIDIA_API_KEY, GROQ_API_KEY, "
                "or GEMINI_API_KEY in your environment / .env, or pass --llm-api-key."
            )
            raise ValueError(msg)

        endpoint = f"{self.base_url}/chat/completions"
        headers: dict[str, str] = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }

        # OpenRouter-specific ranking/identification headers
        if "openrouter.ai" in self.base_url:
            headers["HTTP-Referer"] = "https://github.com/pinocchio-project"
            headers["X-Title"] = "PINOCCHIO Patch Verifier"

        messages: list[dict[str, str]] = []
        effective_system = system_prompt or (
            "You are a senior software research engineer and patch correctness verifier in PINOCCHIO. "
            "You must reason over actual code semantics and output strictly valid JSON matching the requested schema."
        )
        messages.append({"role": "system", "content": effective_system})
        messages.append({"role": "user", "content": prompt})

        payload: dict[str, Any] = {
            "model": self.model,
            "messages": messages,
            "temperature": 0.1,
            "max_tokens": 2500,
        }

        logger.info(f"Dispatching completion to LLM endpoint {self.base_url} (model: {self.model})")
        start_time = time.perf_counter()
        attempt = 0
        data: dict[str, Any] = {}

        while attempt <= self.max_retries:
            self.calls_count += 1
            try:
                response = requests.post(
                    endpoint,
                    headers=headers,
                    json=payload,
                    timeout=self.timeout_seconds,
                )

                # Retry on HTTP 429 (rate-limit) or transient 5xx server errors
                if response.status_code in (429, 500, 502, 503, 504) and attempt < self.max_retries:
                    if response.status_code == 429 and self.backup_keys:
                        next_key = self.backup_keys.pop(0)
                        logger.warning(
                            "LLM API returned 429 (rate limit). Rotating to backup API key..."
                        )
                        self.api_key = next_key
                        headers["Authorization"] = f"Bearer {self.api_key}"
                        attempt += 1
                        continue

                    retry_after = response.headers.get("Retry-After")
                    if retry_after and retry_after.isdigit():
                        delay = float(retry_after)
                    else:
                        delay = self.initial_backoff * (self.backoff_factor**attempt)

                    logger.warning(
                        f"LLM API returned HTTP {response.status_code}. Retrying in {delay:.1f}s "
                        f"(attempt {attempt + 1}/{self.max_retries})..."
                    )
                    time.sleep(delay)
                    attempt += 1
                    continue

                response.raise_for_status()
                data = response.json()
                break
            except requests.RequestException as exc:
                if attempt < self.max_retries and not (
                    isinstance(exc, requests.HTTPError)
                    and exc.response is not None
                    and exc.response.status_code < 500
                    and exc.response.status_code != 429
                ):
                    delay = self.initial_backoff * (self.backoff_factor**attempt)
                    logger.warning(
                        f"LLM API transient error ({sanitize_secrets(str(exc))}). "
                        f"Retrying in {delay:.1f}s (attempt {attempt + 1}/{self.max_retries})..."
                    )
                    time.sleep(delay)
                    attempt += 1
                    continue

                self.failed_calls += 1
                sanitized_err = sanitize_secrets(str(exc))
                self.last_error = sanitized_err
                logger.warning(f"LLM API call failed ({sanitized_err}). Falling back.")
                raise RuntimeError(sanitized_err) from None

        choices = data.get("choices", [])
        if not choices:
            self.failed_calls += 1
            msg = "Empty completion choices returned by LLM API"
            self.last_error = msg
            logger.warning(msg)
            raise RuntimeError(msg)

        msg_obj = choices[0].get("message", {})
        content = msg_obj.get("content")
        # Handle reasoning models where output might reside in reasoning field
        if not content and msg_obj.get("reasoning"):
            reasoning_text = str(msg_obj.get("reasoning"))
            # Attempt to extract JSON from reasoning block
            json_match = re.search(r"(\{[^{}]*\"verdict[^{}]*\})", reasoning_text, re.DOTALL)
            if json_match:
                content = json_match.group(1)
            else:
                content = reasoning_text

        if not content:
            self.failed_calls += 1
            msg = "Empty completion content returned by LLM API"
            self.last_error = msg
            logger.warning(msg)
            raise RuntimeError(msg)

        elapsed_ms = (time.perf_counter() - start_time) * 1000.0
        self.last_latency_ms = elapsed_ms
        self.successful_calls += 1
        self.last_actual_model = data.get("model") or "unknown"
        self.last_request_id = data.get("id")
        self.last_usage = data.get("usage") or {}

        p_tok = self.last_usage.get("prompt_tokens", 0)
        c_tok = self.last_usage.get("completion_tokens", 0)
        t_tok = self.last_usage.get("total_tokens", p_tok + c_tok)
        self.total_prompt_tokens += p_tok
        self.total_completion_tokens += c_tok
        self.total_reported_tokens += t_tok

        call_record = {
            "request_id": self.last_request_id,
            "provider": self.provider_name,
            "model": self.last_actual_model,
            "prompt_tokens": p_tok,
            "completion_tokens": c_tok,
            "total_tokens": t_tok,
            "latency_ms": round(elapsed_ms, 2),
            "timestamp_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        }
        self.call_history.append(call_record)

        return str(content)
