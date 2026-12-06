"""PINOCCHIO Token Optimizer — Python AST Adapter.

Wraps Python's native `ast` and `tokenize` modules to conform to the
BaseASTAdapter contract without external dependencies.
"""

from __future__ import annotations

import ast
from typing import List, Optional, Set, Tuple

from token_optimizer.adapters.base_ast_adapter import (
    BaseASTAdapter,
    CallRelationship,
    FunctionBoundary,
    ImportRelationship,
    ParsedASTResult,
    SourceSpan,
    SymbolDefinition,
)


class PythonASTAdapter(BaseASTAdapter):
    """Native Python AST parser adapter."""

    @property
    def language_name(self) -> str:
        return "python"

    @property
    def supported_file_extensions(self) -> Tuple[str, ...]:
        return (".py", ".pyw", ".pyi")

    def parse(self, source_code: str, file_path: Optional[str] = None) -> ParsedASTResult:
        symbols: List[SymbolDefinition] = []
        functions: List[FunctionBoundary] = []
        imports: List[ImportRelationship] = []
        calls: List[CallRelationship] = []
        syntax_errors: List[str] = []
        unsupported: List[str] = []
        confidence = 1.0
        has_uncertain = False

        try:
            tree = ast.parse(source_code, filename=file_path or "<string>")
        except SyntaxError as e:
            syntax_errors.append(f"SyntaxError at line {e.lineno}: {e.msg}")
            return ParsedASTResult(
                language=self.language_name,
                source_code=source_code,
                file_path=file_path,
                parse_confidence=0.0,
                syntax_errors=syntax_errors,
                has_uncertain_dependencies=True,
            )

        # Walk AST to extract symbols, functions, calls, imports
        class _Visitor(ast.NodeVisitor):
            def __init__(self) -> None:
                self.current_class: Optional[str] = None
                self.current_function: Optional[str] = None

            def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
                self._handle_func(node, is_async=False)

            def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
                self._handle_func(node, is_async=True)

            def _handle_func(self, node: ast.FunctionDef | ast.AsyncFunctionDef, is_async: bool) -> None:
                span = SourceSpan(
                    start_line=node.lineno,
                    end_line=getattr(node, "end_lineno", node.lineno),
                    start_col=node.col_offset,
                    end_col=getattr(node, "end_col_offset", node.col_offset),
                )
                params = [arg.arg for arg in node.args.args]
                is_method = self.current_class is not None
                func_bound = FunctionBoundary(
                    name=node.name,
                    span=span,
                    parameters=params,
                    is_async=is_async,
                    is_method=is_method,
                    parent_class=self.current_class,
                )
                functions.append(func_bound)

                parent_scope = self.current_function or self.current_class
                sym = SymbolDefinition(
                    name=node.name,
                    kind="method" if (is_method and not self.current_function) else "function",
                    span=span,
                    parent_symbol=parent_scope,
                )
                symbols.append(sym)

                prev_func = self.current_function
                self.current_function = node.name
                self.generic_visit(node)
                self.current_function = prev_func

            def visit_ClassDef(self, node: ast.ClassDef) -> None:
                span = SourceSpan(
                    start_line=node.lineno,
                    end_line=getattr(node, "end_lineno", node.lineno),
                    start_col=node.col_offset,
                    end_col=getattr(node, "end_col_offset", node.col_offset),
                )
                sym = SymbolDefinition(
                    name=node.name,
                    kind="class",
                    span=span,
                    parent_symbol=self.current_class,
                )
                symbols.append(sym)

                prev_class = self.current_class
                self.current_class = node.name
                self.generic_visit(node)
                self.current_class = prev_class

            def visit_Import(self, node: ast.Import) -> None:
                span = SourceSpan(start_line=node.lineno, end_line=getattr(node, "end_lineno", node.lineno))
                for alias in node.names:
                    imports.append(ImportRelationship(
                        module_path=alias.name,
                        imported_symbols=[alias.name],
                        alias=alias.asname,
                        span=span,
                    ))

            def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
                span = SourceSpan(start_line=node.lineno, end_line=getattr(node, "end_lineno", node.lineno))
                mod = node.module or ""
                syms = [alias.name for alias in node.names]
                is_wildcard = any(s == "*" for s in syms)
                imports.append(ImportRelationship(
                    module_path=mod,
                    imported_symbols=syms,
                    is_wildcard=is_wildcard,
                    span=span,
                ))

            def visit_Call(self, node: ast.Call) -> None:
                span = SourceSpan(
                    start_line=node.lineno,
                    end_line=getattr(node, "end_lineno", node.lineno),
                    start_col=node.col_offset,
                    end_col=getattr(node, "end_col_offset", node.col_offset),
                )
                callee_name = ""
                is_dyn = False
                if isinstance(node.func, ast.Name):
                    callee_name = node.func.id
                elif isinstance(node.func, ast.Attribute):
                    callee_name = node.func.attr
                else:
                    callee_name = "<dynamic_call>"
                    is_dyn = True

                if callee_name in ("eval", "exec", "getattr", "setattr"):
                    is_dyn = True

                calls.append(CallRelationship(
                    caller_symbol=self.current_function,
                    callee_name=callee_name,
                    span=span,
                    is_dynamic=is_dyn,
                    argument_count=len(node.args),
                ))
                self.generic_visit(node)

        visitor = _Visitor()
        visitor.visit(tree)

        has_uncertain = any(c.is_dynamic for c in calls)
        if has_uncertain:
            confidence = 0.95

        return ParsedASTResult(
            language=self.language_name,
            source_code=source_code,
            file_path=file_path,
            symbols=symbols,
            functions=functions,
            imports=imports,
            calls=calls,
            parse_confidence=confidence,
            syntax_errors=syntax_errors,
            unsupported_features=unsupported,
            has_uncertain_dependencies=has_uncertain,
        )
