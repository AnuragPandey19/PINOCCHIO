"""
PINOCCHIO v2.4 — Phase 3.1 Protected Syntax Regression Test Suite.

Verifies AST-structural protection across Python, JavaScript, TypeScript, Java, C, and C++:
1. return x
2. return None
3. return False
4. return a + b
5. Early-return validation guards
6. Nested if/else with returns
7. try/except/finally
8. yield and yield from
9. break and continue
10. AugAssign
11. Delete
12. Nested functions inside loops
13. Nested functions inside with blocks
14. Async functions and async generators
15. JavaScript and TypeScript return statements
16. Java return statements
17. C/C++ return statements
18. C++ operator overload source integrity (operator+, operator==, operator<<, operator[])
"""

from __future__ import annotations

import ast
import pytest

from token_optimizer.algorithms.syntax_aware_compressor import (
    get_global_compressor,
    syntax_aware_compress,
)


def _assert_valid_python_ast(code: str) -> ast.Module:
    tree = ast.parse(code)
    assert isinstance(tree, ast.Module)
    return tree


_TS_DEPENDENCY_MAP = {
    "javascript": "tree-sitter-javascript",
    "typescript": "tree-sitter-typescript",
    "tsx": "tree-sitter-typescript",
    "java": "tree-sitter-java",
    "c": "tree-sitter-c",
    "cpp": "tree-sitter-cpp",
}


def _assert_valid_ts_ast(code: str, lang: str) -> None:
    comp = get_global_compressor()
    parser = comp._parsers.get(lang)
    dep_name = _TS_DEPENDENCY_MAP.get(lang, f"tree-sitter-{lang}")
    assert parser is not None, (
        f"Required Tree-Sitter parser for language '{lang}' is unavailable. "
        f"Missing dependency: '{dep_name}' (or 'tree-sitter')."
    )
    tree = parser.parse(code.encode("utf-8"))
    assert tree.root_node.has_error is False, f"Syntax error in compressed {lang} code:\n{code}"


# ==============================================================================
# 1-4. PYTHON RETURN STATEMENTS (ALL EXPRESSION TYPES)
# ==============================================================================
class TestPythonReturnPreservation:

    def test_return_variable(self):
        code = "def get_val(x):\n    return x\n"
        res = syntax_aware_compress(code, language="python")
        tree = _assert_valid_python_ast(res)
        assert any(isinstance(n, ast.Return) for n in ast.walk(tree))
        assert "return x" in res

    def test_return_none(self):
        code = "def do_nothing():\n    return None\n"
        res = syntax_aware_compress(code, language="python")
        tree = _assert_valid_python_ast(res)
        assert any(isinstance(n, ast.Return) for n in ast.walk(tree))
        assert "return None" in res

    def test_return_false(self):
        code = "def is_valid(flag):\n    return False\n"
        res = syntax_aware_compress(code, language="python")
        tree = _assert_valid_python_ast(res)
        assert any(isinstance(n, ast.Return) for n in ast.walk(tree))
        assert "return False" in res

    def test_return_binop(self):
        code = "def add(a, b):\n    return a + b\n"
        res = syntax_aware_compress(code, language="python")
        tree = _assert_valid_python_ast(res)
        assert any(isinstance(n, ast.Return) and isinstance(n.value, ast.BinOp) for n in ast.walk(tree))
        assert "return a + b" in res


# ==============================================================================
# 5-6. EARLY-RETURN GUARDS & NESTED IF/ELSE WITH RETURNS
# ==============================================================================
class TestPythonGuardAndControlFlowPreservation:

    def test_early_return_validation_guard(self):
        code = (
            "def authenticate(user, token):\n"
            "    if user is None:\n"
            "        return None\n"
            "    if not token:\n"
            "        return False\n"
            "    return True\n"
        )
        res = syntax_aware_compress(code, language="python")
        tree = _assert_valid_python_ast(res)
        ifs = [n for n in ast.walk(tree) if isinstance(n, ast.If)]
        returns = [n for n in ast.walk(tree) if isinstance(n, ast.Return)]
        assert len(ifs) == 2
        assert len(returns) == 3
        assert "if user is None:" in res
        assert "return None" in res

    def test_nested_if_elif_else_with_returns(self):
        code = (
            "def classify(score):\n"
            "    if score >= 90:\n"
            "        return 'A'\n"
            "    elif score >= 80:\n"
            "        if score == 85:\n"
            "            return 'B+'\n"
            "        return 'B'\n"
            "    else:\n"
            "        return 'C'\n"
        )
        res = syntax_aware_compress(code, language="python")
        tree = _assert_valid_python_ast(res)
        returns = [n for n in ast.walk(tree) if isinstance(n, ast.Return)]
        assert len(returns) == 4
        assert "else:" in res
        assert "return 'C'" in res


