"""Unit tests for the LLMClient supporting OpenRouter, Groq, and Gemini free-tier providers."""

from __future__ import annotations

import json
from unittest.mock import MagicMock, patch

from pinocchio.core.llm_client import (
    DEFAULT_GEMINI_BASE_URL,
    DEFAULT_GROQ_BASE_URL,
    DEFAULT_OPENROUTER_BASE_URL,
    LLMClient,
)
from pinocchio.ingest.widen.llm_understanding import understand_patch
from pinocchio.ingest.widen.patch_widener import WidenedPatchResult, WidenFileResult


def test_llm_client_availability() -> None:
    """Verify is_available reflects presence of api_key."""
    client_empty = LLMClient(api_key="")
    assert not client_empty.is_available

    client_configured = LLMClient(api_key="test-key")
    assert client_configured.is_available


def test_llm_client_groq_auto_detection() -> None:
    """Verify Groq API key auto-selects Groq base URL and default model."""
    client = LLMClient(api_key="gsk_1234567890abcdef")
    assert client.base_url == DEFAULT_GROQ_BASE_URL
    assert "llama" in client.model.lower()


def test_llm_client_gemini_auto_detection() -> None:
    """Verify Gemini API key auto-selects Google OpenAI base URL and gemini model."""
    client = LLMClient(api_key="AIzaSy1234567890abcdef")
    assert client.base_url == DEFAULT_GEMINI_BASE_URL
    assert "gemini" in client.model.lower()


def test_llm_client_openrouter_detection() -> None:
    """Verify OpenRouter key auto-selects OpenRouter endpoint."""
    client = LLMClient(api_key="sk-or-v1-abcdef123456")
    assert client.base_url == DEFAULT_OPENROUTER_BASE_URL
    assert "free" in client.model.lower()


def test_llm_client_complete_mock() -> None:
    """Verify LLMClient completes request via OpenAI chat completions format."""
    client = LLMClient(api_key="test-key", model="test-model")

    mock_response = MagicMock()
    mock_response.json.return_value = {
        "choices": [
            {"message": {"content": "This is test response"}},
        ]
    }
    mock_response.raise_for_status.return_value = None

    with patch("requests.post", return_value=mock_response) as mock_post:
        result = client.complete("Test prompt")
        assert result == "This is test response"
        assert mock_post.called
        kwargs = mock_post.call_args[1]
        assert kwargs["json"]["model"] == "test-model"


def test_understand_patch_with_mock_llm_client() -> None:
    """Verify understand_patch integrates seamlessly with LLMClient responses."""
    dummy_widened = WidenedPatchResult(
        files=[
            WidenFileResult(
                file_path="test.py",
                status="modified",
                added_lines=["def test_func(): pass"],
                deleted_lines=[],
                changed_line_ranges=[(1, 1)],
                surrounding_file_context="def test_func(): pass",
            )
        ],
        all_changed_symbols=["test_func"],
        all_callees=[],
        all_callers=[],
    )

    llm_payload = {
        "bug_summary": "Issue with test_func return value",
        "patch_summary": "Fix return value in test_func",
        "changed_symbols": ["test_func"],
        "important_identifiers": ["test_func"],
        "search_queries": ["test_func return"],
        "likely_dependencies": [],
        "relevant_test_keywords": ["test_test_func"],
    }

    mock_client = MagicMock(spec=LLMClient)
    mock_client.complete.return_value = json.dumps(llm_payload)

    result = understand_patch(
        bug_description="Bug details",
        pr_title="Fix test_func",
        pr_description="PR details",
        patch_diff="--- a/test.py\n+++ b/test.py",
        widened_result=dummy_widened,
        llm_callable=mock_client.complete,
    )

    assert result.bug_summary == "Issue with test_func return value"
    assert result.patch_summary == "Fix return value in test_func"
    assert "test_func" in result.changed_symbols


def test_llm_client_retry_on_429() -> None:
    """Verify LLMClient retries with backoff on HTTP 429 and succeeds on subsequent attempt."""
    client = LLMClient(api_key="test-key", model="test-model")
    client.initial_backoff = 0.01  # fast test delay
    client.max_retries = 2

    # Mock 1st call: 429 Too Many Requests; 2nd call: 200 OK
    mock_429 = MagicMock()
    mock_429.status_code = 429
    mock_429.headers = {}

    mock_200 = MagicMock()
    mock_200.status_code = 200
    mock_200.json.return_value = {
        "choices": [{"message": {"content": "Success after retry"}}],
        "model": "test-model-v2",
    }
    mock_200.raise_for_status.return_value = None

    with patch("requests.post", side_effect=[mock_429, mock_200]) as mock_post:
        result = client.complete("Test retry prompt")
        assert result == "Success after retry"
        assert mock_post.call_count == 2
        assert client.successful_calls == 1
