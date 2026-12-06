"""AST and structural dependency analyzer for Python and polyglot code.

Extracts functions, classes, line spans, callers, callees, imports, error handling,
and referenced symbols.
"""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass, field
from typing import Any


@dataclass
class CodeDefinition:
    """A function, method, or class defined in a source file."""

    name: str
    kind: str  # "function", "async_function", "class", "method"
    start_line: int
    end_line: int
    enclosing_class: str | None = None
    node: Any = None

    @property
    def qualified_name(self) -> str:
        if self.enclosing_class:
            return f"{self.enclosing_class}.{self.name}"
        return self.name


@dataclass
class FileImports:
    """Imports present in a source file."""

    modules: list[str] = field(default_factory=list)
    symbols: dict[str, str] = field(default_factory=dict)  # symbol -> module


@dataclass
class StructuralDependencies:
    """Dependencies and structural relationships around a changed symbol."""

    callees: list[str] = field(default_factory=list)
    callers: list[str] = field(default_factory=list)
    imported_modules: list[str] = field(default_factory=list)
    relevant_classes: list[str] = field(default_factory=list)
    error_handling: list[str] = field(default_factory=list)
    referenced_symbols: list[str] = field(default_factory=list)


class ASTVisitor(ast.NodeVisitor):
    """Walks Python AST to discover all definitions, spans, and parents."""

    def __init__(self, source_lines: list[str]) -> None:
        self.source_lines = source_lines
        self.definitions: list[CodeDefinition] = []
        self._class_stack: list[str] = []

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        start_line = node.lineno
        end_line = getattr(node, "end_lineno", node.lineno)
        enclosing = self._class_stack[-1] if self._class_stack else None
        defn = CodeDefinition(
            name=node.name,
            kind="class",
            start_line=start_line,
            end_line=end_line,
            enclosing_class=enclosing,
            node=node,
        )
        self.definitions.append(defn)

        self._class_stack.append(node.name)
        self.generic_visit(node)
        self._class_stack.pop()

    def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
        self._record_function(node, "function")
        self.generic_visit(node)

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
        self._record_function(node, "async_function")
        self.generic_visit(node)

    def _record_function(
        self,
        node: ast.FunctionDef | ast.AsyncFunctionDef,
        default_kind: str,
    ) -> None:
        start_line = node.lineno
        end_line = getattr(node, "end_lineno", node.lineno)
        enclosing = self._class_stack[-1] if self._class_stack else None
        kind = "method" if enclosing else default_kind

        defn = CodeDefinition(
            name=node.name,
            kind=kind,
            start_line=start_line,
            end_line=end_line,
            enclosing_class=enclosing,
            node=node,
        )
        self.definitions.append(defn)


def extract_definitions(source_code: str) -> list[CodeDefinition]:
    """Parse source code and return all top-level and nested code definitions."""
    if not source_code or not source_code.strip():
        return []

    lines = source_code.splitlines()
    try:
        tree = ast.parse(source_code)
        visitor = ASTVisitor(lines)
        visitor.visit(tree)
    except SyntaxError:
        # Fallback regex parser for non-Python or syntax-invalid source
        return _regex_extract_definitions(lines)
    else:
        return visitor.definitions


def _regex_extract_definitions(lines: list[str]) -> list[CodeDefinition]:
    definitions: list[CodeDefinition] = []
    func_pattern = re.compile(r"^\s*(?:async\s+)?def\s+([a-zA-Z_][a-zA-Z0-9_]*)\s*\(")
    class_pattern = re.compile(r"^\s*class\s+([a-zA-Z_][a-zA-Z0-9_]*)\s*[:\(]")

    current_class: str | None = None
    class_indent = 0

    for idx, line in enumerate(lines, start=1):
        indent = len(line) - len(line.lstrip())

        if (
            current_class
            and indent <= class_indent
            and line.strip()
            and not line.strip().startswith("#")
        ):
            current_class = None

        class_match = class_pattern.match(line)
        if class_match:
            cname = class_match.group(1)
            current_class = cname
            class_indent = indent
            definitions.append(
                CodeDefinition(
                    name=cname,
                    kind="class",
                    start_line=idx,
                    end_line=min(idx + 50, len(lines)),
                )
            )
            continue

        func_match = func_pattern.match(line)
        if func_match:
            fname = func_match.group(1)
            kind = "method" if current_class else "function"
            definitions.append(
                CodeDefinition(
                    name=fname,
                    kind=kind,
                    start_line=idx,
                    end_line=min(idx + 30, len(lines)),
                    enclosing_class=current_class,
                )
            )

    return definitions


