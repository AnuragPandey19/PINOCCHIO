"""
PINOCCHIO v2.4 — Phase 3.3.1 Independent Parser Dependency Initialization Tests.

Covers:
1. JavaScript available, C++ missing.
2. Java available, C missing.
3. TypeScript available, TSX initialization failure.
4. All Tree-Sitter grammars missing, Python still available.
5. One grammar initialization exception does not disable other grammars.
6. Missing grammar preserves original source only for the affected language.
7. Fallback reason names the correct missing dependency.
8. Ambiguous JavaScript imports and Java class declarations without metadata/extension resolve to 'unknown' (not 'python').
"""

from __future__ import annotations

import ast
from unittest.mock import MagicMock, patch

import pytest

from token_optimizer.algorithms.syntax_aware_compressor import SyntaxAwareCompressor


class TestIndependentParserInitialization:

    def test_javascript_available_when_cpp_missing(self):
        with patch.dict("sys.modules", {"tree_sitter_cpp": None}):
            comp = SyntaxAwareCompressor()
            assert "javascript" in comp._parsers
            assert "cpp" not in comp._parsers

            js_code = "function f(x) {\n    // trivial\n    return x;\n}\n"
            ev_js = comp.compress_with_evaluation(js_code, language="javascript")
            assert ev_js.parser_available is True
            assert ev_js.fallback_used is False
            assert ev_js.syntax_validated is True

            cpp_code = "int f(int x) {\n    // trivial\n    return x;\n}\n"
            ev_cpp = comp.compress_with_evaluation(cpp_code, language="cpp")
            assert ev_cpp.parser_available is False
            assert ev_cpp.compression_attempted is False
            assert ev_cpp.fallback_used is True
            assert "tree_sitter_cpp" in (ev_cpp.fallback_reason or "")
            assert ev_cpp.syntax_validated is False
            assert ev_cpp.final_code == cpp_code

    def test_java_available_when_c_missing(self):
        with patch.dict("sys.modules", {"tree_sitter_c": None}):
            comp = SyntaxAwareCompressor()
            assert "java" in comp._parsers
            assert "c" not in comp._parsers

            java_code = "public class A {\n    int f(int x) {\n        // trivial\n        return x;\n    }\n}\n"
            ev_java = comp.compress_with_evaluation(java_code, language="java")
            assert ev_java.parser_available is True
            assert ev_java.fallback_used is False
            assert ev_java.syntax_validated is True

            c_code = "int f(int x) {\n    // trivial\n    return x;\n}\n"
            ev_c = comp.compress_with_evaluation(c_code, language="c")
            assert ev_c.parser_available is False
            assert ev_c.fallback_used is True
            assert "tree_sitter_c" in (ev_c.fallback_reason or "")
            assert ev_c.final_code == c_code

    def test_typescript_available_when_tsx_init_fails(self):
        import tree_sitter_typescript as real_tsts

        mock_tsts = MagicMock()
        mock_tsts.language_typescript = real_tsts.language_typescript
        mock_tsts.language_tsx.side_effect = RuntimeError("tsx abi mismatch")

        with patch.dict("sys.modules", {"tree_sitter_typescript": mock_tsts}):
            comp = SyntaxAwareCompressor()
            assert "typescript" in comp._parsers
            assert "tsx" not in comp._parsers

            ts_code = "function f(x: number): number {\n    // trivial\n    return x;\n}\n"
            ev_ts = comp.compress_with_evaluation(ts_code, language="typescript")
            assert ev_ts.parser_available is True
            assert ev_ts.fallback_used is False

            tsx_code = "export const C = () => {\n    return <div />;\n};\n"
            ev_tsx = comp.compress_with_evaluation(tsx_code, language="tsx")
            assert ev_tsx.parser_available is False
            assert ev_tsx.fallback_used is True
            assert "parser_init_failed" in (ev_tsx.fallback_reason or "")
            assert ev_tsx.final_code == tsx_code

    def test_all_treesitter_missing_python_still_available(self):
        missing = {
            "tree_sitter": None,
            "tree_sitter_javascript": None,
            "tree_sitter_typescript": None,
            "tree_sitter_java": None,
            "tree_sitter_c": None,
            "tree_sitter_cpp": None,
        }
        with patch.dict("sys.modules", missing), patch(
            "token_optimizer.algorithms.syntax_aware_compressor.HAS_TREE_SITTER", False
        ):
            comp = SyntaxAwareCompressor()
            assert len(comp._parsers) == 0

            py_code = "def f(x):\n    # trivial\n    return x\n"
            ev_py = comp.compress_with_evaluation(py_code, language="python")
            assert ev_py.parser_available is True
            assert ev_py.selected_parser == "python_stdlib_ast"
            assert ev_py.fallback_used is False
            assert ev_py.syntax_validated is True
            ast.parse(ev_py.final_code)

            js_code = "function f(x) { return x; }\n"
            ev_js = comp.compress_with_evaluation(js_code, language="javascript")
            assert ev_js.parser_available is False
            assert ev_js.fallback_used is True
            assert ev_js.final_code == js_code

    def test_one_grammar_init_exception_does_not_disable_others(self):
        mock_java = MagicMock()
        mock_java.language.side_effect = RuntimeError("corrupt java grammar")

        with patch.dict("sys.modules", {"tree_sitter_java": mock_java}):
            comp = SyntaxAwareCompressor()
            assert "java" not in comp._parsers
            assert "parser_init_failed" in comp._parser_errors.get("java", "")
            assert "javascript" in comp._parsers
            assert "typescript" in comp._parsers
            assert "c" in comp._parsers
            assert "cpp" in comp._parsers


class TestConservativeContentHeuristics:

    def test_ambiguous_js_import_without_metadata_is_unknown_not_python(self):
        js_import = "import foo from './bar';\nimport { baz } from 'pkg';\n"
        comp = SyntaxAwareCompressor()
        ev = comp.compress_with_evaluation(js_import, language=None, file_path=None)
        assert ev.detected_language == "unknown"
        assert ev.language_resolution_source == "unknown"
        assert ev.fallback_used is True
        assert ev.final_code == js_import

    def test_ambiguous_java_class_without_package_or_metadata_is_unknown_not_python(self):
        java_cls = "public class Account {\n    private int balance = 0;\n}\n"
        comp = SyntaxAwareCompressor()
        ev = comp.compress_with_evaluation(java_cls, language=None, file_path=None)
        assert ev.detected_language == "unknown"
        assert ev.language_resolution_source == "unknown"
        assert ev.fallback_used is True
        assert ev.final_code == java_cls
