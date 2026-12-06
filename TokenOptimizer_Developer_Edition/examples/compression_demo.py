"""Demonstration of syntax-aware AST compression."""

from token_optimizer import TokenOptimizer

SAMPLE_CODE = '''"""Module docstring."""
import os

def helper_one(x: int) -> int:
    """Helper description."""
    a = x * 2
    b = a + 1
    return b

def uncalled_large_func(data: list) -> None:
    # 20 lines of uncalled details
    for item in data:
        print(item)
'''

def main():
    optimizer = TokenOptimizer()
    orig_tokens = optimizer.estimate_tokens(SAMPLE_CODE)
    compressed = optimizer.compress_code(SAMPLE_CODE, language="python")
    comp_tokens = optimizer.estimate_tokens(compressed)
    
    print(f"Original tokens: {orig_tokens}")
    print(f"Compressed tokens: {comp_tokens}")
    print("\n--- Compressed Output ---")
    print(compressed)

if __name__ == "__main__":
    main()
