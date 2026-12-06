"""PINOCCHIO Token Optimizer — Universal Multi-Language AST Adapter Interface.

Defines the common, language-independent data structures and abstract adapter
for extracting symbol definitions, function boundaries, imports, call graphs,
and uncertainty signals across programming languages.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Set, Tuple


class GrammarUnavailableError(ImportError):
    """Raised when an AST adapter for a specific language is requested but its grammar is not installed."""

    def __init__(self, language: str, package_name: str, hint: Optional[str] = None) -> None:
        msg = (
            f"AST parsing for language '{language}' requires optional package '{package_name}'. "
            f"Install it with: pip install {package_name} (or pip install token-optimizer[treesitter])."
        )
        if hint:
            msg += f" Note: {hint}"
        super().__init__(msg)
        self.language = language
        self.package_name = package_name


@dataclass(frozen=True)
class SourceSpan:
    """Precise source code anchor matching PINOCCHIO Rule R1.1 provenance."""
    start_line: int
    end_line: int
    start_col: int = 0
    end_col: int = 0
    start_byte: int = 0
    end_byte: int = 0

    def contains_line(self, line: int) -> bool:
        return self.start_line <= line <= self.end_line


@dataclass
class SymbolDefinition:
    """Language-independent symbol declaration."""
    name: str
    kind: str  # "function", "method", "class", "interface", "struct", "variable", "constant"
    span: SourceSpan
    parent_symbol: Optional[str] = None
    is_exported: bool = False
    docstring: Optional[str] = None


@dataclass
class FunctionBoundary:
    """Exact function or method boundaries with signature parameters."""
    name: str
    span: SourceSpan
    parameters: List[str] = field(default_factory=list)
    is_async: bool = False
    is_method: bool = False
    parent_class: Optional[str] = None
    return_type: Optional[str] = None


@dataclass
class ImportRelationship:
    """Cross-module dependency representation."""
    module_path: str
    imported_symbols: List[str] = field(default_factory=list)
    alias: Optional[str] = None
    is_wildcard: bool = False
    span: Optional[SourceSpan] = None


@dataclass
class CallRelationship:
    """Invocation edge for call-graph construction."""
    caller_symbol: Optional[str]
    callee_name: str
    span: SourceSpan
    is_dynamic: bool = False  # e.g. obj[method](), reflection, eval
    argument_count: int = 0
    callee_receiver: Optional[str] = None  # e.g. "this.svc", "axios"
    is_framework_call: bool = False       # e.g. "describe", "it", "test", "expect"
    is_resolved: bool = True


@dataclass
class ParsedASTResult:
    """Language-agnostic AST parse summary consumed by Token Optimizer."""
    language: str
    source_code: str
    file_path: Optional[str] = None
    symbols: List[SymbolDefinition] = field(default_factory=list)
    functions: List[FunctionBoundary] = field(default_factory=list)
    imports: List[ImportRelationship] = field(default_factory=list)
    calls: List[CallRelationship] = field(default_factory=list)
    parse_confidence: float = 1.0  # Degrades upon syntax errors or unparsed tokens
    syntax_errors: List[str] = field(default_factory=list)
    unsupported_features: List[str] = field(default_factory=list)
    has_uncertain_dependencies: bool = False

    def get_defined_symbols(self) -> Set[str]:
        """Returns all declared symbol names."""
        return {s.name for s in self.symbols}

    def get_referenced_symbols(self) -> Set[str]:
        """Returns all callee identifiers and imported symbol names."""
        refs: Set[str] = {c.callee_name for c in self.calls}
        for imp in self.imports:
            refs.update(imp.imported_symbols)
        return refs

    def get_callees(self) -> Set[str]:
        """Returns direct function/method call target names."""
        return {c.callee_name for c in self.calls}

    def get_function_at_line(self, line: int) -> Optional[FunctionBoundary]:
        """Resolves innermost enclosing function boundary for a given line."""
        matching = [f for f in self.functions if f.span.contains_line(line)]
        if not matching:
            return None
        # Return innermost (shortest span)
        return min(matching, key=lambda f: (f.span.end_line - f.span.start_line))


class BaseASTAdapter(ABC):
    """Abstract language parser adapter providing a unified AST contract."""

    @property
    @abstractmethod
    def language_name(self) -> str:
        """Name of the supported language (e.g. 'python', 'javascript', 'java')."""
        pass

    @property
    @abstractmethod
    def supported_file_extensions(self) -> Tuple[str, ...]:
        """File extensions mapped to this adapter (e.g. ('.js', '.mjs', '.cjs'))."""
        pass

    @abstractmethod
    def parse(self, source_code: str, file_path: Optional[str] = None) -> ParsedASTResult:
        """Parses source code string into language-independent AST contract."""
        pass
