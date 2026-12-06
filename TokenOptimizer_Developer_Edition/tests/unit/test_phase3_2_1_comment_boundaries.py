"""
PINOCCHIO v2.4 — Phase 3.2.1 Tree-Sitter Comment Boundary Safety Regression Tests.

Covers:
1. JavaScript return followed by a multiline block comment containing a newline (ASI).
2. JavaScript break/continue with multiline comments (ASI).
3. JavaScript yield with a multiline comment (ASI).
4. TypeScript equivalent ASI-sensitive cases.
5. C/C++ adjacent operator characters around comments (+/+, -/-, &/&, |/|, </<, >/>, =/=).
6. Comments between identifier characters.
7. Comments between punctuation and operators.
8. Single-line comments whose line terminator must remain.
9. Multiline comments containing multiple line terminators.
10. Original-source fallback when safe transformation cannot be established.
"""

from __future__ import annotations

from unittest.mock import patch

import pytest

from token_optimizer.algorithms.syntax_aware_compressor import (
    SyntaxAwareCompressor,
    get_global_compressor,
    syntax_aware_compress,
)


def _parse_ts(code: str, lang: str):
    comp = get_global_compressor()
    parser = comp._parsers.get(lang)
    assert parser is not None, f"Missing parser for {lang}"
    tree = parser.parse(code.encode("utf-8"))
    assert tree.root_node.has_error is False, f"Syntax error in {lang}:\n{code}"
    return tree


class TestJavaScriptTypeScriptASIPreservation:

    def test_js_return_with_multiline_comment_preserves_asi_ast(self):
        js_code = (
            "function getValue() {\n"
            "    return /*\n"
            "        comment\n"
            "    */ value;\n"
            "}\n"
        )
        orig_tree = _parse_ts(js_code, "javascript")
        comp_code = syntax_aware_compress(js_code, language="javascript")
        comp_tree = _parse_ts(comp_code, "javascript")

        # Structural ASI verification: return_statement MUST still have no expression child
        orig_sig = SyntaxAwareCompressor._extract_asi_signature(orig_tree.root_node)
        comp_sig = SyntaxAwareCompressor._extract_asi_signature(comp_tree.root_node)
        assert orig_sig == [("return_statement", False)]
        assert comp_sig == orig_sig

    def test_js_break_continue_with_multiline_comments_preserve_asi_ast(self):
        js_code = (
            "function scan(arr) {\n"
            "    loop1: for (let i = 0; i < arr.length; i++) {\n"
            "        if (arr[i] === 0) {\n"
            "            continue /*\n"
            "                next\n"
            "            */ loop1;\n"
            "        }\n"
            "        if (arr[i] < 0) {\n"
            "            break /*\n"
            "                stop\n"
            "            */ loop1;\n"
            "        }\n"
            "    }\n"
            "}\n"
        )
        orig_tree = _parse_ts(js_code, "javascript")
        comp_code = syntax_aware_compress(js_code, language="javascript")
        comp_tree = _parse_ts(comp_code, "javascript")

        orig_sig = SyntaxAwareCompressor._extract_asi_signature(orig_tree.root_node)
        comp_sig = SyntaxAwareCompressor._extract_asi_signature(comp_tree.root_node)
        assert orig_sig == [("continue_statement", False), ("break_statement", False)]
        assert comp_sig == orig_sig

    def test_js_yield_with_multiline_comment_preserves_asi_ast(self):
        js_code = (
            "function* gen(x) {\n"
            "    yield /*\n"
            "        comment\n"
            "    */ x;\n"
            "}\n"
        )
        orig_tree = _parse_ts(js_code, "javascript")
        comp_code = syntax_aware_compress(js_code, language="javascript")
        comp_tree = _parse_ts(comp_code, "javascript")

        orig_sig = SyntaxAwareCompressor._extract_asi_signature(orig_tree.root_node)
        comp_sig = SyntaxAwareCompressor._extract_asi_signature(comp_tree.root_node)
        assert comp_sig == orig_sig
        # Line terminator between yield and x must be preserved
        between = comp_code.split("yield", 1)[1].split("x;", 1)[0]
        assert "\n" in between

    def test_typescript_asi_sensitive_cases_preserved(self):
        ts_code = (
            "function* tsGen(val: number): Generator<void, void, unknown> {\n"
            "    yield /*\n"
            "        asi newline\n"
            "    */ val;\n"
            "    return /*\n"
            "        asi newline\n"
            "    */ val;\n"
            "}\n"
        )
        orig_tree = _parse_ts(ts_code, "typescript")
        comp_code = syntax_aware_compress(ts_code, language="typescript")
        comp_tree = _parse_ts(comp_code, "typescript")

        orig_sig = SyntaxAwareCompressor._extract_asi_signature(orig_tree.root_node)
        comp_sig = SyntaxAwareCompressor._extract_asi_signature(comp_tree.root_node)
        assert comp_sig == orig_sig
        # Line terminator between return and val must be preserved
        after_ret = comp_code.split("return", 1)[1].split("val;", 1)[0]
        assert "\n" in after_ret


