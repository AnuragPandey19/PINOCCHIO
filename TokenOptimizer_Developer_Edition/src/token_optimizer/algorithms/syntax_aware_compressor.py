"""PINOCCHIO Token Optimizer — Syntax-Aware Evidence Compressor (T3).

Replaces unsafe character-based 90-character prefix truncation with AST-guided,
grammar-aware code compression across Python, JavaScript, TypeScript, Java, and C/C++.

Core Architectural Invariants:
1. Declaration & Signature Preservation:
   - Full function, method, class, interface, struct, and enum declarations.
   - Modifiers: public, private, protected, static, async, virtual, inline, explicit,
     noexcept, const, override, synchronized, final, volatile.
   - Generics & type bounds: <T extends Comparable<T>>, <T extends User>, template <typename T>.
   - Complete parameter lists: names, type annotations, default values, keyword-only markers (*),
     destructured parameters, and varargs.
   - Full return types and exception specifications (throws ..., noexcept).
   - Decorators & annotations: @property, @cache, @dataclass, @Override, @Transactional,
     @Controller, @Get, @Param, @Body, etc.

2. Contract Invariant Preservation:
   - Function docstrings and JSDocs.
   - Assertions (assert ...).
   - Guard clauses / error-throwing preconditions (if (!id) throw ..., if (amount < 0) throw ...).

3. Dependency Provenance Preservation:
   - Imports (import ..., from ... import ..., require(...)).
   - Includes (#include <...>).
   - Package statements (package ...;).
   - External service and repository call invocations (db.find(), repository.update(), etc.).

4. Safe Fallback & Zero Silent Corruption:
   - Malformed syntax or unparseable inputs return the original content intact.
   - Unknown languages fall back to safe verbatim retention.
   - Empty or whitespace inputs return empty strings cleanly.
   - Non-empty inputs are guaranteed to never produce empty output.
"""

from __future__ import annotations

import ast
import io
import re
import tokenize
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from token_optimizer.adapters.parser_registry import ParserRegistry, get_global_registry

# Tree-sitter core import (each grammar package is imported independently per language)
try:
    import tree_sitter
    from tree_sitter import Language, Node, Parser
    HAS_TREE_SITTER = True
except ImportError:
    HAS_TREE_SITTER = False


@dataclass
class LanguageResolution:
    """Deterministic language resolution outcome with provenance and conflict detection."""
    detected_language: str
    resolution_source: str          # 'explicit_metadata', 'file_extension', 'shebang', 'content_heuristic', 'ambiguous_conflict', 'unknown'
    is_supported: bool
    is_ambiguous: bool = False
    conflict_detail: Optional[str] = None


@dataclass
class CompressionEvaluation:
    """Detailed evaluation and decision metrics for a code compression operation."""
    original_code: str
    compressed_code: str
    original_tokens: int
    compressed_tokens: int
    chosen_representation: str  # 'compressed' or 'original'
    compression_savings: int    # original_tokens - compressed_tokens if chosen == 'compressed' else 0
    accepted: bool              # True if compressed_tokens < original_tokens
    reason: str                 # Explicit explanation of compression acceptance/rejection
    final_code: str             # The actual retained source representation
    final_tokens: int           # Token count of the chosen final_code
    # Phase 3.3 Language & Fallback Observability
    detected_language: str = "unknown"
    language_resolution_source: str = "unknown"
    selected_parser: str = "none"
    parser_available: bool = False
    compression_attempted: bool = False
    fallback_used: bool = False
    fallback_reason: Optional[str] = None
    syntax_validated: bool = False


