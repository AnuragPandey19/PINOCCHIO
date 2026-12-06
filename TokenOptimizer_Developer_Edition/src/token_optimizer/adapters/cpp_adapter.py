"""PINOCCHIO Token Optimizer — C / C++ Tree-Sitter Adapter.

Parses C and C++ source files using Tree-Sitter to extract structs, classes,
functions, methods, #include dependencies, call expressions, and macro uncertainties.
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


class CPPASTAdapter(BaseASTAdapter):
    """Tree-sitter parser adapter for C and C++."""

    def __init__(self, is_cpp: bool = True) -> None:
        self.is_cpp = is_cpp
        try:
            from tree_sitter import Language, Parser
            if is_cpp:
                import tree_sitter_cpp as tscpp
                grammar = tscpp.language()
            else:
                import tree_sitter_c as tsc
                grammar = tsc.language()
            self._language = Language(grammar)
            self._parser = Parser(self._language)
        except ImportError as err:
            pkg = "tree-sitter-cpp" if is_cpp else "tree-sitter-c"
            raise GrammarUnavailableError(
                language="cpp" if is_cpp else "c",
                package_name=pkg,
                hint=f"Both 'tree-sitter' and '{pkg}' must be installed."
            ) from err

    @property
    def language_name(self) -> str:
        return "cpp" if self.is_cpp else "c"

    @property
    def supported_file_extensions(self) -> Tuple[str, ...]:
        return (".cpp", ".cxx", ".cc", ".hpp", ".hxx") if self.is_cpp else (".c", ".h")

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

        def _extract_func_name(declarator: Node) -> str:
            # Traverses nested declarators (e.g. pointer_declarator, function_declarator)
            curr = declarator
            while curr:
                if curr.type == "identifier":
                    return _node_text(curr)
                elif curr.type == "field_identifier":
                    return _node_text(curr)
                elif curr.type == "qualified_identifier":
                    name_sub = curr.child_by_field_name("name")
                    return _node_text(name_sub) if name_sub else _node_text(curr)
                elif curr.type == "function_declarator":
                    dec = curr.child_by_field_name("declarator")
                    if dec:
                        curr = dec
                    else:
                        break
                elif curr.type == "pointer_declarator":
                    dec = curr.child_by_field_name("declarator")
                    if dec:
                        curr = dec
                    else:
                        break
                else:
                    if curr.children:
                        curr = curr.children[0]
                    else:
                        break
            return _node_text(declarator)

        def _traverse(node: Node, current_scope: Optional[str] = None, current_func: Optional[str] = None) -> None:
            nonlocal has_uncertain

            if node.type == "ERROR" or node.is_missing:
                syntax_errors.append(
                    f"Syntax error near line {node.start_point.row + 1}: '{_node_text(node)[:40]}'"
                )
                has_uncertain = True

            # 1. Class / Struct declarations
            if node.type in ("class_specifier", "struct_specifier"):
                name_node = node.child_by_field_name("name")
                name = _node_text(name_node) if name_node else "<anonymous_struct>"
                kind = "class" if node.type == "class_specifier" else "struct"
                s_span = _span(node)
                symbols.append(SymbolDefinition(
                    name=name,
                    kind=kind,
                    span=s_span,
                    parent_symbol=current_scope,
                ))

                body_node = node.child_by_field_name("body")
                if body_node:
                    for child in body_node.children:
                        _traverse(child, name, current_func)
                return

            # 2. Function Definitions: int add(int a, int b) { return a + b; }
            elif node.type == "function_definition":
                dec_node = node.child_by_field_name("declarator")
                name = _extract_func_name(dec_node) if dec_node else "<func>"
                fn_span = _span(node)
                is_method = current_scope is not None
                fb = FunctionBoundary(
                    name=name,
                    span=fn_span,
                    parameters=[],
                    is_async=False,
                    is_method=is_method,
                    parent_class=current_scope,
                )
                functions.append(fb)
                symbols.append(SymbolDefinition(
                    name=name,
                    kind="method" if is_method else "function",
                    span=fn_span,
                    parent_symbol=current_scope,
                ))

                body_node = node.child_by_field_name("body")
                if body_node:
                    for child in body_node.children:
                        _traverse(child, current_scope, name)
                return

            # 3. Preprocessor #include
            elif node.type == "preproc_include":
                path_node = node.child_by_field_name("path")
                inc_path = _node_text(path_node).strip('<>"') if path_node else ""
                leaf = inc_path.split("/")[-1].replace(".h", "").replace(".hpp", "")
                imports.append(ImportRelationship(
                    module_path=inc_path,
                    imported_symbols=[leaf],
                    span=_span(node),
                ))

            # 4. Call Expressions
            elif node.type == "call_expression":
                func_node = node.child_by_field_name("function")
                callee_name = _extract_func_name(func_node) if func_node else "<call>"
                args_node = node.child_by_field_name("arguments")
                arg_count = len(args_node.children) if args_node else 0

                is_dyn = False
                # Function pointers or macro dispatch
                if "(" in callee_name or "*" in callee_name or "->" in callee_name:
                    is_dyn = True
                    has_uncertain = True

                calls.append(CallRelationship(
                    caller_symbol=current_func,
                    callee_name=callee_name,
                    span=_span(node),
                    is_dynamic=is_dyn,
                    argument_count=arg_count,
                ))

            # Recurse
            for child in node.children:
                _traverse(child, current_scope, current_func)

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