# ==============================================================================
# 7-11. TRY/EXCEPT/FINALLY, YIELD, BREAK/CONTINUE, AUGASSIGN, DELETE
# ==============================================================================
class TestPythonExceptionsGeneratorsAndMutations:

    def test_try_except_finally_preserved(self):
        code = (
            "def safe_divide(a, b):\n"
            "    try:\n"
            "        res = a / b\n"
            "    except ZeroDivisionError:\n"
            "        return 0\n"
            "    finally:\n"
            "        cleanup_flag = True\n"
            "    return res\n"
        )
        res = syntax_aware_compress(code, language="python")
        tree = _assert_valid_python_ast(res)
        assert any(isinstance(n, ast.Try) for n in ast.walk(tree))
        assert "except ZeroDivisionError:" in res
        assert "finally:" in res

    def test_yield_and_yield_from_preserved(self):
        code = (
            "def gen(items, nested):\n"
            "    for item in items:\n"
            "        yield item\n"
            "    yield from nested\n"
        )
        res = syntax_aware_compress(code, language="python")
        tree = _assert_valid_python_ast(res)
        assert any(isinstance(n, ast.Yield) for n in ast.walk(tree))
        assert any(isinstance(n, ast.YieldFrom) for n in ast.walk(tree))
        assert "yield item" in res
        assert "yield from nested" in res

    def test_break_and_continue_preserved(self):
        code = (
            "def scan(items):\n"
            "    for item in items:\n"
            "        if item is None:\n"
            "            continue\n"
            "        if item == -1:\n"
            "            break\n"
            "    return True\n"
        )
        res = syntax_aware_compress(code, language="python")
        tree = _assert_valid_python_ast(res)
        assert any(isinstance(n, ast.Continue) for n in ast.walk(tree))
        assert any(isinstance(n, ast.Break) for n in ast.walk(tree))
        assert "continue" in res
        assert "break" in res

    def test_augassign_preserved(self):
        code = (
            "def increment(counter):\n"
            "    counter += 1\n"
            "    return counter\n"
        )
        res = syntax_aware_compress(code, language="python")
        tree = _assert_valid_python_ast(res)
        assert any(isinstance(n, ast.AugAssign) for n in ast.walk(tree))
        assert "counter += 1" in res

    def test_delete_preserved(self):
        code = (
            "def evict(cache, key):\n"
            "    if key in cache:\n"
            "        del cache[key]\n"
        )
        res = syntax_aware_compress(code, language="python")
        tree = _assert_valid_python_ast(res)
        assert any(isinstance(n, ast.Delete) for n in ast.walk(tree))
        assert "del cache[key]" in res


# ==============================================================================
# 12-14. NESTED FUNCTIONS IN LOOPS/WITH & ASYNC FUNCTIONS/GENERATORS
# ==============================================================================
class TestPythonNestedAndAsyncStructures:

    def test_nested_function_inside_loop_preserved(self):
        code = (
            "def build_handlers(events):\n"
            "    for ev in events:\n"
            "        def handler():\n"
            "            return ev\n"
            "        register(handler)\n"
        )
        res = syntax_aware_compress(code, language="python")
        tree = _assert_valid_python_ast(res)
        func_names = {n.name for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)}
        assert {"build_handlers", "handler"}.issubset(func_names)
        assert "return ev" in res

    def test_nested_function_inside_with_block_preserved(self):
        code = (
            "def run_with_lock(lock):\n"
            "    with lock:\n"
            "        def inner():\n"
            "            return 42\n"
            "        return inner()\n"
        )
        res = syntax_aware_compress(code, language="python")
        tree = _assert_valid_python_ast(res)
        assert any(isinstance(n, ast.With) for n in ast.walk(tree))
        func_names = {n.name for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)}
        assert {"run_with_lock", "inner"}.issubset(func_names)
        assert "return 42" in res

    def test_async_function_and_async_generator_preserved(self):
        code = (
            "async def stream_items(client):\n"
            "    async with client.session() as s:\n"
            "        async for chunk in s:\n"
            "            if not chunk:\n"
            "                continue\n"
            "            yield chunk\n"
        )
        res = syntax_aware_compress(code, language="python")
        tree = _assert_valid_python_ast(res)
        assert any(isinstance(n, ast.AsyncFunctionDef) for n in ast.walk(tree))
        assert any(isinstance(n, ast.AsyncWith) for n in ast.walk(tree))
        assert any(isinstance(n, ast.AsyncFor) for n in ast.walk(tree))
        assert any(isinstance(n, ast.Yield) for n in ast.walk(tree))
        assert "yield chunk" in res