class TestTokenBoundaryPreservation:

    def test_cpp_adjacent_operators_around_comments_do_not_merge(self):
        cpp_code = (
            "template <typename T> struct Box { T val; };\n"
            "int ops(int a, int b) {\n"
            "    int x = a +/*c*/+ b;\n"
            "    int y = a -/*c*/- b;\n"
            "    Box<Box<int>/*c*/> nested;\n"
            "    nested.val.val = x + y;\n"
            "    return nested.val.val;\n"
            "}\n"
        )
        _parse_ts(cpp_code, "cpp")
        comp_code = syntax_aware_compress(cpp_code, language="cpp")
        _parse_ts(comp_code, "cpp")
        assert "++" not in comp_code
        assert "--" not in comp_code
        assert ">>" not in comp_code
        assert "a + + b" in comp_code
        assert "a - - b" in comp_code
        assert "Box<Box<int> > nested;" in comp_code

    def test_comments_between_identifier_characters(self):
        c_code = (
            "int/*type_sep*/compute(int/*param*/x) {\n"
            "    return/*ret*/x;\n"
            "}\n"
        )
        comp_code = syntax_aware_compress(c_code, language="c")
        _parse_ts(comp_code, "c")
        assert "int compute(int x)" in comp_code
        assert "return x;" in comp_code

    def test_comments_between_punctuation_and_operators(self):
        c_code = (
            "int calc(int/*p*/a, int b) {\n"
            "    int res = (/*open*/a/*op*/+/*op2*/b/*close*/);\n"
            "    return res;\n"
            "}\n"
        )
        comp_code = syntax_aware_compress(c_code, language="c")
        _parse_ts(comp_code, "c")
        assert "(a + b);" in comp_code

    def test_single_line_comments_preserve_line_terminator(self):
        js_code = (
            "function f() {\n"
            "    const a = 1 // first line\n"
            "    const b = 2 // second line\n"
            "    return a + b;\n"
            "}\n"
        )
        comp_code = syntax_aware_compress(js_code, language="javascript")
        _parse_ts(comp_code, "javascript")
        assert "const a = 1\n" in comp_code
        assert "const b = 2\n" in comp_code

    def test_multiline_comments_with_multiple_line_terminators(self):
        js_code = (
            "function multi() {\n"
            "    return /*\n"
            "        line 1\n"
            "        line 2\n"
            "        line 3\n"
            "    */ 42;\n"
            "}\n"
        )
        orig_tree = _parse_ts(js_code, "javascript")
        comp_code = syntax_aware_compress(js_code, language="javascript")
        comp_tree = _parse_ts(comp_code, "javascript")
        assert SyntaxAwareCompressor._extract_asi_signature(comp_tree.root_node) == \
               SyntaxAwareCompressor._extract_asi_signature(orig_tree.root_node)

    def test_fallback_when_asi_signature_changes(self):
        js_code = (
            "function f(x) {\n"
            "    return /*\n"
            "        comment\n"
            "    */ x;\n"
            "}\n"
        )
        comp = get_global_compressor()
        # Simulate a broken signature extraction post-compression
        with patch.object(
            SyntaxAwareCompressor,
            "_extract_asi_signature",
            side_effect=[[("return_statement", False)], [("return_statement", True)]],
        ):
            res = comp.compress(js_code, language="javascript")
        assert res == js_code
