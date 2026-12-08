"""Test-wide safety: no real keys, no real network, no real home folder.

Real case (6 Oct 2026): on a machine with NVIDIA_API_KEY set, a test that removed
only the Gemini key let PINOCCHIO pick NVIDIA automatically and send a REAL request
(60 seconds, real credits). Tests must behave the same on every machine, so every
key and setting PINOCCHIO reads is removed here, and any attempt to reach the real
internet fails loudly. Tests use fake servers (httpx.MockTransport) instead.
"""

from __future__ import annotations

from pathlib import Path

import httpx
import pytest

_SETTINGS = (
    "GEMINI_API_KEY",
    "GOOGLE_API_KEY",
    "NVIDIA_API_KEY",
    "PINOCCHIO_LLM_PROVIDER",
    "PINOCCHIO_GEMINI_MODEL",
    "PINOCCHIO_GEMINI_FALLBACKS",
    "PINOCCHIO_NVIDIA_MODEL",
    "PINOCCHIO_NVIDIA_FALLBACKS",
    "PINOCCHIO_GITHUB_TOKEN",
    "GITHUB_TOKEN",
    "PINOCCHIO_LLM_PROVIDER",
    "PINOCCHIO_LLM_BASE_URL",
    "PINOCCHIO_LLM_API_KEY",
    "PINOCCHIO_LLM_MODEL",
    "PINOCCHIO_LLM_FALLBACKS",
    "LLM_BASE_URL",
    "LLM_MODEL",
    "LLM_API_KEY",
    "PINOCCHIO_LLM_THINKING",
    "PINOCCHIO_LLM_TIMEOUT",
    "PINOCCHIO_LLM_MAX_TOKENS",
    "PINOCCHIO_LLM_RETRIES",
)


@pytest.fixture(autouse=True)
def _isolated(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    for name in _SETTINGS:
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("PINOCCHIO_HOME", str(tmp_path / "pinocchio-home"))

    def no_network(self: httpx.HTTPTransport, request: httpx.Request) -> httpx.Response:
        del self
        raise RuntimeError(f"tests must not use the real network (tried {request.url})")

    monkeypatch.setattr(httpx.HTTPTransport, "handle_request", no_network)
