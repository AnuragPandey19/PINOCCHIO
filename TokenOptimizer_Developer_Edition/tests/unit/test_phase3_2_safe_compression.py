"""
PINOCCHIO v2.4 — Phase 3.2 Safe AST Compression Regression Test Suite.

Covers all required Phase 3.2 cases:
- Multiple blank lines
- Trailing whitespace
- Leading indentation preservation
- Python multiline expressions
- Strings containing multiple spaces
- Triple-quoted strings
- Comments containing TODO/FIXME
- Python encoding declarations
- noqa and type: ignore
- JavaScript template literals
- C/C++ preprocessor directives
- Java comments and annotations
- Syntax-invalid compressed output fallback (Python & Tree-Sitter)
- Cases where compression produces no token savings
"""

from __future__ import annotations

import ast
from unittest.mock import patch

import pytest

from token_optimizer.algorithms.syntax_aware_compressor import (
    get_global_compressor,
    syntax_aware_compress,
    syntax_aware_compress_evaluated,
)


class TestPythonFormattingAndCommentSafety:

    def test_multiple_blank_lines_and_trailing_whitespace_reduced(self):
        code = (
            "def compute(x):    \n"
            "\n\n\n"
            "    y = x + 1   \t \n"
            "\n\n\n"
            "    return y   \n\n\n"
        )
        res = syntax_aware_compress(code, language="python")
        ast.parse(res)
        assert "\n\n\n" not in res
        for line in res.splitlines():
            assert line == line.rstrip(" \t"), f"Trailing whitespace remained: {line!r}"
        assert "    y = x + 1" in res
        assert "    return y" in res

    def test_leading_indentation_and_multiline_expressions_preserved(self):
        code = (
            "def calc(a, b, c):\n"
            "    # trivial comment to strip\n"
            "    total = (\n"
            "        a +\n"
            "        b +\n"
            "        c\n"
            "    )\n"
            "    return total\n"
        )
        res = syntax_aware_compress(code, language="python")
        ast.parse(res)
        assert "trivial comment" not in res
        assert "    total = (\n        a +\n        b +\n        c\n    )" in res
        assert "    return total" in res

    def test_strings_with_multiple_spaces_and_hash_preserved(self):
        code = (
            "def banner():\n"
            "    msg = 'hello     world   # not a comment'\n"
            "    return msg\n"
        )
        res = syntax_aware_compress(code, language="python")
        ast.parse(res)
        assert "'hello     world   # not a comment'" in res

    def test_triple_quoted_strings_preserved_verbatim(self):
        code = (
            'def template():\n'
            '    doc = """line 1   \n'
            '\n\n'
            '    # still inside string\n'
            '    line 2"""\n'
            '    return doc\n'
        )
        res = syntax_aware_compress(code, language="python")
        ast.parse(res)
        assert '"""line 1   \n\n\n    # still inside string\n    line 2"""' in res

    def test_todo_fixme_encoding_noqa_type_ignore_preserved(self):
        code = (
            "# -*- coding: utf-8 -*-\n"
            "def check(x: int):  # noqa: E501\n"
            "    # TODO: tighten bounds\n"
            "    # FIXME: handle negative edge\n"
            "    # trivial debug comment\n"
            "    val: int = x  # type: ignore[assignment]\n"
            "    return val\n"
        )
        res = syntax_aware_compress(code, language="python")
        ast.parse(res)
        assert "# -*- coding: utf-8 -*-" in res
        assert "# noqa: E501" in res
        assert "# TODO: tighten bounds" in res
        assert "# FIXME: handle negative edge" in res
        assert "# type: ignore[assignment]" in res
        assert "trivial debug comment" not in res


class TestTreeSitterFormattingAndLanguageSafety:

    def test_javascript_template_literals_preserved(self):
        js_code = (
            "function formatMsg(name) {\n"
            "    // nonessential comment\n"
            "\n\n\n"
            "    const msg = `Hello   ${name}\n\n\n    // inside template`;\n"
            "    return msg;\n"
            "}\n"
        )
        comp = get_global_compressor()
        parser = comp._parsers["javascript"]
        res = syntax_aware_compress(js_code, language="javascript")
        assert not parser.parse(res.encode("utf-8")).root_node.has_error
        assert "nonessential comment" not in res
        assert "`Hello   ${name}\n\n\n    // inside template`" in res
        assert "return msg;" in res

    def test_cpp_preprocessor_directives_preserved(self):
        cpp_code = (
            "#include <vector>\n"
            "#define MAX_ITEMS 100\n"
            "#ifdef DEBUG\n"
            "// nonessential debug comment\n"
            "int get_max() {\n"
            "\n\n\n"
            "    return MAX_ITEMS;\n"
            "}\n"
            "#endif\n"
        )
        comp = get_global_compressor()
        parser = comp._parsers["cpp"]
        res = syntax_aware_compress(cpp_code, language="cpp")
        assert not parser.parse(res.encode("utf-8")).root_node.has_error
        assert "#include <vector>" in res
        assert "#define MAX_ITEMS 100" in res
        assert "#ifdef DEBUG" in res
        assert "#endif" in res
        assert "nonessential debug comment" not in res
        assert "return MAX_ITEMS;" in res

    def test_java_annotations_javadoc_preserved_and_trivial_comments_removed(self):
        java_code = (
            "public class Account {\n"
            "    /**\n"
            "     * Contractual Javadoc.\n"
            "     */\n"
            "    @Override\n"
            "    public int hashCode() {\n"
            "        // trivial inline comment\n"
            "\n\n\n"
            "        return 42;\n"
            "    }\n"
            "}\n"
        )
        comp = get_global_compressor()
        parser = comp._parsers["java"]
        res = syntax_aware_compress(java_code, language="java")
        assert not parser.parse(res.encode("utf-8")).root_node.has_error
        assert "@Override" in res
        assert "Contractual Javadoc." in res
        assert "trivial inline comment" not in res
        assert "return 42;" in res


class TestPostCompressionValidationAndFallback:

    def test_python_invalid_post_compression_falls_back_to_original(self):
        code = "def ok():\n    return 1\n"
        comp = get_global_compressor()
        with patch.object(comp, "_safe_format_compress_python", return_value="def broken(:::\n"):
            res = comp.compress(code, language="python")
        assert res == code

    def test_treesitter_invalid_post_compression_falls_back_to_original(self):
        js_code = "function ok() {\n    return 1;\n}\n"
        comp = get_global_compressor()
        with patch.object(comp, "_safe_format_compress_treesitter", return_value=None):
            res = comp.compress(js_code, language="javascript")
        assert res == js_code

    def test_no_token_savings_retains_original(self):
        code = "def add(a, b):\n    return a + b\n"
        eval_res = syntax_aware_compress_evaluated(code, language="python")
        assert eval_res.accepted is False
        assert eval_res.chosen_representation == "original"
        assert eval_res.compression_savings == 0
        assert eval_res.final_code == code
        assert eval_res.original_tokens == eval_res.final_tokens
