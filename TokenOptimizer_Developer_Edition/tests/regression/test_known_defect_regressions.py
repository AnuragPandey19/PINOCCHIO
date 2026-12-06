"""Regression tests locking in fixes for all historical defects."""

import pytest
from token_optimizer import (
    OptimizationOutcome,
    OptimizationStatus,
    OptimizerConfiguration,
    ScoredChunk,
    TokenOptimizer,
    __version__,
)
from token_optimizer.integration.pipeline_connector import HAS_PINOCCHIO_DOWNSTREAM, TokenOptimizerPipelineConnector


class TestKnownDefectRegressions:
    """Verifies that none of the past blockers can regress."""

    def test_regression_decision_thresholds_no_pinocchio(self):
        """BLOCKER 1 Regression: TokenOptimizer() must instantiate cleanly without DecisionThresholds TypeError."""
        optimizer = TokenOptimizer()
        assert optimizer is not None
        assert optimizer.default_budget == 2000
        assert optimizer.default_config == OptimizerConfiguration.CONFIG_C

    def test_regression_non_silent_overflow_never_labeled_success(self):
        """BLOCKER 4 Regression: Overflows must never be marked SUCCESS_WITHIN_BUDGET."""
        optimizer = TokenOptimizer()
        chunks = [
            ScoredChunk("prot_1", "def protected_patch(): return 1", tokens=150, category="patch", is_protected=True, score=10.0),
        ]
        outcome = optimizer.optimize_chunks(chunks, token_budget=100)

        assert outcome.status != OptimizationStatus.SUCCESS_WITHIN_BUDGET
        assert outcome.status in (OptimizationStatus.PROTECTED_EVIDENCE_OVERFLOW, OptimizationStatus.RECOVERY_FAILED)
        assert outcome.is_compliant is False
        assert outcome.overflow_tokens == 50
        assert outcome.total_retained_tokens == 150
        assert len(outcome.selected_chunks) == 1

    def test_regression_lazy_tree_sitter_does_not_crash_on_import(self):
        """Tree-Sitter grammars must load on demand, not fail on top-level package import."""
        from token_optimizer.adapters.parser_registry import get_global_registry
        registry = get_global_registry()
        # Requesting python always works natively
        parsed = registry.parse("def f(): pass", "f.py", "python")
        assert len(parsed.functions) == 1

    def test_regression_zero_budget_with_protected_chunks(self):
        """Zero budget with protected chunks must report overflow, not zero tokens."""
        optimizer = TokenOptimizer()
        chunks = [
            ScoredChunk("p1", "content", tokens=80, category="patch", is_protected=True, score=5.0)
        ]
        outcome = optimizer.optimize_chunks(chunks, token_budget=0)
        assert outcome.status == OptimizationStatus.PROTECTED_EVIDENCE_OVERFLOW
        assert outcome.total_retained_tokens == 80
        assert outcome.overflow_tokens == 80
        assert outcome.is_compliant is False

    def test_regression_effective_budget_tracked_in_pipeline(self):
        """Pipeline optimization result must track requested and effective budget."""
        optimizer = TokenOptimizer()
        res = optimizer.optimize_files(
            repo_files={"main.py": "def test(): return True\n"},
            token_budget=300,
            config=OptimizerConfiguration.CONFIG_C,
        )
        assert hasattr(res, "token_budget")
        assert hasattr(res, "effective_budget")
        assert res.token_budget == 300
        assert res.effective_budget >= 300
        assert res.is_compliant is True

    def test_regression_benchmark_dropped_items_integer_type(self):
        """Verifies Benchmark Lab dropped tokens are strictly integers, not lists of ScoredChunk."""
        from fastapi.testclient import TestClient
        from token_optimizer.app.server import create_app
        client = TestClient(create_app())

        resp = client.post("/api/benchmarks/run", json={"budgets": [100, 250, 500], "item_count": 30})
        assert resp.status_code == 200, f"Benchmark run failed: {resp.text}"
        data = resp.json()
        assert len(data["comparisons"]) == 3
        for comp in data["comparisons"]:
            assert isinstance(comp["dp_tokens"], int)
            assert isinstance(comp["dp_dropped_tokens"], int)
            assert isinstance(comp["greedy_tokens"], int)
            assert isinstance(comp["greedy_dropped_tokens"], int)
            assert comp["dp_tokens"] <= comp["budget"]
            assert comp["greedy_tokens"] <= comp["budget"]
            assert comp["dp_tokens"] + comp["dp_dropped_tokens"] > 0
            assert comp["greedy_tokens"] + comp["greedy_dropped_tokens"] > 0
            assert 0.0 <= comp["optimality_ratio"] <= 1.05

    def test_regression_test_center_launch_scenarios(self, monkeypatch, tmp_path):
        """Verifies Test Center path resolution across launch scenarios:
        1. Source distribution.
        2. Arbitrary current working directory without tests.
        3. Packaging integrity ensuring test_budget_behavior.py is always located.
        """
        import os
        from token_optimizer.app.routers.tests import (
            is_valid_token_optimizer_tests,
            resolve_distribution_paths,
            resolve_suite_targets,
        )

        # 1. Normal resolution
        pkg_root, tests_dir = resolve_distribution_paths()
        assert is_valid_token_optimizer_tests(tests_dir)
        budget_targets = resolve_suite_targets(tests_dir, "budget")
        assert len(budget_targets) == 1
        assert budget_targets[0].name == "test_budget_behavior.py"
        assert budget_targets[0].is_file()

        # 2. Arbitrary CWD without tests directory
        fake_cwd = tmp_path / "somewhere_else"
        fake_cwd.mkdir()
        monkeypatch.chdir(fake_cwd)
        assert not (fake_cwd / "tests").exists()

        pkg_root_2, tests_dir_2 = resolve_distribution_paths()
        assert is_valid_token_optimizer_tests(tests_dir_2)
        budget_targets_2 = resolve_suite_targets(tests_dir_2, "budget")
        assert budget_targets_2[0].is_file()

        # 3. Arbitrary CWD with a DIFFERENT project's tests directory (must NOT be falsely matched!)
        foreign_tests = fake_cwd / "tests"
        foreign_tests.mkdir()
        (foreign_tests / "test_other_unrelated_thing.py").write_text("def test_x(): pass\n")
        assert not is_valid_token_optimizer_tests(foreign_tests)

        pkg_root_3, tests_dir_3 = resolve_distribution_paths()
        # Must ignore foreign_tests and find true token optimizer tests
        assert tests_dir_3 != foreign_tests
        assert is_valid_token_optimizer_tests(tests_dir_3)
