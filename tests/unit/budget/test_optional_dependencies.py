"""Tests verifying optional Tree-Sitter dependencies and graceful degradation."""

from unittest.mock import patch
import pytest

from pinocchio.ingest.ast.base_ast_adapter import GrammarUnavailableError
from pinocchio.ingest.ast.parser_registry import ParserRegistry, get_global_registry
from pinocchio.ingest.ast.python_adapter import PythonASTAdapter
from pinocchio.budget.compressor import SyntaxAwareCompressor


class TestOptionalDependencies:
    """Verifies that the package functions without Tree-Sitter and raises explicit errors when needed."""

    def test_python_ast_always_works_without_treesitter(self) -> None:
        """Python AST parsing uses only standard library `ast`."""
        adapter = PythonASTAdapter()
        code = "def add(a: int, b: int) -> int:\n    return a + b\n"
        res = adapter.parse(code, "test.py")

        assert res.language == "python"
        assert res.parse_confidence == 1.0
        assert len(res.symbols) == 1
        assert res.symbols[0].name == "add"

    def test_missing_grammar_raises_explicit_error(self) -> None:
        """When tree-sitter-java is simulated as unavailable, JavaASTAdapter raises GrammarUnavailableError."""
        with patch.dict("sys.modules", {"tree_sitter_java": None}):
            with pytest.raises(GrammarUnavailableError) as exc_info:
                from pinocchio.ingest.ast.java_adapter import JavaASTAdapter
                JavaASTAdapter()

            err = exc_info.value
            assert "tree-sitter-java" in str(err)
            assert err.language == "java"

    def test_registry_handles_missing_grammar_explicitly(self) -> None:
        """Registry does not silently fall back to Python AST for Java code when Java parser is missing."""
        registry = ParserRegistry()
        with patch.dict("sys.modules", {"tree_sitter_java": None}):
            # Requesting Java parsing when grammar is missing raises GrammarUnavailableError
            with pytest.raises(GrammarUnavailableError):
                registry.parse("public class Foo {}", "Foo.java", language="java")

    def test_syntax_compressor_safe_fallback(self) -> None:
        """Syntax compressor preserves non-Python code verbatim if parser is unavailable."""
        compressor = SyntaxAwareCompressor()
        # Mock parsers as empty (as if tree-sitter is missing)
        compressor._parsers = {}

        java_code = "public class A { public void run() { System.out.println(1); } }"
        compressed = compressor.compress(java_code, language="java")
        # Invariant: Safe lossless fallback when grammar is absent
        assert compressed == java_code
