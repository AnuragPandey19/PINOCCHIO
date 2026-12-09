"""Global test configuration and fixtures for PINOCCHIO test suite."""

from __future__ import annotations

import atexit
import os
import shutil
import tempfile
from collections.abc import Generator

import pytest

# v3: never read PINOCCHIO/.env during tests - it holds the real model server and key.
os.environ["PINOCCHIO_NO_DOTENV"] = "1"

# v4: everything the app writes (database, downloaded or uploaded repositories, GitHub
# fetches) goes to a throw-away folder for the whole run, never into the real data/ folder.
# Set before any test imports the app, so even code that runs at import time obeys it.
_TEST_DATA_DIR = tempfile.mkdtemp(prefix="pinocchio-test-data-")
os.environ["PINOCCHIO_DATA_DIR"] = _TEST_DATA_DIR
atexit.register(shutil.rmtree, _TEST_DATA_DIR, ignore_errors=True)

# v4: relevance scoring runs keyword search only in tests, so no test downloads the embedding
# or reranker models. Tests of the full mode set it explicitly.
os.environ.setdefault("PINOCCHIO_RETRIEVAL", "bm25")

# v4.1: the v3 API (no sign-in) is off by default in the product. Many older tests use it, so the
# test app turns it on; tests/unit/test_api_lockdown.py checks the product default.
os.environ.setdefault("PINOCCHIO_LEGACY_API", "1")


@pytest.fixture(autouse=True)
def isolate_llm_env_for_unit_tests(
    monkeypatch: pytest.MonkeyPatch,
    request: pytest.FixtureRequest,
) -> Generator[None, None, None]:
    """Ensure regular unit tests do not accidentally trigger external LLM API calls.

    Opt-in tests marked with 'live_llm' or 'live' preserve ambient environment keys.
    """
    if "live_llm" in request.keywords or "live" in request.keywords:
        yield
        return

    # For standard unit tests, clear external LLM keys so tests run deterministically offline
    for env_var in [
        "OPENROUTER_API_KEY",
        "GROQ_API_KEY",
        "GEMINI_API_KEY",
        "GOOGLE_API_KEY",
        "OPENAI_API_KEY",
        "LLM_API_KEY",
        "PINOCCHIO_LLM_PROVIDER",
        "PINOCCHIO_LLM_THINKING",
        "PINOCCHIO_LLM_TIMEOUT",
        "PINOCCHIO_LLM_MAX_TOKENS",
        "PINOCCHIO_LLM_RETRIES",
        "PINOCCHIO_LLM_BASE_URL",
        "PINOCCHIO_LLM_API_KEY",
        "PINOCCHIO_LLM_MODEL",
        "PINOCCHIO_LLM_FALLBACKS",
        "LLM_BASE_URL",
        "LLM_MODEL",
        "NVIDIA_API_KEY",
        "NVIDIA_API_KEY_1",
        "NVIDIA_API_KEY_2",
        "NVIDIA_API_KEY_3",
        "NVIDIA_API_KEY_4",
    ]:
        if env_var in os.environ:
            monkeypatch.delenv(env_var, raising=False)
    for k in list(os.environ.keys()):
        if k.startswith("NVIDIA_API_KEY"):
            monkeypatch.delenv(k, raising=False)

    yield
