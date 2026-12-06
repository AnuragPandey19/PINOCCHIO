"""Comprehensive forensic regression tests for DEF-01, DEF-02, DEF-03, DEF-04, and API001."""

import argparse
import sys
from pathlib import Path
from typing import Dict

import pytest
from fastapi.testclient import TestClient

from token_optimizer import (
    OptimizationStatus,
    OptimizerConfiguration,
    ScoredChunk,
    TokenOptimizer,
    estimate_tokens,
)
from token_optimizer.adapters.python_adapter import PythonASTAdapter
from token_optimizer.app.server import create_app
from token_optimizer.cli import cmd_test
from token_optimizer.integration.pipeline_connector import (
    EvidenceItem,
    PipelineIngestionData,
    TokenOptimizerPipelineConnector,
)


@pytest.fixture
def client():
    return TestClient(create_app())


# ===========================================================================
# DEF-01: Empty-File Token Handling & Rule R3.1 Invariant
# ===========================================================================

class TestDefect01EmptyFileTokens:
    """Verifies that empty files and 0-token chunks never violate Rule R3.1."""

    def test_evidence_item_token_minimum_on_empty_content(self):
        """EvidenceItem.__post_init__ must enforce tokens >= 1 even when content is empty."""
        item = EvidenceItem(
            chunk_id="pkg/__init__.py::module::L1-L1",
            file_path="pkg/__init__.py",
            symbol_name="module",
            start_line=1,
            end_line=1,
            content="",
            language="python",
            category="caller",
            tokens=0,
        )
        assert item.tokens >= 1, f"Expected tokens >= 1, got {item.tokens}"

    def test_scored_chunk_strictly_rejects_zero_or_negative_tokens(self):
        """ScoredChunk must reject tokens <= 0 with explicit Rule R3.1 ValueError."""
        with pytest.raises(ValueError, match="Rule R3.1"):
            ScoredChunk(chunk_id="zero_chunk", content="", tokens=0, category="caller", is_protected=False)
        with pytest.raises(ValueError, match="Rule R3.1"):
            ScoredChunk(chunk_id="neg_chunk", content="", tokens=-5, category="caller", is_protected=False)

    def test_empty_package_marker_in_pipeline(self):
        """Pipeline extraction of empty __init__.py files must generate valid positive token chunks."""
        connector = TokenOptimizerPipelineConnector()
        repo_files = {
            "pkg/__init__.py": "",
            "pkg/core.py": "def ping(): return 1\n",
        }
        chunks = connector.extract_evidence_chunks(repo_files=repo_files, patch_diff="")
        assert len(chunks) == 2

        init_chunk = next(c for c in chunks if "__init__.py" in c.file_path)
        assert init_chunk.tokens >= 1
        assert init_chunk.start_line == 1
        assert init_chunk.end_line == 1
        assert "L1-L1" in init_chunk.chunk_id
        assert "L1-L0" not in init_chunk.chunk_id

    def test_optimizer_endpoint_clamps_zero_tokens_in_custom_chunks(self, client):
        """API /api/optimizer/run must clamp zero-token custom chunks to >= 1 without error."""
        resp = client.post("/api/optimizer/run", json={
            "custom_chunks": [
                {"chunk_id": "c1", "content": "", "tokens": 0, "score": 1.0},
                {"chunk_id": "c2", "content": "def foo(): pass", "tokens": 0, "score": 5.0},
            ],
            "token_budget": 50,
            "config": "CONFIG_C",
        })
        assert resp.status_code == 200
        b = resp.json()
        assert b["status"] == "SUCCESS_WITHIN_BUDGET"
        assert b["retained_tokens"] >= 1


# ===========================================================================
# DEF-02: CLI Subprocess Environment Isolation
# ===========================================================================

class TestDefect02CLISubprocessIsolation:
    """Verifies that cmd_test passes explicit PYTHONPATH to pytest subprocesses."""

    def test_cli_test_parsers_suite_runs_successfully(self, capsys):
        """cmd_test with suite='parsers' must execute and return exit code 0."""
        args = argparse.Namespace(suite="parsers", verbose=False)
        code = cmd_test(args)
        captured = capsys.readouterr()
        assert code == 0, f"cmd_test failed with exit code {code}: {captured.err}"
        assert "Executing automated test suite" in captured.out
        assert "passed in" in captured.out or "passed" in captured.out

    def test_cli_test_budget_suite_runs_successfully(self, capsys):
        """cmd_test with suite='budget' must execute and return exit code 0."""
        args = argparse.Namespace(suite="budget", verbose=False)
        code = cmd_test(args)
        assert code == 0


# ===========================================================================
# DEF-03: Syntax-Error Status Discrimination
# ===========================================================================

