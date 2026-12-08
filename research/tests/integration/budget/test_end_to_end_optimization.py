"""End-to-end integration tests for multi-file bundle optimization."""

import pytest
from pinocchio_research.token_optimizer.optimizer import TokenOptimizer
from pinocchio.retrieve.evidence import OptimizerConfiguration

def test_full_bundle_optimization():
    opt = TokenOptimizer()
    
    files = {
        "src/calculator.py": (
            "def add(a: int, b: int) -> int:\n"
            "    return a + b\n\n"
            "def multiply(a: int, b: int) -> int:\n"
            "    return a * b\n"
        ),
        "src/main.py": (
            "from src.calculator import add\n\n"
            "def run():\n"
            "    val = add(2, 3)\n"
            "    print(val)\n"
        ),
    }
    
    patch = (
        "--- a/src/calculator.py\n"
        "+++ b/src/calculator.py\n"
        "@@ -1,2 +1,3 @@\n"
        " def add(a: int, b: int) -> int:\n"
        "+    # Handle edge cases\n"
        "     return a + b\n"
    )
    
    result = opt.optimize_files(
        repo_files=files,
        patch_diff=patch,
        token_budget=1000,
        config=OptimizerConfiguration.CONFIG_C,
    )
    
    assert result.context_tokens_retained <= 1000
    assert result.retained_chunks_count > 0
    assert result.serialized_context is not None
    assert "add" in result.serialized_context
