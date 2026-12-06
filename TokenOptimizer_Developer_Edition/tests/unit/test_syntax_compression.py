"""Tests for syntax-aware code compressor."""

import pytest
from token_optimizer.algorithms.syntax_aware_compressor import syntax_aware_compress

def test_python_compression_preserves_declarations():
    code = """
import os

def important_logic(x: int, y: int) -> int:
    \"\"\"Important function docstring.\"\"\"
    if x < 0:
        raise ValueError("Invalid x")
    temp = x + 10
    temp2 = temp * y
    return temp2

def unreferenced_util():
    pass
"""
    compressed = syntax_aware_compress(code, language="python")
    assert "def important_logic" in compressed
    assert "Important function docstring." in compressed
    assert "import os" in compressed

def test_fallback_on_malformed_syntax():
    malformed = "def broken_func( ::: syntax error"
    res = syntax_aware_compress(malformed, language="python")
    # Must safely fall back to original without crashing
    assert res == malformed
