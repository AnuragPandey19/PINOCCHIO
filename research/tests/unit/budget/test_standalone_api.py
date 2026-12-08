"""Tests for high-level TokenOptimizer facade API and initialization."""

import pytest
import pinocchio_research.token_optimizer as token_optimizer
from pinocchio.budget.scoring_and_knapsack import OptimizationStatus, ScoredChunk
from pinocchio.retrieve.evidence import OptimizerConfiguration
from pinocchio_research.token_optimizer.optimizer import TokenOptimizer


def test_version_consistency():
    """BLOCKER 3: Verify that package __version__ matches declared 1.1.0."""
    assert token_optimizer.__version__ == "1.1.0"


def test_main_constructor_standalone():
    """BLOCKER 1: Verifies main constructor initializes with NO TypeError on DecisionThresholds."""
    opt = TokenOptimizer()
    assert opt.default_budget == 2000
    assert opt.default_config == OptimizerConfiguration.CONFIG_C
    assert opt.registry is not None
    assert opt.scoring_engine is not None


def test_custom_initialization():
    """Verifies custom constructor parameters."""
    opt = TokenOptimizer(
        default_budget=4000,
        default_config=OptimizerConfiguration.CONFIG_D,
    )
    assert opt.default_budget == 4000
    assert opt.default_config == OptimizerConfiguration.CONFIG_D


def test_all_supported_configurations():
    """Verifies that all 5 configurations (CONFIG_A through CONFIG_E) exist and are usable."""
    configs = [
        OptimizerConfiguration.CONFIG_A,
        OptimizerConfiguration.CONFIG_B,
        OptimizerConfiguration.CONFIG_C,
        OptimizerConfiguration.CONFIG_D,
        OptimizerConfiguration.CONFIG_E,
    ]
    assert len(configs) == 5

    files = {
        "src/util.py": "def add(a, b): return a + b\n",
    }
    diff = "--- a/src/util.py\n+++ b/src/util.py\n@@ -1 +1 @@\n-def add(a, b): return a + b\n+def add(a, b): return int(a) + int(b)\n"

    for cfg in configs:
        opt = TokenOptimizer(default_config=cfg)
        res = opt.optimize_files(
            repo_files=files,
            patch_diff=diff,
            token_budget=500,
            config=cfg,
        )
        assert res.config == cfg
        assert res.context_tokens_retained > 0
        assert res.context_tokens_retained <= 500


def test_optimize_chunks_facade():
    opt = TokenOptimizer()
    chunks = [
        ScoredChunk("p", "def p(): pass", tokens=50, category="patch", is_protected=True, score=10.0),
        ScoredChunk("a", "def a(): pass", tokens=80, category="caller", is_protected=False, score=5.0),
    ]
    # Budget 100 fits only p (50 tokens) since 50+80=130 > 100
    retained, tokens, score = opt.optimize_chunks(chunks, token_budget=100)
    assert len(retained) == 1
    assert tokens == 50
    assert retained[0].chunk_id == "p"

    # Budget 150 fits both p and a
    retained_all, tokens_all, score_all = opt.optimize_chunks(chunks, token_budget=150)
    assert len(retained_all) == 2
    assert tokens_all == 130
    assert score_all == 15.0


def test_estimate_tokens():
    opt = TokenOptimizer()
    count = opt.estimate_tokens("def hello_world(): return 42")
    assert count > 0
