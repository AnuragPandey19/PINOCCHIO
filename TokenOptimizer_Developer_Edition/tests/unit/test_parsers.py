"""Tests for AST parsing and symbol extraction across languages."""

import pytest
from token_optimizer.adapters.parser_registry import get_global_registry
from token_optimizer.adapters.python_adapter import PythonASTAdapter

def test_python_ast_parsing():
    adapter = PythonASTAdapter()
    code = """
class Worker:
    def execute(self, task_id: str):
        return True

def run():
    w = Worker()
    return w.execute('123')
"""
    result = adapter.parse(code, "worker.py")
    assert result.language == "python"
    assert result.parse_confidence > 0.9
    names = {s.name for s in result.symbols}
    assert "Worker" in names
    assert "execute" in names
    assert "run" in names

def test_registry_detection():
    registry = get_global_registry()
    assert registry.detect_language("x = 1", "test.py") == "python"
    assert registry.detect_language("function f() {}", "test.js") == "javascript"
    assert registry.detect_language("public class A {}", "A.java") == "java"
