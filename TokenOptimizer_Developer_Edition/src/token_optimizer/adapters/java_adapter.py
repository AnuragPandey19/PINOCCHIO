"""PINOCCHIO Token Optimizer — Java Tree-Sitter Adapter.

Parses Java source files using Tree-Sitter to extract classes, interfaces, records,
methods, constructors, import relationships, method invocations, and reflection uncertainties.
"""

from __future__ import annotations

from typing import Any, List, Optional, Set, Tuple

from token_optimizer.adapters.base_ast_adapter import (
    BaseASTAdapter,
    CallRelationship,
    FunctionBoundary,
    GrammarUnavailableError,
    ImportRelationship,
    ParsedASTResult,
    SourceSpan,
    SymbolDefinition,
)


class JavaASTAdapter(BaseASTAdapter):
    """Tree-sitter parser adapter for Java (Java 8 - 21+)."""

    def __init__(self) -> None:
        try:
            from tree_sitter import Language, Parser
            import tree_sitter_java as tsj
            self._language = Language(tsj.language())
            self._parser = Parser(self._language)
        except ImportError as err:
            raise GrammarUnavailableError(
                language="java",
                package_name="tree-sitter-java",
                hint="Both 'tree-sitter' and 'tree-sitter-java' must be installed."
            ) from err

    @property
    def language_name(self) -> str:
        return "java"

    @property
    def supported_file_extensions(self) -> Tuple[str, ...]:
        return (".java",)

    def parse(self, source_code: str, file_path: Optional[str] = None) -> ParsedASTResult:
        encoded = source_code.encode("utf-8", errors="replace")
        tree = self._parser.parse(encoded)
        root = tree.root_node

        symbols: List[SymbolDefinition] = []
        functions: List[FunctionBoundary] = []
        imports: List[ImportRelationship] = []
        calls: List[CallRelationship] = []
        syntax_errors: List[str] = []
        unsupported: List[str] = []
        has_uncertain = False

        def _node_text(n: Node) -> str:
            return encoded[n.start_byte:n.end_byte].decode("utf-8", errors="replace").strip()

        def _span(n: Node) -> SourceSpan:
            return SourceSpan(
                start_line=n.start_point.row + 1,
                end_line=n.end_point.row + 1,
                start_col=n.start_point.column,
                end_col=n.end_point.column,
                start_byte=n.start_byte,
                end_byte=n.end_byte,
            )

        def _traverse(node: Node, current_class: Optional[str] = None, current_method: Optional[str] = None) -> None:
            nonlocal has_uncertain

            if node.type == "ERROR" or node.is_missing:
                syntax_errors.append(
                    f"Syntax error near line {node.start_point.row + 1}: '{_node_text(node)[:40]}'"
                )
                has_uncertain = True

            # 1. Class / Interface / Enum / Record declarations
            if node.type in ("class_declaration", "interface_declaration", "enum_declaration", "record_declaration"):
                name_node = node.child_by_field_name("name")
                name = _node_text(name_node) if name_node else "<anonymous_type>"
                kind = node.type.replace("_declaration", "")
                c_span = _span(node)
                symbols.append(SymbolDefinition(
                    name=name,
                    kind=kind,
                    span=c_span,
                    parent_symbol=current_class,
                ))

                body_node = node.child_by_field_name("body")
                if body_node:
                    for child in body_node.children:
                        _traverse(child, name, current_method)
                return

            # 2. Method and Constructor Declarations
            elif node.type in ("method_declaration", "constructor_declaration"):
                name_node = node.child_by_field_name("name")
                name = _node_text(name_node) if name_node else "<method>"
                params_node = node.child_by_field_name("parameters")
                params = []
                if params_node:
                    for p in params_node.children:
                        if p.type == "formal_parameter":
                            p_name = p.child_by_field_name("name")
                            if p_name:
                                params.append(_node_text(p_name))

                ret_node = node.child_by_field_name("type")
                ret_type = _node_text(ret_node) if ret_node else None

                fn_span = _span(node)
                fb = FunctionBoundary(
                    name=name,
                    span=fn_span,
                    parameters=params,
                    is_async=False,
                    is_method=True,
                    parent_class=current_class,
                    return_type=ret_type,
                )
                functions.append(fb)
                symbols.append(SymbolDefinition(
                    name=name,
                    kind="method" if node.type == "method_declaration" else "constructor",
                    span=fn_span,
                    parent_symbol=current_class,
                ))

                body_node = node.child_by_field_name("body")
                if body_node:
                    for child in body_node.children:
                        _traverse(child, current_class, name)
                return

            # 3. Imports
            elif node.type == "import_declaration":
                # import org.junit.Test; or import java.util.*;
                imp_text = _node_text(node).replace("import", "").replace("static", "").replace(";", "").strip()
                is_wildcard = imp_text.endswith(".*")
                clean_path = imp_text[:-2] if is_wildcard else imp_text
                leaf_symbol = clean_path.split(".")[-1]
                imports.append(ImportRelationship(
                    module_path=clean_path,
                    imported_symbols=[leaf_symbol] if not is_wildcard else ["*"],
                    is_wildcard=is_wildcard,
                    span=_span(node),
                ))

            # 4. Method Invocations
            elif node.type == "method_invocation":
                name_node = node.child_by_field_name("name")
                callee_name = _node_text(name_node) if name_node else "<call>"
                args_node = node.child_by_field_name("arguments")
                arg_count = len(args_node.children) if args_node else 0

                is_dyn = False
                # Detect reflection calls
                if callee_name in ("invoke", "getMethod", "getDeclaredMethod", "forName", "newInstance"):
                    is_dyn = True
                    has_uncertain = True

                calls.append(CallRelationship(
                    caller_symbol=current_method,
                    callee_name=callee_name,
                    span=_span(node),
                    is_dynamic=is_dyn,
                    argument_count=arg_count,
                ))

            # Recurse
            for child in node.children:
                _traverse(child, current_class, current_method)

        _traverse(root)

        confidence = 1.0
        if syntax_errors:
            confidence = max(0.2, 1.0 - (0.2 * len(syntax_errors)))
        if has_uncertain:
            confidence = min(confidence, 0.90)

        return ParsedASTResult(
            language=self.language_name,
            source_code=source_code,
            file_path=file_path,
            symbols=symbols,
            functions=functions,
            imports=imports,
            calls=calls,
            parse_confidence=round(confidence, 4),
            syntax_errors=syntax_errors,
            unsupported_features=unsupported,
            has_uncertain_dependencies=has_uncertain,
        )