class TestDefect03SyntaxErrorStatus:
    """Verifies that playground parse distinguishes PARSED_SUCCESSFULLY, SYNTAX_ERROR, and PARSER_FALLBACK."""

    def test_valid_python_returns_parsed_successfully(self, client):
        resp = client.post("/api/playground/parse", json={
            "content": "def valid(): return 42\n",
            "filename": "valid.py",
            "language": "python",
        })
        assert resp.status_code == 200
        b = resp.json()
        assert b["status"] == "PARSED_SUCCESSFULLY"
        assert b["error"] is None
        assert "valid" in b["functions"]

    def test_invalid_python_returns_syntax_error(self, client):
        resp = client.post("/api/playground/parse", json={
            "content": "def broken(a, b\n    return a + b\n",
            "filename": "broken.py",
            "language": "python",
        })
        assert resp.status_code == 200
        b = resp.json()
        assert b["status"] == "SYNTAX_ERROR"
        assert b["error"] is not None
        assert "SyntaxError" in b["error"]

    def test_empty_python_returns_parsed_successfully(self, client):
        resp = client.post("/api/playground/parse", json={
            "content": "",
            "filename": "empty.py",
            "language": "python",
        })
        assert resp.status_code == 200
        b = resp.json()
        assert b["status"] == "PARSED_SUCCESSFULLY"
        assert b["functions"] == []
        assert b["classes"] == []

    def test_unsupported_language_returns_parser_fallback(self, client):
        resp = client.post("/api/playground/parse", json={
            "content": "fn main() {}",
            "filename": "main.rs",
            "language": "rust",
        })
        assert resp.status_code == 200
        b = resp.json()
        assert b["status"] == "PARSER_FALLBACK"
        assert "No adapter registered" in b["error"]


# ===========================================================================
# DEF-04: Nested Scope Attribution
# ===========================================================================

class TestDefect04NestedScopeAttribution:
    """Verifies that nested functions, classes, and closures have correct parent scope attribution."""

    def test_nested_function_parent_is_enclosing_function(self):
        code = """
class Container:
    def outer_func(self):
        def inner_func(x):
            def deeply_nested(y):
                return y * 2
            return deeply_nested(x) + 1
        return inner_func(10)
"""
        adapter = PythonASTAdapter()
        res = adapter.parse(code, "scopes.py")
        syms = {s.name: s for s in res.symbols}

        assert "Container" in syms
        assert syms["Container"].parent_symbol is None

        assert "outer_func" in syms
        assert syms["outer_func"].parent_symbol == "Container"

        assert "inner_func" in syms
        assert syms["inner_func"].parent_symbol == "outer_func"

        assert "deeply_nested" in syms
        assert syms["deeply_nested"].parent_symbol == "inner_func"

    def test_async_nested_function_parent_attribution(self):
        code = """
async def fetch_all():
    async def fetch_one(url):
        return url
    return await fetch_one("http://example.com")
"""
        adapter = PythonASTAdapter()
        res = adapter.parse(code, "async_scopes.py")
        syms = {s.name: s for s in res.symbols}

        assert syms["fetch_all"].parent_symbol is None
        assert syms["fetch_one"].parent_symbol == "fetch_all"


# ===========================================================================
# PHASE 3: Deterministic Language Resolution Policy (API001 Reconciliation)
# ===========================================================================

class TestLanguageResolutionPolicy:
    """Verifies deterministic language resolution hierarchy."""

    def test_matching_extension_and_language_hint(self, client):
        resp = client.post("/api/playground/parse", json={
            "content": "def f(): pass",
            "filename": "code.py",
            "language": "python",
        })
        assert resp.status_code == 200
        b = resp.json()
        assert b["detected_language"] == "python"
        assert b["status"] == "PARSED_SUCCESSFULLY"

    def test_conflicting_extension_and_language_hint(self, client):
        """API001 Scenario: Explicit language='javascript' requested for Python source 'x.py'.
        Policy: Client-requested language takes precedence.
        Because Python source is invalid JavaScript, the JavaScript grammar reports SYNTAX_ERROR.
        """
        resp = client.post("/api/playground/parse", json={
            "content": "def add(a,b): return a+b",
            "filename": "x.py",
            "language": "javascript",
        })
        assert resp.status_code == 200
        b = resp.json()
        assert b["detected_language"] == "javascript"
        assert b["status"] == "SYNTAX_ERROR"
        assert b["error"] is not None

    def test_missing_language_hint_infers_from_extension(self, client):
        resp = client.post("/api/playground/parse", json={
            "content": "def add(a,b): return a+b",
            "filename": "math_utils.py",
            "language": None,
        })
        assert resp.status_code == 200
        b = resp.json()
        assert b["detected_language"] == "python"
        assert b["status"] == "PARSED_SUCCESSFULLY"

    def test_missing_extension_uses_explicit_language_hint(self, client):
        resp = client.post("/api/playground/parse", json={
            "content": "def add(a,b): return a+b",
            "filename": "unknown_file",
            "language": "python",
        })
        assert resp.status_code == 200
        b = resp.json()
        assert b["detected_language"] == "python"
        assert b["status"] == "PARSED_SUCCESSFULLY"