# ==============================================================================
# 15-18. TREE-SITTER LANGUAGES & C++ OPERATOR INTEGRITY
# ==============================================================================
class TestTreeSitterProtectionAndCppIntegrity:

    def test_javascript_and_typescript_returns_preserved(self):
        js_code = (
            "function compute(x) {\n"
            "    if (!x) {\n"
            "        return null;\n"
            "    }\n"
            "    return x + 1;\n"
            "}\n"
        )
        js_res = syntax_aware_compress(js_code, language="javascript")
        _assert_valid_ts_ast(js_res, "javascript")
        assert "return null;" in js_res
        assert "return x + 1;" in js_res

        ts_code = (
            "function getName(user?: { name: string }): string | null {\n"
            "    if (!user) {\n"
            "        return null;\n"
            "    }\n"
            "    return user.name;\n"
            "}\n"
        )
        ts_res = syntax_aware_compress(ts_code, language="typescript")
        _assert_valid_ts_ast(ts_res, "typescript")
        assert "return null;" in ts_res
        assert "return user.name;" in ts_res

    def test_java_return_and_try_catch_preserved(self):
        java_code = (
            "public class Service {\n"
            "    public int parse(String s) {\n"
            "        try {\n"
            "            return Integer.parseInt(s);\n"
            "        } catch (NumberFormatException e) {\n"
            "            return -1;\n"
            "        }\n"
            "    }\n"
            "}\n"
        )
        java_res = syntax_aware_compress(java_code, language="java")
        _assert_valid_ts_ast(java_res, "java")
        assert "return Integer.parseInt(s);" in java_res
        assert "return -1;" in java_res

    def test_c_and_cpp_returns_preserved(self):
        c_code = (
            "int clamp(int v, int lo, int hi) {\n"
            "    if (v < lo) return lo;\n"
            "    if (v > hi) return hi;\n"
            "    return v;\n"
            "}\n"
        )
        c_res = syntax_aware_compress(c_code, language="c")
        _assert_valid_ts_ast(c_res, "c")
        assert "return lo;" in c_res
        assert "return v;" in c_res

        cpp_code = (
            "int add_safe(int a, int b) {\n"
            "    return a + b;\n"
            "}\n"
        )
        cpp_res = syntax_aware_compress(cpp_code, language="cpp")
        _assert_valid_ts_ast(cpp_res, "cpp")
        assert "return a + b;" in cpp_res

    def test_cpp_operator_overload_source_integrity(self):
        """Compressor must NEVER append synthetic comments like `// operator+_`."""
        cpp_code = (
            "struct Vec {\n"
            "    int x;\n"
            "    Vec operator+(const Vec& o) const {\n"
            "        return Vec{x + o.x};\n"
            "    }\n"
            "    bool operator==(const Vec& o) const {\n"
            "        return x == o.x;\n"
            "    }\n"
            "    friend int operator<<(int s, const Vec& v) {\n"
            "        return s + v.x;\n"
            "    }\n"
            "    int operator[](int idx) const {\n"
            "        return x;\n"
            "    }\n"
            "};\n"
        )
        res = syntax_aware_compress(cpp_code, language="cpp")
        _assert_valid_ts_ast(res, "cpp")
        assert "// operator+_" not in res
        assert "// operator==_" not in res
        assert "// operator<<_" not in res
        assert "operator+" in res
        assert "operator==" in res
        assert "operator<<" in res
        assert "operator[]" in res
