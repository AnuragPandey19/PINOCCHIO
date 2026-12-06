"""PINOCCHIO Token Optimizer — JavaScript Tree-Sitter Adapter.

Parses JavaScript (ES6+, CommonJS, JSX) using Tree-Sitter to extract symbols,
function boundaries, import/export relationships, call graphs, and uncertainty signals.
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


class JavaScriptASTAdapter(BaseASTAdapter):
    """Tree-sitter parser adapter for JavaScript (ESNext, CommonJS, Node.js)."""

    def __init__(self) -> None:
        try:
            from tree_sitter import Language, Parser
            import tree_sitter_javascript as tsjs
            self._language = Language(tsjs.language())
            self._parser = Parser(self._language)
        except ImportError as err:
            raise GrammarUnavailableError(
                language="javascript",
                package_name="tree-sitter-javascript",
                hint="Both 'tree-sitter' and 'tree-sitter-javascript' must be installed."
            ) from err
        self._parser = Parser(self._language)

    @property
    def language_name(self) -> str:
        return "javascript"

    @property
    def supported_file_extensions(self) -> Tuple[str, ...]:
        return (".js", ".mjs", ".cjs", ".jsx")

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

        # Helper to get source text of a node
        def _node_text(n: Node) -> str:
            return encoded[n.start_byte:n.end_byte].decode("utf-8", errors="replace").strip()

        # Helper to convert tree-sitter node to SourceSpan
        def _span(n: Node) -> SourceSpan:
            return SourceSpan(
                start_line=n.start_point.row + 1,
                end_line=n.end_point.row + 1,
                start_col=n.start_point.column,
                end_col=n.end_point.column,
                start_byte=n.start_byte,
                end_byte=n.end_byte,
            )

        # Recursive traversal
        def _traverse(node: Node, current_class: Optional[str] = None, current_func: Optional[str] = None) -> None:
            nonlocal has_uncertain

            # Check for syntax error nodes
            if node.type == "ERROR" or node.is_missing:
                syntax_errors.append(
                    f"Syntax error near line {node.start_point.row + 1}: '{_node_text(node)[:40]}'"
                )
                has_uncertain = True

            # 1. Function Declaration: function foo(x, y) {}
            if node.type == "function_declaration":
                name_node = node.child_by_field_name("name")
                name = _node_text(name_node) if name_node else "<anonymous>"
                params_node = node.child_by_field_name("parameters")
                params = []
                if params_node:
                    for p in params_node.children:
                        if p.type in ("identifier", "pattern", "assignment_pattern", "rest_pattern"):
                            params.append(_node_text(p))

                is_async = any(_node_text(c) == "async" for c in node.children)
                fn_span = _span(node)
                fb = FunctionBoundary(
                    name=name,
                    span=fn_span,
                    parameters=params,
                    is_async=is_async,
                    is_method=(current_class is not None),
                    parent_class=current_class,
                )
                functions.append(fb)
                symbols.append(SymbolDefinition(
                    name=name,
                    kind="function",
                    span=fn_span,
                    parent_symbol=current_class,
                ))

                body_node = node.child_by_field_name("body")
                if body_node:
                    for child in body_node.children:
                        _traverse(child, current_class, name)
                return

            # 2. Class Declaration: class Foo {}
            elif node.type == "class_declaration":
                name_node = node.child_by_field_name("name")
                name = _node_text(name_node) if name_node else "<anonymous_class>"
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

            # 3. Method Definition inside Class
            elif node.type == "method_definition":
                name_node = node.child_by_field_name("name")
                name = _node_text(name_node) if name_node else "<method>"
                params_node = node.child_by_field_name("parameters")
                params = []
                if params_node:
                    for p in params_node.children:
                        if p.type in ("identifier", "pattern", "assignment_pattern", "rest_pattern"):
                            params.append(_node_text(p))

                is_async = any(_node_text(c) == "async" for c in node.children)
                m_span = _span(node)
                fb = FunctionBoundary(
                    name=name,
                    span=m_span,
                    parameters=params,
                    is_async=is_async,
                    is_method=True,
                    parent_class=current_class,
                )
                functions.append(fb)
                symbols.append(SymbolDefinition(
                    name=name,
                    kind="method",
                    span=m_span,
                    parent_symbol=current_class,
                ))
                body_node = node.child_by_field_name("body")
                if body_node:
                    for child in body_node.children:
                        _traverse(child, current_class, name)
                return

            # 4. Variable Declarator: const add = (a, b) => a + b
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
                                if p.type in ("identifier", "pattern", "assignment_pattern", "rest_pattern"):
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

            # CommonJS exports: module.exports = ... or exports.foo = ...
            elif node.type == "assignment_expression":
                left_node = node.child_by_field_name("left")
                right_node = node.child_by_field_name("right")
                if left_node and right_node:
                    left_text = _node_text(left_node)
                    if left_text.startswith("exports.") or left_text.startswith("module.exports.") or left_text == "module.exports":
                        prop_name = left_text.rsplit(".", 1)[1] if "." in left_text else "default"
                        symbols.append(SymbolDefinition(
                            name=prop_name,
                            kind="export",
                            span=_span(node),
                            is_exported=True,
                        ))
                        if right_node.type in ("arrow_function", "function_expression"):
                            body_node = right_node.child_by_field_name("body")
                            if body_node:
                                _traverse(body_node, current_class, prop_name)
                            return

            # 5. Imports (ES6 import statement)
            elif node.type == "import_statement":
                # import { a, b } from './module';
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

            # 6. Call Expressions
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
                        # Dynamic call: obj[methodName]()
                        callee_name = "<computed_call>"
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

                # Detect CommonJS require('...')
                if callee_name == "require" and args_node:
                    for arg_child in args_node.children:
                        if arg_child.type == "string":
                            req_path = _node_text(arg_child).strip("'\"")
                            imports.append(ImportRelationship(
                                module_path=req_path,
                                imported_symbols=[],
                                span=_span(node),
                            ))

                # Dynamic eval / Function invocation
                if callee_name in ("eval", "Function", "setTimeout", "setInterval"):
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

            # Recurse for all children
            for child in node.children:
                _traverse(child, current_class, current_func)

        _traverse(root)

        # Confidence calculation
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