class SyntaxAwareCompressor:
    """Grammar-aware code compressor for multi-language evidence retention."""

    SUPPORTED_LANGUAGES: Set[str] = {
        "python",
        "javascript",
        "typescript",
        "tsx",
        "java",
        "c",
        "cpp",
    }

    _LANGUAGE_ALIASES: Dict[str, str] = {
        "py": "python",
        "python": "python",
        "pyw": "python",
        "pyi": "python",
        "js": "javascript",
        "javascript": "javascript",
        "mjs": "javascript",
        "cjs": "javascript",
        "jsx": "javascript",
        "ts": "typescript",
        "typescript": "typescript",
        "tsx": "tsx",
        "java": "java",
        "cpp": "cpp",
        "c++": "cpp",
        "cc": "cpp",
        "cxx": "cpp",
        "hpp": "cpp",
        "h++": "cpp",
        "hh": "cpp",
        "c": "c",
        "h": "c",
    }

    # Compatible pairs when both explicit language metadata and file extension are present
    _COMPATIBLE_LANG_PAIRS: Set[Tuple[str, str]] = {
        ("cpp", "c"),    # .h header with explicit cpp metadata
        ("c", "cpp"),
        ("tsx", "typescript"),
        ("typescript", "tsx"),
    }

    def __init__(self, registry: Optional[ParserRegistry] = None) -> None:
        self._registry: ParserRegistry = registry or get_global_registry()
        self._parsers: Dict[str, Parser] = {}
        self._parser_errors: Dict[str, str] = {}
        self._init_tree_sitter_parsers()

    def _init_tree_sitter_parsers(self) -> None:
        """Initializes tree-sitter parsers independently for supported languages,
        recording missing dependencies vs initialization failures."""
        if not HAS_TREE_SITTER:
            for lang in ("javascript", "typescript", "tsx", "java", "c", "cpp"):
                self._parser_errors[lang] = f"missing_parser_dependency: tree-sitter / tree-sitter-{lang}"
            return

        # JavaScript
        try:
            import tree_sitter_javascript as tsjs
            self._parsers["javascript"] = Parser(Language(tsjs.language()))
        except ImportError as exc:
            self._parser_errors["javascript"] = f"missing_grammar_dependency: {exc}"
        except Exception as exc:
            self._parser_errors["javascript"] = f"parser_init_failed: {exc}"

        # TypeScript
        try:
            import tree_sitter_typescript as tsts
            self._parsers["typescript"] = Parser(Language(tsts.language_typescript()))
        except ImportError as exc:
            self._parser_errors["typescript"] = f"missing_grammar_dependency: {exc}"
        except Exception as exc:
            self._parser_errors["typescript"] = f"parser_init_failed: {exc}"

        # TSX
        try:
            import tree_sitter_typescript as tsts
            self._parsers["tsx"] = Parser(Language(tsts.language_tsx()))
        except ImportError as exc:
            self._parser_errors["tsx"] = f"missing_grammar_dependency: {exc}"
        except Exception as exc:
            self._parser_errors["tsx"] = f"parser_init_failed: {exc}"

        # Java
        try:
            import tree_sitter_java as tsj
            self._parsers["java"] = Parser(Language(tsj.language()))
        except ImportError as exc:
            self._parser_errors["java"] = f"missing_grammar_dependency: {exc}"
        except Exception as exc:
            self._parser_errors["java"] = f"parser_init_failed: {exc}"

        # C and C++
        try:
            import tree_sitter_c as tsc
            self._parsers["c"] = Parser(Language(tsc.language()))
        except ImportError as exc:
            self._parser_errors["c"] = f"missing_grammar_dependency: {exc}"
        except Exception as exc:
            self._parser_errors["c"] = f"parser_init_failed: {exc}"

        try:
            import tree_sitter_cpp as tscpp
            self._parsers["cpp"] = Parser(Language(tscpp.language()))
        except ImportError as exc:
            self._parser_errors["cpp"] = f"missing_grammar_dependency: {exc}"
        except Exception as exc:
            self._parser_errors["cpp"] = f"parser_init_failed: {exc}"

    @classmethod
    def _canonicalize_language(cls, language: Optional[str]) -> Optional[str]:
        if not language:
            return None
        raw = language.strip().lower()
        if raw in ("", "unknown", "auto", "none"):
            return None
        return cls._LANGUAGE_ALIASES.get(raw, raw)

    def resolve_language(
        self,
        content: str,
        language: Optional[str] = None,
        file_path: Optional[str] = None,
    ) -> LanguageResolution:
        """Deterministically resolves language from metadata, file_path extension, shebang,
        and conservative content heuristics. Never silently defaults unknown code to Java or Python."""
        explicit_lang = self._canonicalize_language(language)

        ext_lang: Optional[str] = None
        ext_raw: Optional[str] = None
        if file_path:
            ext_raw = Path(file_path).suffix.lower()
            if ext_raw:
                if ext_raw in self._registry._extension_map:
                    ext_lang = self._registry._extension_map[ext_raw]
                else:
                    # Explicit unsupported extension (e.g. .rs, .go, .rb, .md)
                    ext_lang = f"unsupported:{ext_raw}"

        # Conflict check between explicit metadata and file extension
        if explicit_lang and ext_lang:
            if explicit_lang != ext_lang and (explicit_lang, ext_lang) not in self._COMPATIBLE_LANG_PAIRS:
                return LanguageResolution(
                    detected_language="ambiguous",
                    resolution_source="ambiguous_conflict",
                    is_supported=False,
                    is_ambiguous=True,
                    conflict_detail=(
                        f"language_conflict: explicit '{explicit_lang}' "
                        f"conflicts with file extension '{ext_raw}' ('{ext_lang}')"
                    ),
                )

        if explicit_lang:
            return LanguageResolution(
                detected_language=explicit_lang,
                resolution_source="explicit_metadata",
                is_supported=explicit_lang in self.SUPPORTED_LANGUAGES,
            )

        if ext_lang:
            if ext_lang.startswith("unsupported:"):
                return LanguageResolution(
                    detected_language=ext_raw.lstrip(".") if ext_raw else "unknown",
                    resolution_source="file_extension",
                    is_supported=False,
                )
            return LanguageResolution(
                detected_language=ext_lang,
                resolution_source="file_extension",
                is_supported=ext_lang in self.SUPPORTED_LANGUAGES,
            )

        # Shebang check
        first_line = content.splitlines()[0] if content else ""
        if first_line.startswith("#!"):
            if "python" in first_line:
                return LanguageResolution("python", "shebang", True)
            if "node" in first_line:
                return LanguageResolution("javascript", "shebang", True)

        # Conservative content heuristics (only unambiguous markers; never guess)
        stripped = content.strip()
        if "package " in stripped and ("public class " in stripped or "import java." in stripped):
            return LanguageResolution("java", "content_heuristic", True)
        if "#include " in stripped:
            lang = "cpp" if ("class " in stripped or "std::" in stripped or "template<" in stripped) else "c"
            return LanguageResolution(lang, "content_heuristic", True)
        if "interface " in stripped or ": string" in stripped or ": number" in stripped or "type " in stripped:
            return LanguageResolution("typescript", "content_heuristic", True)
        if "const " in stripped or "function " in stripped or "require(" in stripped or "module.exports" in stripped:
            return LanguageResolution("javascript", "content_heuristic", True)
        if (
            re.search(r"^\s*(?:async\s+)?def\s+\w+\s*\([^)]*\)\s*(?:->\s*[^:]+)?\s*:", content, re.MULTILINE)
            or re.search(r"^\s*class\s+\w+(?:\s*\([^)]*\))?\s*:", content, re.MULTILINE)
            or re.search(r"^\s*from\s+[\w.]+\s+import\s+\w+", content, re.MULTILINE)
        ):
            return LanguageResolution("python", "content_heuristic", True)

        return LanguageResolution(
            detected_language="unknown",
            resolution_source="unknown",
            is_supported=False,
        )

    def detect_language(
        self,
        content: str,
        language: Optional[str] = None,
        file_path: Optional[str] = None,
    ) -> str:
        """Resolves canonical language name or 'unknown'/'ambiguous'."""
        return self.resolve_language(content, language=language, file_path=file_path).detected_language

    # =========================================================================
    # PYTHON COMPRESSION (Native ast & tokenize)
    # =========================================================================

    @staticmethod
    def _python_contains_protected_behavior(
        node: ast.AST,
        include_calls: bool = False,
        include_mutations: bool = False,
    ) -> bool:
        """Structural AST check for control-flow, contract, or definition nodes."""
        try_star = getattr(ast, "TryStar", ())
        protected_types = [
            ast.Return,
            ast.Raise,
            ast.Assert,
            ast.Try,
            ast.Yield,
            ast.YieldFrom,
            ast.Break,
            ast.Continue,
            ast.FunctionDef,
            ast.AsyncFunctionDef,
            ast.ClassDef,
            ast.Import,
            ast.ImportFrom,
            ast.With,
            ast.AsyncWith,
            ast.Delete,
        ]
        if try_star:
            protected_types.append(try_star)
        if include_calls:
            protected_types.append(ast.Call)
        if include_mutations:
            protected_types.extend([ast.AugAssign, ast.Assign, ast.AnnAssign])
        protected_tuple = tuple(protected_types)

        for sub in ast.walk(node):
            if isinstance(sub, protected_tuple):
                return True
        return False

    def _is_protected_python_stmt(self, stmt: ast.stmt, is_first: bool) -> bool:
        """AST-structural protection policy for Python statements (Phase 3.1)."""
        # 1. First-statement docstring
        if is_first and isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Constant) and isinstance(stmt.value.value, str):
            return True

        # 2. Control-flow exits, exceptions, assertions, yields, loop control
        try_star = getattr(ast, "TryStar", ())
        direct_protected = (
            ast.Return,
            ast.Raise,
            ast.Assert,
            ast.Try,
            ast.Yield,
            ast.YieldFrom,
            ast.Break,
            ast.Continue,
            ast.FunctionDef,
            ast.AsyncFunctionDef,
            ast.ClassDef,
            ast.Import,
            ast.ImportFrom,
            ast.Assign,
            ast.AnnAssign,
            ast.AugAssign,
            ast.Delete,
        )
        if try_star:
            direct_protected = direct_protected + (try_star,)
        if isinstance(stmt, direct_protected):
            return True

        # 3. Expressions containing calls or yields (e.g. `yield x`, `service.call()`)
        if isinstance(stmt, ast.Expr):
            for sub in ast.walk(stmt.value):
                if isinstance(sub, (ast.Call, ast.Yield, ast.YieldFrom)):
                    return True
            return False

        # 4. Complete If / Elif / Else structures when containing protected behavior or calls
        if isinstance(stmt, ast.If):
            return self._python_contains_protected_behavior(stmt, include_calls=True, include_mutations=False)

        # 5. With / AsyncWith context managers when containing protected behavior, mutations, or calls
        if isinstance(stmt, (ast.With, ast.AsyncWith)):
            return self._python_contains_protected_behavior(stmt, include_calls=True, include_mutations=True)

        # 6. For / AsyncFor / While loops when containing protected behavior (returns, raises, breaks, yields, nested defs, etc.)
        if isinstance(stmt, (ast.For, ast.AsyncFor, ast.While)):
            return self._python_contains_protected_behavior(stmt, include_calls=False, include_mutations=False)

        return False

    def _compress_python(self, source_code: str) -> str:
        """Compresses Python code by eliding unprotected calculation blocks while preserving contracts."""
        try:
            tree = ast.parse(source_code)
        except (SyntaxError, ValueError):
            return source_code

        lines = source_code.splitlines(keepends=True)
        n_lines = len(lines)
        if n_lines == 0:
            return ""

        keep_line = [True] * (n_lines + 1)

        def visit_body(stmts: List[ast.stmt], is_func_body: bool) -> None:
            if not stmts:
                return
            first_stmt = stmts[0]
            for stmt in stmts:
                if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    visit_body(stmt.body, is_func_body=True)
                elif isinstance(stmt, ast.ClassDef):
                    visit_body(stmt.body, is_func_body=False)
                elif is_func_body:
                    if self._is_protected_python_stmt(stmt, is_first=(stmt is first_stmt)):
                        # Preserve protected statement and recursively inspect any nested defs inside compound blocks
                        for sub in ast.walk(stmt):
                            if sub is not stmt and isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef)):
                                visit_body(sub.body, is_func_body=True)
                            elif sub is not stmt and isinstance(sub, ast.ClassDef):
                                visit_body(sub.body, is_func_body=False)
                    else:
                        start_l = getattr(stmt, "lineno", 1)
                        end_l = getattr(stmt, "end_lineno", start_l) or start_l
                        for l in range(start_l, end_l + 1):
                            keep_line[l] = False

        visit_body(tree.body, is_func_body=False)

        out_lines: List[str] = []
        i = 1
        while i <= n_lines:
            if keep_line[i]:
                out_lines.append(lines[i - 1])
                i += 1
            else:
                start_l = i
                while i <= n_lines and not keep_line[i]:
                    i += 1
                raw_line = lines[start_l - 1]
                indent = " " * (len(raw_line) - len(raw_line.lstrip()))
                out_lines.append(f"{indent}... # [implementation omitted]\n")

        elided_code = "".join(out_lines)
        formatted = self._safe_format_compress_python(elided_code)

        # Post-compression syntax validation (Phase 3.2)
        try:
            ast.parse(formatted)
        except (SyntaxError, ValueError):
            return source_code

        if not formatted or not formatted.strip():
            return source_code

        return formatted

    # =========================================================================
    # SAFE FORMATTING & COMMENT COMPRESSION (Phase 3.2)
    # =========================================================================

    _ESSENTIAL_COMMENT_RE = re.compile(
        r"(?:\b(?:TODO|FIXME|XXX|HACK|BUG|NOTE|WARNING|SECURITY|INVARIANT|CONTRACT|ENSURE|REQUIRE|SAFETY)\b"
        r"|coding[:=]\s*[-\w.]+"
        r"|type:\s*"
        r"|noqa\b|pylint:|mypy:|pyright:|flake8:|ruff:|pragma:|fmt:|isort:|nosec\b"
        r"|@ts-ignore|@ts-expect-error|@ts-nocheck|eslint-disable|prettier-ignore|@SuppressWarnings"
        r"|@param\b|@return\b|@throws\b|@see\b|@deprecated\b"
        r"|\[implementation omitted\]"
        r"|SPDX-License-Identifier|Copyright)",
        re.IGNORECASE,
    )

    @classmethod
    def _is_essential_comment(cls, comment_text: str, line_no: int = 0) -> bool:
        """Returns True if comment carries directives, contracts, encoding, or meaningful evidence."""
        stripped = comment_text.lstrip()
        if stripped.startswith("#!") and line_no <= 1:
            return True
        if stripped.startswith("/**") or stripped.startswith("///") or stripped.startswith("//!"):
            return True
        return bool(cls._ESSENTIAL_COMMENT_RE.search(comment_text))

    @staticmethod
    def _collapse_blank_lines_and_trailing_ws(
        text: str,
        protected_literal_lines: Set[int],
    ) -> str:
        """Strips trailing horizontal whitespace and collapses redundant blank lines
        outside multi-line string/template literals while preserving leading indentation."""
        lines = text.splitlines(keepends=True)
        if not lines:
            return text

        cleaned: List[str] = []
        consecutive_blanks = 0

        for idx, raw_line in enumerate(lines, start=1):
            if idx in protected_literal_lines:
                cleaned.append(raw_line)
                consecutive_blanks = 0
                continue

            if raw_line.endswith("\r\n"):
                body, eol = raw_line[:-2], "\r\n"
            elif raw_line.endswith("\n"):
                body, eol = raw_line[:-1], "\n"
            elif raw_line.endswith("\r"):
                body, eol = raw_line[:-1], "\r"
            else:
                body, eol = raw_line, ""

            body = body.rstrip(" \t")

            if not body:
                if not cleaned:
                    continue
                consecutive_blanks += 1
                if consecutive_blanks > 1:
                    continue
                cleaned.append(eol or "\n")
            else:
                consecutive_blanks = 0
                cleaned.append(body + eol)

        while len(cleaned) > 1 and not cleaned[-1].strip():
            cleaned.pop()

        return "".join(cleaned)

    def _safe_format_compress_python(self, code: str) -> str:
        """Token-aware Python comment and whitespace compression using stdlib tokenize."""
        if not code or not code.strip():
            return code

        multiline_str_lines: Set[int] = set()
        comment_removals: Dict[int, List[Tuple[int, int]]] = {}

        try:
            tokens = list(tokenize.generate_tokens(io.StringIO(code).readline))
        except (tokenize.TokenError, IndentationError):
            return code

        for tok in tokens:
            if tok.type == tokenize.STRING and tok.start[0] < tok.end[0]:
                for ln in range(tok.start[0], tok.end[0] + 1):
                    multiline_str_lines.add(ln)
            elif tok.type == tokenize.COMMENT:
                if not self._is_essential_comment(tok.string, line_no=tok.start[0]):
                    ln = tok.start[0]
                    comment_removals.setdefault(ln, []).append((tok.start[1], tok.end[1]))

        lines = code.splitlines(keepends=True)
        for ln, spans in comment_removals.items():
            if 1 <= ln <= len(lines):
                line = lines[ln - 1]
                for start_col, end_col in sorted(spans, reverse=True):
                    line = line[:start_col] + line[end_col:]
                lines[ln - 1] = line

        return self._collapse_blank_lines_and_trailing_ws("".join(lines), multiline_str_lines)

    @staticmethod
    def _needs_token_separator(ch_before: str, ch_after: str) -> bool:
        """Returns True if removing a single-line comment between ch_before and ch_after
        could merge adjacent tokens (identifiers, numbers, or multi-character operators)."""
        if ch_before.isspace() or ch_after.isspace():
            return False
        # Self-delimiting single-char punctuation tokens in C-family/JS/TS/Java
        if ch_before in "()[]{},;" or ch_after in "()[]{},;":
            return False
        return True

    @staticmethod
    def _extract_asi_signature(root: Node) -> List[Tuple[str, bool]]:
        """Extracts structural (node_type, has_argument) signatures for ASI-sensitive nodes."""
        asi_types = {
            "return_statement",
            "throw_statement",
            "break_statement",
            "continue_statement",
            "yield_expression",
        }
        keywords_and_punct = {"return", "throw", "break", "continue", "yield", "*", ";"}
        sig: List[Tuple[str, bool]] = []

        def walk(n: Node) -> None:
            if n.type in asi_types:
                has_arg = any(c.type not in keywords_and_punct and c.type != "comment" for c in n.children)
                sig.append((n.type, has_arg))
            for c in n.children:
                walk(c)

        walk(root)
        return sig

    def _safe_format_compress_treesitter(
        self,
        code: str,
        parser: Parser,
        lang_name: str = "",
    ) -> Optional[str]:
        """Syntax-aware Tree-Sitter comment and whitespace compression with ASI,
        token-boundary, and post-parse validation."""
        if not code or not code.strip():
            return code

        code_bytes = code.encode("utf-8")
        try:
            tree = parser.parse(code_bytes)
        except Exception:
            return None

        if tree.root_node.has_error:
            return None

        orig_asi_sig = (
            self._extract_asi_signature(tree.root_node)
            if lang_name in ("javascript", "typescript", "tsx")
            else None
        )

        comment_spans: List[Tuple[int, int]] = []
        literal_or_preproc_types = {
            "string",
            "string_literal",
            "template_string",
            "raw_string_literal",
            "text_block",
            "preproc_def",
            "preproc_function_def",
            "preproc_include",
            "preproc_if",
            "preproc_ifdef",
            "preproc_else",
            "preproc_elif",
        }

        def walk_ts(node: Node) -> None:
            if node.type == "comment":
                c_text = code_bytes[node.start_byte:node.end_byte].decode("utf-8", errors="replace")
                if not self._is_essential_comment(c_text, line_no=node.start_point.row + 1):
                    comment_spans.append((node.start_byte, node.end_byte))
                return
            for child in node.children:
                walk_ts(child)

        walk_ts(tree.root_node)

        buf = bytearray(code_bytes)
        for start_b, end_b in sorted(comment_spans, reverse=True):
            c_str = bytes(buf[start_b:end_b]).decode("utf-8", errors="replace")
            # Preserve line terminator if removed block comment spans multiple lines (ASI safety)
            if "\r\n" in c_str:
                buf[start_b:end_b] = b"\r\n"
            elif "\n" in c_str:
                buf[start_b:end_b] = b"\n"
            elif "\r" in c_str:
                buf[start_b:end_b] = b"\r"
            elif "\u2028" in c_str:
                buf[start_b:end_b] = "\u2028".encode("utf-8")
            elif "\u2029" in c_str:
                buf[start_b:end_b] = "\u2029".encode("utf-8")
            else:
                need_space = False
                if start_b > 0 and end_b < len(buf):
                    ch_before = chr(buf[start_b - 1])
                    ch_after = chr(buf[end_b])
                    need_space = self._needs_token_separator(ch_before, ch_after)
                buf[start_b:end_b] = b" " if need_space else b""

        comment_stripped = buf.decode("utf-8", errors="replace")

        try:
            tree2 = parser.parse(comment_stripped.encode("utf-8"))
        except Exception:
            return None
        if tree2.root_node.has_error:
            return None

        protected_literal_lines: Set[int] = set()

        def walk_literals(node: Node) -> None:
            if node.type in literal_or_preproc_types and node.start_point.row < node.end_point.row:
                for ln in range(node.start_point.row + 1, node.end_point.row + 2):
                    protected_literal_lines.add(ln)
            for child in node.children:
                walk_literals(child)

        walk_literals(tree2.root_node)
        formatted = self._collapse_blank_lines_and_trailing_ws(comment_stripped, protected_literal_lines)

        try:
            final_tree = parser.parse(formatted.encode("utf-8"))
        except Exception:
            return None
        if final_tree.root_node.has_error or not formatted.strip():
            return None

        if orig_asi_sig is not None:
            if self._extract_asi_signature(final_tree.root_node) != orig_asi_sig:
                return None

        return formatted

    # =========================================================================
    # TREE-SITTER COMPRESSION (JS, TS, Java, C/C++)
    # =========================================================================

    # Structural Tree-sitter node types protected across JS, TS, Java, C, and C++
    _TS_DIRECT_PROTECTED_TYPES: Set[str] = {
        "return_statement",
        "throw_statement",
        "assert_statement",
        "try_statement",
        "catch_clause",
        "finally_clause",
        "yield_expression",
        "break_statement",
        "continue_statement",
        "comment",
        "call_expression",
        "method_invocation",
        "constructor_invocation",
        "new_expression",
        "assignment_expression",
        "augmented_assignment_expression",
        "update_expression",
        "function_expression",
        "function_declaration",
        "function_definition",
        "arrow_function",
        "method_declaration",
        "lambda_expression",
        "class_declaration",
        "class_specifier",
        "import_statement",
        "import_declaration",
        "preproc_include",
        "decorator",
        "annotation",
        "marker_annotation",
        "lexical_declaration",
        "variable_declaration",
        "local_variable_declaration",
        "field_declaration",
    }

    _TS_CONTROL_FLOW_CONTAINERS: Set[str] = {
        "if_statement",
        "switch_statement",
        "switch_expression",
        "for_statement",
        "for_in_statement",
        "enhanced_for_statement",
        "while_statement",
        "do_statement",
    }

    def _is_contract_or_dep_node(self, node: Node, code_bytes: bytes) -> bool:
        """Determines if a Tree-sitter AST node represents a protected structure or dependency."""
        # Structural check: direct protected node types or declarations/definitions
        def has_protected_subtree(n: Node, allow_mutations: bool = True) -> bool:
            t = n.type
            if t in self._TS_DIRECT_PROTECTED_TYPES:
                if not allow_mutations and t in ("assignment_expression", "augmented_assignment_expression", "update_expression"):
                    pass
                else:
                    return True
            if "declaration" in t or "definition" in t:
                return True
            return any(has_protected_subtree(c, allow_mutations=allow_mutations) for c in n.children)

        if node.type in self._TS_DIRECT_PROTECTED_TYPES or "declaration" in node.type or "definition" in node.type:
            return True

        if node.type in self._TS_CONTROL_FLOW_CONTAINERS:
            return has_protected_subtree(node, allow_mutations=False)

        return has_protected_subtree(node, allow_mutations=True)

    def _compress_treesitter(self, source_code: str, lang_name: str) -> str:
        """Compresses C-family languages via Tree-sitter AST navigation."""
        parser = self._parsers.get(lang_name)
        if not parser:
            return source_code

        code_bytes = source_code.encode("utf-8")
        try:
            tree = parser.parse(code_bytes)
        except Exception:
            return source_code

        root = tree.root_node
        if root.has_error:
            # Fall back safely on syntax error
            return source_code

        lines = source_code.splitlines(keepends=True)
        n_lines = len(lines)
        if n_lines == 0:
            return ""

        keep_line = [True] * (n_lines + 1)

        body_types = {
            "statement_block",    # JS, TS
            "block",              # Java
            "compound_statement", # C, C++
        }

        def find_body_blocks(node: Node) -> List[Node]:
            blocks = []
            if node.type in body_types:
                parent = node.parent
                if parent and any(p in parent.type for p in ("function", "method", "constructor", "arrow")):
                    blocks.append(node)
            for child in node.children:
                blocks.extend(find_body_blocks(child))
            return blocks

        blocks = find_body_blocks(root)

        for block in blocks:
            # Retain single-line function definitions (e.g. inline getters)
            if block.start_point.row == block.end_point.row:
                continue

            open_brace_row = block.start_point.row + 1
            close_brace_row = block.end_point.row + 1

            for child in block.children:
                if child.type in ("{", "}"):
                    continue

                c_start_row = child.start_point.row + 1
                c_end_row = child.end_point.row + 1

                if c_start_row == open_brace_row or c_end_row == close_brace_row:
                    continue

                if not self._is_contract_or_dep_node(child, code_bytes):
                    for r in range(c_start_row, c_end_row + 1):
                        if r != open_brace_row and r != close_brace_row:
                            keep_line[r] = False

        out_lines: List[str] = []
        i = 1
        while i <= n_lines:
            if keep_line[i]:
                out_lines.append(lines[i - 1])
                i += 1
            else:
                start_l = i
                while i <= n_lines and not keep_line[i]:
                    i += 1
                raw_line = lines[start_l - 1]
                indent = " " * (len(raw_line) - len(raw_line.lstrip()))
                out_lines.append(f"{indent}// [implementation omitted]\n")

        elided_code = "".join(out_lines)
        formatted = self._safe_format_compress_treesitter(elided_code, parser, lang_name=lang_name)
        if formatted is None:
            return source_code

        return formatted

    # =========================================================================
    # PUBLIC ENTRY POINT
    # =========================================================================

    def _compress_with_diagnostics(
        self,
        content: str,
        language: Optional[str] = None,
        file_path: Optional[str] = None,
        token_budget: Optional[int] = None,
    ) -> Tuple[str, Dict[str, Any]]:
        """Compresses content and returns (result_code, observability_diagnostics)."""
        res = self.resolve_language(content, language=language, file_path=file_path)
        diag: Dict[str, Any] = {
            "detected_language": res.detected_language,
            "language_resolution_source": res.resolution_source,
            "selected_parser": "none",
            "parser_available": False,
            "compression_attempted": False,
            "fallback_used": False,
            "fallback_reason": None,
            "syntax_validated": False,
        }

        if res.is_ambiguous:
            diag["fallback_used"] = True
            diag["fallback_reason"] = res.conflict_detail or "ambiguous_language_conflict"
            return content, diag

        if not res.is_supported:
            diag["fallback_used"] = True
            diag["fallback_reason"] = (
                "unknown_language"
                if res.detected_language == "unknown"
                else f"unsupported_language: {res.detected_language}"
            )
            return content, diag

        lang = res.detected_language
        if lang == "python":
            diag["selected_parser"] = "python_stdlib_ast"
            diag["parser_available"] = True
            diag["compression_attempted"] = True
            try:
                ast.parse(content)
            except (SyntaxError, ValueError) as exc:
                diag["fallback_used"] = True
                diag["fallback_reason"] = f"syntax_error_in_input: {exc}"
                return content, diag

            result = self._compress_python(content)
            if not result or not result.strip():
                diag["fallback_used"] = True
                diag["fallback_reason"] = "empty_compression_output"
                return content, diag

            try:
                ast.parse(result)
                diag["syntax_validated"] = True
            except (SyntaxError, ValueError) as exc:
                diag["fallback_used"] = True
                diag["fallback_reason"] = f"post_compression_syntax_error: {exc}"
                return content, diag

            return result, diag

        # Tree-Sitter supported language
        diag["selected_parser"] = f"tree_sitter_{lang}"
        parser = self._parsers.get(lang)
        if parser is None:
            diag["parser_available"] = False
            diag["compression_attempted"] = False
            diag["fallback_used"] = True
            diag["fallback_reason"] = self._parser_errors.get(
                lang, f"missing_parser_dependency: tree-sitter-{lang}"
            )
            return content, diag

        diag["parser_available"] = True
        diag["compression_attempted"] = True

        try:
            in_tree = parser.parse(content.encode("utf-8"))
        except Exception as exc:
            diag["fallback_used"] = True
            diag["fallback_reason"] = f"parser_exception: {exc}"
            return content, diag

        if in_tree.root_node.has_error:
            diag["fallback_used"] = True
            diag["fallback_reason"] = "syntax_error_in_input"
            return content, diag

        result = self._compress_treesitter(content, lang)
        if not result or not result.strip():
            diag["fallback_used"] = True
            diag["fallback_reason"] = "empty_compression_output"
            return content, diag

        try:
            out_tree = parser.parse(result.encode("utf-8"))
        except Exception as exc:
            diag["fallback_used"] = True
            diag["fallback_reason"] = f"post_compression_parser_exception: {exc}"
            return content, diag

        if out_tree.root_node.has_error:
            diag["fallback_used"] = True
            diag["fallback_reason"] = "post_compression_syntax_error"
            return content, diag

        diag["syntax_validated"] = True
        return result, diag

    def compress(
        self,
        content: str,
        language: Optional[str] = None,
        token_budget: Optional[int] = None,
        file_path: Optional[str] = None,
    ) -> str:
        """Main entry point for syntax-aware code compression.
        
        Args:
            content: Raw source code string.
            language: Optional language identifier ('python', 'javascript', 'typescript', 'tsx', 'java', 'c', 'cpp').
            token_budget: Optional upper token limit.
            file_path: Optional source file path for extension-based resolution and conflict detection.
            
        Returns:
            Compressed source code string with declarations, invariants, and dependencies preserved.
        """
        if not content or not content.strip():
            return ""

        result, _ = self._compress_with_diagnostics(
            content, language=language, file_path=file_path, token_budget=token_budget
        )
        if not result or not result.strip():
            return content
        return result

    def compress_with_evaluation(
        self,
        content: str,
        language: Optional[str] = None,
        token_budget: Optional[int] = None,
        file_path: Optional[str] = None,
    ) -> CompressionEvaluation:
        """Compresses code and evaluates whether compression reduced or increased tokens,
        with full Phase 3.3 language resolution and fallback observability."""
        from token_optimizer.utils.tokenizer import count_tokens

        if not content or not content.strip():
            return CompressionEvaluation(
                original_code=content,
                compressed_code="",
                original_tokens=0,
                compressed_tokens=0,
                chosen_representation="original",
                compression_savings=0,
                accepted=False,
                reason="empty_input",
                final_code=content,
                final_tokens=0,
                detected_language="unknown",
                language_resolution_source="unknown",
                selected_parser="none",
                parser_available=False,
                compression_attempted=False,
                fallback_used=True,
                fallback_reason="empty_input",
                syntax_validated=False,
            )

        orig_tokens = count_tokens(content)
        comp_code, diag = self._compress_with_diagnostics(
            content, language=language, file_path=file_path, token_budget=token_budget
        )
        comp_tokens = count_tokens(comp_code)

        if comp_tokens < orig_tokens and not diag["fallback_used"]:
            savings = orig_tokens - comp_tokens
            pct = (savings / orig_tokens * 100) if orig_tokens > 0 else 0.0
            return CompressionEvaluation(
                original_code=content,
                compressed_code=comp_code,
                original_tokens=orig_tokens,
                compressed_tokens=comp_tokens,
                chosen_representation="compressed",
                compression_savings=savings,
                accepted=True,
                reason=f"compression_reduced_tokens (saved {savings} tokens, {pct:.1f}%)",
                final_code=comp_code,
                final_tokens=comp_tokens,
                **diag,
            )
        elif diag["fallback_used"]:
            return CompressionEvaluation(
                original_code=content,
                compressed_code=comp_code,
                original_tokens=orig_tokens,
                compressed_tokens=comp_tokens,
                chosen_representation="original",
                compression_savings=0,
                accepted=False,
                reason=f"fallback_to_original ({diag['fallback_reason']})",
                final_code=content,
                final_tokens=orig_tokens,
                **diag,
            )
        elif comp_tokens > orig_tokens:
            excess = comp_tokens - orig_tokens
            return CompressionEvaluation(
                original_code=content,
                compressed_code=comp_code,
                original_tokens=orig_tokens,
                compressed_tokens=comp_tokens,
                chosen_representation="original",
                compression_savings=0,
                accepted=False,
                reason=f"compression_increased_tokens_retained_original (compressed code was +{excess} tokens larger)",
                final_code=content,
                final_tokens=orig_tokens,
                **diag,
            )
        else:
            return CompressionEvaluation(
                original_code=content,
                compressed_code=comp_code,
                original_tokens=orig_tokens,
                compressed_tokens=comp_tokens,
                chosen_representation="original",
                compression_savings=0,
                accepted=False,
                reason="compression_no_change_retained_original (identical token count)",
                final_code=content,
                final_tokens=orig_tokens,
                **diag,
            )


# Global singleton
_GLOBAL_COMPRESSOR: Optional[SyntaxAwareCompressor] = None


def get_global_compressor() -> SyntaxAwareCompressor:
    """Returns the process-wide SyntaxAwareCompressor singleton."""
    global _GLOBAL_COMPRESSOR
    if _GLOBAL_COMPRESSOR is None:
        _GLOBAL_COMPRESSOR = SyntaxAwareCompressor()
    return _GLOBAL_COMPRESSOR


def syntax_aware_compress(
    content: str,
    language: Optional[str] = None,
    token_budget: Optional[int] = None,
    file_path: Optional[str] = None,
) -> str:
    """Universal helper function matching the TS10-B.5 compression harness interface."""
    return get_global_compressor().compress(
        content, language=language, token_budget=token_budget, file_path=file_path
    )


def syntax_aware_compress_evaluated(
    content: str,
    language: Optional[str] = None,
    token_budget: Optional[int] = None,
    file_path: Optional[str] = None,
) -> CompressionEvaluation:
    """Helper returning full CompressionEvaluation metrics and safe final representation."""
    return get_global_compressor().compress_with_evaluation(
        content, language=language, token_budget=token_budget, file_path=file_path
    )
