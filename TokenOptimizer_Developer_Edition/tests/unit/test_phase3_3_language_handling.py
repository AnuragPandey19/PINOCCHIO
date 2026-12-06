"""
PINOCCHIO v2.4 — Phase 3.3 Language Handling & Parser Fallback Regression Tests.

Covers:
1. All 7 supported languages (python, javascript, typescript, tsx, java, c, cpp).
2. Missing language metadata (file extension resolution & unknown-content preservation).
3. Conflicting filename and metadata (ambiguous_conflict fallback).
4. Unsupported extensions (.rs, .go, .rb) & unsupported explicit languages.
5. Missing grammar dependencies (ImportError) vs unsupported languages.
6. Parser initialization failures.
7. Parser runtime exceptions.
8. Syntax-invalid input (Python & Tree-Sitter).
9. Stage 5 language propagation (no hardcoded language="java" in PINOCCHIO services.py).
10. Fallback observability fields and original-source preservation.
"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from token_optimizer.algorithms.syntax_aware_compressor import (
    CompressionEvaluation,
    SyntaxAwareCompressor,
    syntax_aware_compress_evaluated,
)


class TestSupportedLanguagesAndObservability:

    @pytest.mark.parametrize(
        "lang,code,expected_parser",
        [
            ("python", "def f(x):\n    # trivial\n    return x\n", "python_stdlib_ast"),
            ("javascript", "function f(x) {\n    // trivial\n    return x;\n}\n", "tree_sitter_javascript"),
            ("typescript", "function f(x: number): number {\n    // trivial\n    return x;\n}\n", "tree_sitter_typescript"),
            ("tsx", "export const C = () => {\n    // trivial\n    return <div />;\n};\n", "tree_sitter_tsx"),
            ("java", "public class A {\n    int f(int x) {\n        // trivial\n        return x;\n    }\n}\n", "tree_sitter_java"),
            ("c", "int f(int x) {\n    // trivial\n    return x;\n}\n", "tree_sitter_c"),
            ("cpp", "int f(int x) {\n    // trivial\n    return x;\n}\n", "tree_sitter_cpp"),
        ],
    )
    def test_all_supported_languages_report_accurate_observability(self, lang, code, expected_parser):
        ev = syntax_aware_compress_evaluated(code, language=lang)
        assert isinstance(ev, CompressionEvaluation)
        assert ev.detected_language == lang
        assert ev.language_resolution_source == "explicit_metadata"
        assert ev.selected_parser == expected_parser
        assert ev.parser_available is True
        assert ev.compression_attempted is True
        assert ev.fallback_used is False
        assert ev.fallback_reason is None
        assert ev.syntax_validated is True


class TestMissingAndConflictingMetadata:

    def test_missing_metadata_resolves_from_file_extension(self):
        code = "def f(x):\n    # trivial\n    return x\n"
        ev = syntax_aware_compress_evaluated(code, language=None, file_path="src/utils/helper.py")
        assert ev.detected_language == "python"
        assert ev.language_resolution_source == "file_extension"
        assert ev.selected_parser == "python_stdlib_ast"
        assert ev.fallback_used is False
        assert ev.syntax_validated is True

    def test_missing_metadata_unknown_content_never_guesses_java_or_python(self):
        # Plain text / unknown syntax without extension or metadata
        unknown_content = "just some plain arbitrary text 12345"
        ev = syntax_aware_compress_evaluated(unknown_content, language=None, file_path=None)
        assert ev.detected_language == "unknown"
        assert ev.language_resolution_source == "unknown"
        assert ev.selected_parser == "none"
        assert ev.parser_available is False
        assert ev.compression_attempted is False
        assert ev.fallback_used is True
        assert ev.fallback_reason == "unknown_language"
        assert ev.syntax_validated is False
        assert ev.final_code == unknown_content

    def test_conflicting_filename_and_metadata_triggers_ambiguous_fallback(self):
        code = "def f(x):\n    return x\n"
        ev = syntax_aware_compress_evaluated(code, language="python", file_path="src/Main.java")
        assert ev.detected_language == "ambiguous"
        assert ev.language_resolution_source == "ambiguous_conflict"
        assert ev.selected_parser == "none"
        assert ev.parser_available is False
        assert ev.compression_attempted is False
        assert ev.fallback_used is True
        assert "language_conflict" in (ev.fallback_reason or "")
        assert ev.syntax_validated is False
        assert ev.final_code == code


class TestUnsupportedAndMissingParsers:

    @pytest.mark.parametrize("ext,expected_lang", [(".rs", "rs"), (".go", "go"), (".rb", "rb")])
    def test_unsupported_extensions_preserve_original(self, ext, expected_lang):
        code = "fn main() {\n    // rust or go\n}\n"
        ev = syntax_aware_compress_evaluated(code, language=None, file_path=f"src/main{ext}")
        assert ev.detected_language == expected_lang
        assert ev.language_resolution_source == "file_extension"
        assert ev.selected_parser == "none"
        assert ev.parser_available is False
        assert ev.compression_attempted is False
        assert ev.fallback_used is True
        assert f"unsupported_language: {expected_lang}" == ev.fallback_reason
        assert ev.syntax_validated is False
        assert ev.final_code == code

    def test_missing_grammar_dependency_disclosed_and_preserves_original(self):
        with patch.dict("sys.modules", {"tree_sitter_java": None}):
            comp = SyntaxAwareCompressor()
            code = "public class A {\n    int f() { return 1; }\n}\n"
            ev = comp.compress_with_evaluation(code, language="java")
            assert ev.detected_language == "java"
            assert ev.selected_parser == "tree_sitter_java"
            assert ev.parser_available is False
            assert ev.compression_attempted is False
            assert ev.fallback_used is True
            assert "missing_grammar_dependency" in (ev.fallback_reason or "")
            assert ev.syntax_validated is False
            assert ev.final_code == code

    def test_parser_initialization_failure_disclosed_and_preserves_original(self):
        with patch("token_optimizer.algorithms.syntax_aware_compressor.Parser", side_effect=RuntimeError("abi mismatch")):
            comp = SyntaxAwareCompressor()
            code = "function f() {\n    return 1;\n}\n"
            ev = comp.compress_with_evaluation(code, language="javascript")
            assert ev.detected_language == "javascript"
            assert ev.selected_parser == "tree_sitter_javascript"
            assert ev.parser_available is False
            assert ev.compression_attempted is False
            assert ev.fallback_used is True
            assert "parser_init_failed" in (ev.fallback_reason or "")
            assert ev.syntax_validated is False
            assert ev.final_code == code


class TestParserExceptionsAndSyntaxErrors:

    def test_parser_runtime_exception_preserves_original(self):
        comp = SyntaxAwareCompressor()
        mock_parser = MagicMock()
        mock_parser.parse.side_effect = RuntimeError("unexpected parse crash")
        comp._parsers["javascript"] = mock_parser

        code = "function f() {\n    return 1;\n}\n"
        ev = comp.compress_with_evaluation(code, language="javascript")
        assert ev.parser_available is True
        assert ev.compression_attempted is True
        assert ev.fallback_used is True
        assert "parser_exception" in (ev.fallback_reason or "")
        assert ev.syntax_validated is False
        assert ev.final_code == code

    def test_syntax_invalid_python_and_treesitter_preserve_original(self):
        bad_py = "def broken(:::\n    return 1\n"
        ev_py = syntax_aware_compress_evaluated(bad_py, language="python")
        assert ev_py.fallback_used is True
        assert "syntax_error_in_input" in (ev_py.fallback_reason or "")
        assert ev_py.syntax_validated is False
        assert ev_py.final_code == bad_py

        bad_js = "function broken( { return ;;; }\n"
        ev_js = syntax_aware_compress_evaluated(bad_js, language="javascript")
        assert ev_js.fallback_used is True
        assert ev_js.fallback_reason == "syntax_error_in_input"
        assert ev_js.syntax_validated is False
        assert ev_js.final_code == bad_js


class TestStage5LanguagePropagation:

    def test_pinocchio_services_no_longer_hardcodes_java(self):
        services_path = Path(__file__).resolve().parents[3] / "PINOCCHIO" / "src" / "pinocchio" / "api" / "services.py"
        src = services_path.read_text(encoding="utf-8")
        assert 'language="java"' not in src
        assert "syntax_aware_compress_evaluated" in src