def extract_imports(source_code: str) -> FileImports:
    """Extract imported modules and imported symbols from source code."""
    file_imports = FileImports()
    if not source_code:
        return file_imports

    try:
        tree = ast.parse(source_code)
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    file_imports.modules.append(alias.name)
            elif isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                file_imports.modules.append(mod)
                for alias in node.names:
                    file_imports.symbols[alias.name] = mod
    except SyntaxError:
        # Regex fallback
        for line in source_code.splitlines():
            line = line.strip()
            if line.startswith("import "):
                mod = line[7:].split(",")[0].split(" as ")[0].strip()
                file_imports.modules.append(mod)
            elif line.startswith("from "):
                parts = line.split()
                if len(parts) >= 4 and parts[2] == "import":
                    mod = parts[1]
                    syms = [s.strip() for s in parts[3].split(",")]
                    file_imports.modules.append(mod)
                    for s in syms:
                        file_imports.symbols[s] = mod

    return file_imports


def extract_callees_from_node(node: Any) -> list[str]:
    """Find all functions/methods called within an AST node."""
    if not isinstance(node, ast.AST):
        return []

    callees: set[str] = set()
    for child in ast.walk(node):
        if isinstance(child, ast.Call):
            func = child.func
            if isinstance(func, ast.Name):
                callees.add(func.id)
            elif isinstance(func, ast.Attribute):
                callees.add(func.attr)
    return sorted(callees)


def extract_error_handling_from_node(node: Any) -> list[str]:
    """Find try/except blocks and exception types handled or raised within an AST node."""
    if not isinstance(node, ast.AST):
        return []

    handlers: list[str] = []
    for child in ast.walk(node):
        if isinstance(child, ast.Try):
            for handler in child.handlers:
                if handler.type is not None:
                    if isinstance(handler.type, ast.Name):
                        handlers.append(f"except {handler.type.id}")
                    elif isinstance(handler.type, ast.Attribute):
                        handlers.append(f"except {handler.type.attr}")
                    elif isinstance(handler.type, ast.Tuple):
                        names = [
                            elt.id if isinstance(elt, ast.Name) else getattr(elt, "attr", "...")
                            for elt in handler.type.elts
                        ]
                        handlers.append(f"except ({', '.join(names)})")
                else:
                    handlers.append("except (bare)")
        elif isinstance(child, ast.Raise) and child.exc is not None:
            if isinstance(child.exc, ast.Name):
                handlers.append(f"raise {child.exc.id}")
            elif isinstance(child.exc, ast.Call):
                if isinstance(child.exc.func, ast.Name):
                    handlers.append(f"raise {child.exc.func.id}")
                elif isinstance(child.exc.func, ast.Attribute):
                    handlers.append(f"raise {child.exc.func.attr}")

    return list(dict.fromkeys(handlers))


def extract_symbols_from_text(code_snippet: str) -> list[str]:
    """Extract identifier tokens referenced within a code snippet."""
    # Find all Python-like identifier tokens
    tokens = re.findall(r"\b[a-zA-Z_][a-zA-Z0-9_]*\b", code_snippet)
    keywords = {
        "def",
        "class",
        "return",
        "if",
        "elif",
        "else",
        "for",
        "while",
        "in",
        "try",
        "except",
        "finally",
        "raise",
        "import",
        "from",
        "as",
        "with",
        "and",
        "or",
        "not",
        "is",
        "None",
        "True",
        "False",
        "pass",
        "break",
        "continue",
        "async",
        "await",
        "yield",
        "lambda",
        "global",
        "nonlocal",
        "assert",
        "self",
        "cls",
    }
    return sorted({t for t in tokens if t not in keywords and len(t) > 1})


def find_callers_in_source(all_definitions: list[CodeDefinition], target_symbol: str) -> list[str]:
    """Find which other functions/methods in the file call target_symbol."""
    callers: list[str] = []
    for defn in all_definitions:
        if defn.name == target_symbol:
            continue
        if defn.node and isinstance(defn.node, ast.AST):
            callees = extract_callees_from_node(defn.node)
            if target_symbol in callees:
                callers.append(defn.qualified_name)
    return callers
