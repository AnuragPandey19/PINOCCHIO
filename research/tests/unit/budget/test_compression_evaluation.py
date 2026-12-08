"""Tests for syntax-aware code compression and evaluation decisions."""

import pytest
from pinocchio_research.token_optimizer.optimizer import TokenOptimizer
from pinocchio.budget.compressor import syntax_aware_compress_evaluated
from pinocchio.budget.compressor import CompressionEvaluation, get_global_compressor
from pinocchio.budget.tokenizer import count_tokens


class TestCompressionEvaluation:
    """Verifies syntax-aware compression decisions and safe retention."""

    def test_compression_reduces_token_count_on_large_body(self):
        code = '''def heavy_computation(data):
    """Docstring contract must be preserved."""
    assert len(data) > 0, "Non-empty data required"
    if not isinstance(data, list):
        raise TypeError("List required")
    # 50 lines of unreferenced calculation body to be pruned
    acc = 0
    for i in range(100):
        for j in range(100):
            acc += i * j + len(data)
            temp = [x * 2 for x in data]
            acc -= sum(temp)
    return acc
'''
        comp = get_global_compressor()
        eval_res = comp.compress_with_evaluation(code, language="python")

        assert isinstance(eval_res, CompressionEvaluation)
        assert eval_res.accepted is True
        assert eval_res.chosen_representation == "compressed"
        assert eval_res.compression_savings > 0
        assert eval_res.compressed_tokens < eval_res.original_tokens
        assert "Docstring contract must be preserved" in eval_res.final_code
        assert "assert len(data) > 0" in eval_res.final_code
        assert "raise TypeError" in eval_res.final_code
        assert "for i in range(100)" not in eval_res.final_code

    def test_compression_retains_original_when_compression_increases_tokens(self):
        # A minimal one-liner where pruning would either change nothing or add ellipsis tokens
        minimal_code = "def f(): pass"
        comp = get_global_compressor()
        eval_res = comp.compress_with_evaluation(minimal_code, language="python")

        assert isinstance(eval_res, CompressionEvaluation)
        # If compressed is >= original, optimizer MUST choose original representation
        if eval_res.compressed_tokens >= eval_res.original_tokens:
            assert eval_res.chosen_representation == "original"
            assert eval_res.accepted is False
            assert eval_res.compression_savings == 0
            assert eval_res.final_code == minimal_code
            assert "retained_original" in eval_res.reason

    def test_compression_evaluation_via_optimizer_facade(self):
        optimizer = TokenOptimizer()
        code = '''def process_order(order_id, amount):
    """Processes order."""
    assert amount > 0
    x = amount * 1.05
    y = x + 10
    z = y * 2
    return z
'''
        eval_res = optimizer.compress_code_detailed(code, language="python")
        assert isinstance(eval_res, CompressionEvaluation)
        assert eval_res.original_tokens > 0

        # Safe compress returns final_code
        safe_code = optimizer.compress_code(code, language="python", retain_if_larger=True)
        assert safe_code == eval_res.final_code

    def test_compression_handles_nested_functions_and_classes(self):
        code = '''class Worker:
    """Worker class."""
    def run(self):
        assert True
        val = 1 + 2 + 3 + 4 + 5
        return val
'''
        compressed = get_global_compressor().compress(code, language="python")
        assert "class Worker:" in compressed
        assert "def run(self):" in compressed
        assert "assert True" in compressed

    def test_compression_malformed_syntax_fallback(self):
        broken = "def broken(:::\n  invalid syntax"
        res = get_global_compressor().compress(broken, language="python")
        assert res == broken
