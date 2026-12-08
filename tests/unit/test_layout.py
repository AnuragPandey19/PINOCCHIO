"""The product (src/pinocchio) never imports research code (research/pinocchio_research).

Research can use the product, not the other way round, so the product runs without research
installed. Type hints inside ``if TYPE_CHECKING:`` blocks are allowed: they never run.
"""

from __future__ import annotations

import ast
from pathlib import Path

SRC = Path(__file__).resolve().parents[2] / "src" / "pinocchio"


def _runtime_imports(tree: ast.AST) -> list[str]:
    skip: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.If) and "TYPE_CHECKING" in ast.unparse(node.test):
            skip.update(id(n) for n in ast.walk(node))
    names = []
    for node in ast.walk(tree):
        if id(node) in skip:
            continue
        if isinstance(node, ast.Import):
            names += [a.name for a in node.names]
        elif isinstance(node, ast.ImportFrom) and node.module and not node.level:
            names.append(node.module)
    return names


def test_product_code_never_imports_research() -> None:
    offenders = []
    for path in SRC.rglob("*.py"):
        for name in _runtime_imports(ast.parse(path.read_text(encoding="utf-8"))):
            if name == "pinocchio_research" or name.startswith("pinocchio_research."):
                offenders.append(f"{path.relative_to(SRC)}: {name}")
    assert offenders == []
