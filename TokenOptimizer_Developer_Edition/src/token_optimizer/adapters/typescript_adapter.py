"""PINOCCHIO Token Optimizer — TypeScript Tree-Sitter Adapter.

Parses TypeScript and TSX using Tree-Sitter to extract symbols (interfaces,
types, classes, functions, enums), boundaries, imports, and call relationships.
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


class TypeScriptASTAdapter(BaseASTAdapter):
    """Tree-sitter parser adapter for TypeScript (.ts, .tsx, .d.ts)."""

    def __init__(self, is_tsx: bool = False) -> None:
        self.is_tsx = is_tsx
        try:
            from tree_sitter import Language, Parser
            import tree_sitter_typescript as tsts
            grammar = tsts.language_tsx() if is_tsx else tsts.language_typescript()
            self._language = Language(grammar)
            self._parser = Parser(self._language)
        except ImportError as err:
            raise GrammarUnavailableError(
                language="tsx" if is_tsx else "typescript",
                package_name="tree-sitter-typescript",
                hint="Both 'tree-sitter' and 'tree-sitter-typescript' must be installed."
            ) from err

    @property
    def language_name(self) -> str:
        return "typescript" if not self.is_tsx else "tsx"

    @property
    def supported_file_extensions(self) -> Tuple[str, ...]:
        return (".tsx",) if self.is_tsx else (".ts", ".mts", ".cts", ".d.ts")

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

        def _traverse(node: Node, current_class: Optional[str] = None, current_func: Optional[str] = None) -> None:
            nonlocal has_uncertain

            if node.type == "ERROR" or node.is_missing:
                syntax_errors.append(
                    f"Syntax error near line {node.start_point.row + 1}: '{_node_text(node)[:40]}'"
                )
                has_uncertain = True

            # 1. Interfaces: interface User { id: number; }
            if node.type == "interface_declaration":
                name_node = node.child_by_field_name("name")
                name = _node_text(name_node) if name_node else "<interface>"
                symbols.append(SymbolDefinition(
                    name=name,
                    kind="interface",
                    span=_span(node),
                    parent_symbol=current_class,
                ))

            # 2. Type Aliases: type Status = 'active' | 'inactive';
            elif node.type == "type_alias_declaration":
                name_node = node.child_by_field_name("name")
                name = _node_text(name_node) if name_node else "<type>"
                symbols.append(SymbolDefinition(
                    name=name,
                    kind="type",
                    span=_span(node),
                    parent_symbol=current_class,
                ))

            # 3. Enums: enum Color { Red, Green, Blue }
            elif node.type == "enum_declaration":
                name_node = node.child_by_field_name("name")
                name = _node_text(name_node) if name_node else "<enum>"
                symbols.append(SymbolDefinition(
                    name=name,
                    kind="enum",
                    span=_span(node),
                    parent_symbol=current_class,
                ))

            # 4. Classes: class Handler<T> implements IHandler {}
            elif node.type == "class_declaration":
                name_node = node.child_by_field_name("name")
                name = _node_text(name_node) if name_node else "<class>"
                c_span = _span(node)
                symbols.append(SymbolDefinition(
                    name=name,
                    kind="class",
                    span=c_span,
                    parent_symbol=current_class,
                ))
                body_node = node.child_by_field_name("body")
                if body_node:
                    for child in body_node.children:
                        _traverse(child, name, current_func)
                return

            # 5. Functions & Methods
            elif node.type in ("function_declaration", "method_definition"):
                name_node = node.child_by_field_name("name")
                name = _node_text(name_node) if name_node else "<anonymous>"
                params_node = node.child_by_field_name("parameters")
                params = []
                if params_node:
                    for p in params_node.children:
                        if p.type in ("required_parameter", "optional_parameter", "rest_parameter"):
                            # Extract parameter identifier
                            p_name = _node_text(p.children[0]) if p.children else _node_text(p)
                            params.append(p_name)
                        elif p.type == "identifier":
                            params.append(_node_text(p))

                ret_node = node.child_by_field_name("return_type")
                ret_type = _node_text(ret_node) if ret_node else None

                fn_span = _span(node)
                is_method = (node.type == "method_definition" or current_class is not None)
                fb = FunctionBoundary(
                    name=name,
                    span=fn_span,
                    parameters=params,
                    is_async=any(_node_text(c) == "async" for c in node.children),
                    is_method=is_method,
                    parent_class=current_class,
                    return_type=ret_type,
                )
                functions.append(fb)
                symbols.append(SymbolDefinition(
                    name=name,
                    kind="method" if is_method else "function",
                    span=fn_span,
                    parent_symbol=current_class,
                ))

                body_node = node.child_by_field_name("body")
                if body_node:
                    for child in body_node.children:
                        _traverse(child, current_class, name)
                return

            # 6. Variable Declarators (const handler = (req: Request): Response => {})
            elif node.type == "variable_declarator":
                name_node = node.child_by_field_name("name")
                val_node = node.child_by_field_name("value")
                if name_node and val_node:
                    name = _node_text(name_node)
                    if val_node.type in ("arrow_function", "function_expression"):
                        params_node = val_node.child_by_field_name("parameters")
                        params = []
                        if params_node:
                            for p in params_node.children:
                                if p.type in ("required_parameter", "optional_parameter", "identifier"):
                                    params.append(_node_text(p))
                        v_span = _span(node)
                        fb = FunctionBoundary(
                            name=name,
                            span=v_span,
                            parameters=params,
                            is_async=any(_node_text(c) == "async" for c in val_node.children),
                            is_method=False,
                            parent_class=current_class,
                        )
                        functions.append(fb)
                        symbols.append(SymbolDefinition(name=name, kind="function", span=v_span))
                        body_node = val_node.child_by_field_name("body")
                        if body_node:
                            _traverse(body_node, current_class, name)
                        return
                    else:
                        symbols.append(SymbolDefinition(name=name, kind="variable", span=_span(node)))

            # 7. Imports
            elif node.type == "import_statement":
                source_node = node.child_by_field_name("source")
                module_path = _node_text(source_node).strip("'\"") if source_node else ""
                imported_syms: List[str] = []
                for child in node.children:
                    if child.type == "import_clause":
                        for clause_child in child.children:
                            if clause_child.type == "named_imports":
                                for spec in clause_child.children:
                                    if spec.type == "import_specifier":
                                        name_sub = spec.child_by_field_name("name")
                                        if name_sub:
                                            imported_syms.append(_node_text(name_sub))
                            elif clause_child.type == "identifier":
                                imported_syms.append(_node_text(clause_child))
                imports.append(ImportRelationship(
                    module_path=module_path,
                    imported_symbols=imported_syms,
                    span=_span(node),
                ))

            # 8. Call Expressions
            elif node.type == "call_expression":
                func_node = node.child_by_field_name("function")
                args_node = node.child_by_field_name("arguments")
                arg_count = len(args_node.children) if args_node else 0

                callee_name = ""
                callee_receiver = None
                is_dyn = False
                is_framework = False

                if func_node:
                    if func_node.type == "identifier":
                        callee_name = _node_text(func_node)
                    elif func_node.type == "member_expression":
                        prop_node = func_node.child_by_field_name("property")
                        obj_node = func_node.child_by_field_name("object")
                        callee_name = _node_text(prop_node) if prop_node else "<member_call>"
                        callee_receiver = _node_text(obj_node) if obj_node else None
                    elif func_node.type == "subscript_expression":
                        callee_name = "<computed_call>"
                        is_dyn = True
                    elif func_node.type == "as_expression":
                        # (fn as Function)()
                        callee_name = "<type_asserted_call>"
                        is_dyn = True
                    else:
                        callee_name = "<dynamic_call>"
                        is_dyn = True

                FRAMEWORK_CALLS = {
                    "describe", "it", "test", "before", "after", "beforeEach", "afterEach",
                    "expect", "assert", "should", "suite", "setup", "teardown"
                }
                if callee_name in FRAMEWORK_CALLS:
                    is_framework = True

                if callee_name in ("eval", "Function"):
                    is_dyn = True
                    has_uncertain = True

                calls.append(CallRelationship(
                    caller_symbol=current_func,
                    callee_name=callee_name,
                    span=_span(node),
                    is_dynamic=is_dyn,
                    argument_count=arg_count,
                    callee_receiver=callee_receiver,
                    is_framework_call=is_framework,
                    is_resolved=not is_dyn,
                ))

            # Recurse
            for child in node.children:
                _traverse(child, current_class, current_func)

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
