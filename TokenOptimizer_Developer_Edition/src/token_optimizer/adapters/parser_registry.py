"""PINOCCHIO Token Optimizer — Universal Multi-Language Parser Registry.

Provides language auto-detection, adapter instantiation, and unified parsing dispatch
across Python, JavaScript, TypeScript, Java, and C/C++.
"""

from __future__ import annotations

from pathlib import Path
from typing import Callable, Dict, List, Optional, Type

from token_optimizer.adapters.base_ast_adapter import (
    BaseASTAdapter,
    GrammarUnavailableError,
    ParsedASTResult,
)
from token_optimizer.adapters.cpp_adapter import CPPASTAdapter
from token_optimizer.adapters.java_adapter import JavaASTAdapter
from token_optimizer.adapters.javascript_adapter import JavaScriptASTAdapter
from token_optimizer.adapters.python_adapter import PythonASTAdapter
from token_optimizer.adapters.typescript_adapter import TypeScriptASTAdapter


class ParserRegistry:
    """Central registry and language detector for AST parser adapters."""

    def __init__(self) -> None:
        self._adapters: Dict[str, BaseASTAdapter] = {}
        self._adapter_factories: Dict[str, Callable[[], BaseASTAdapter]] = {}
        self._extension_map: Dict[str, str] = {}
        self._register_default_adapters()

    def _register_default_adapters(self) -> None:
        """Registers Python natively and other languages via lazy factories."""
        # 1. Python (Standard Library AST — always available)
        py_adapter = PythonASTAdapter()
        self.register_adapter(py_adapter)

        # 2. Lazy Tree-Sitter adapters (instantiated on demand)
        self.register_factory(
            "javascript",
            [".js", ".jsx", ".mjs", ".cjs"],
            lambda: JavaScriptASTAdapter(),
        )
        self.register_factory(
            "typescript",
            [".ts", ".d.ts"],
            lambda: TypeScriptASTAdapter(is_tsx=False),
        )
        self.register_factory(
            "tsx",
            [".tsx"],
            lambda: TypeScriptASTAdapter(is_tsx=True),
        )
        self.register_factory(
            "java",
            [".java"],
            lambda: JavaASTAdapter(),
        )
        self.register_factory(
            "c",
            [".c", ".h"],
            lambda: CPPASTAdapter(is_cpp=False),
        )
        self.register_factory(
            "cpp",
            [".cpp", ".hpp", ".cc", ".cxx", ".hh"],
            lambda: CPPASTAdapter(is_cpp=True),
        )

    def register_adapter(self, adapter: BaseASTAdapter) -> None:
        """Registers an already-instantiated language adapter and maps its file extensions."""
        lang = adapter.language_name.lower()
        self._adapters[lang] = adapter
        for ext in adapter.supported_file_extensions:
            self._extension_map[ext.lower()] = lang

    def register_factory(
        self,
        language: str,
        extensions: List[str],
        factory: Callable[[], BaseASTAdapter],
    ) -> None:
        """Registers a lazy factory for an optional adapter and maps its file extensions."""
        lang = language.lower()
        self._adapter_factories[lang] = factory
        for ext in extensions:
            self._extension_map[ext.lower()] = lang

    def get_adapter(self, language: str) -> Optional[BaseASTAdapter]:
        """Resolves an adapter by canonical language name.
        
        Instantiates lazy adapters on first access.
        Raises:
            GrammarUnavailableError: When requested language grammar is not installed.
        """
        lang = language.lower()
        if lang in self._adapters:
            return self._adapters[lang]

        if lang in self._adapter_factories:
            adapter = self._adapter_factories[lang]()
            self._adapters[lang] = adapter
            return adapter

        return None

    def is_language_available(self, language: str) -> bool:
        """Returns True if the language parser can be loaded without error."""
        try:
            adapter = self.get_adapter(language)
            return adapter is not None
        except GrammarUnavailableError:
            return False

    def detect_language(self, content: str, file_path: Optional[str] = None) -> str:
        """Auto-detects language based on file extension, shebang, and content heuristics."""
        # 1. File extension check
        if file_path:
            ext = Path(file_path).suffix.lower()
            if ext in self._extension_map:
                return self._extension_map[ext]

        # 2. Shebang check
        first_line = content.splitlines()[0] if content else ""
        if first_line.startswith("#!"):
            if "python" in first_line:
                return "python"
            if "node" in first_line:
                return "javascript"

        # 3. Content heuristics
        stripped = content.strip()
        if "package " in stripped and ("public class " in stripped or "import java." in stripped):
            return "java"
        if "#include " in stripped:
            if "class " in stripped or "std::" in stripped or "cout" in stripped or "template<" in stripped:
                return "cpp"
            return "c"
        if "interface " in stripped and (": string" in stripped or ": number" in stripped or "type " in stripped):
            return "typescript"
        if "const " in stripped or "function " in stripped or "let " in stripped or "require(" in stripped or "import " in stripped:
            return "javascript"
        if "def " in stripped or "class " in stripped or "import " in stripped:
            return "python"

        # Default fallback
        return "python"

    def parse(
        self,
        content: str,
        file_path: Optional[str] = None,
        language: Optional[str] = None,
    ) -> ParsedASTResult:
        """Unified parsing entrypoint for any supported language.
        
        Raises:
            GrammarUnavailableError: When the requested language grammar is missing.
            ValueError: When the language is completely unsupported.
        """
        lang = (language or self.detect_language(content, file_path)).lower()
        adapter = self.get_adapter(lang)
        if adapter is None:
            raise ValueError(f"No adapter registered for language '{lang}'.")
        return adapter.parse(content, file_path)

    def list_supported_languages(self) -> List[str]:
        """Returns sorted list of registered language identifiers."""
        langs = set(self._adapters.keys()) | set(self._adapter_factories.keys())
        return sorted(list(langs))


# Global singleton instance
_GLOBAL_REGISTRY: Optional[ParserRegistry] = None


def get_global_registry() -> ParserRegistry:
    """Returns the process-wide ParserRegistry singleton."""
    global _GLOBAL_REGISTRY
    if _GLOBAL_REGISTRY is None:
        _GLOBAL_REGISTRY = ParserRegistry()
    return _GLOBAL_REGISTRY
