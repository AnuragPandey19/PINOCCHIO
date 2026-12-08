"""
PINOCCHIO v2.4 — Final End-to-End Integration & Critical Correctness Checks (Tasks B & C).

Verifies:
- Empty repository handling & missing local repository path error handling.
- Invalid project/assessment inputs produce clear HTTP 400/404/422 errors.
- Token-budget conflicts and protected evidence recovery.
- Deterministic knapsack optimization, greedy disclosure, and duplicate chunk ID accounting.
- End-to-end TokenOptimizer -> bundle serialization -> JSON serializability.
"""

from __future__ import annotations

import json
import pytest
from fastapi.testclient import TestClient

from pinocchio.web.app import create_app
from pinocchio.core.pipeline import AssessmentExecutionService
from pinocchio.core.storage import StorageEngine
from pinocchio_research.token_optimizer.optimizer import TokenOptimizer
from pinocchio.retrieve.evidence import OptimizerConfiguration
from pinocchio.budget.scoring_and_knapsack import (
    BudgetConflictException,
    OptimizationPolicy,
    ResourceLimitExceededException,
    ResourceLimitStatus,
    SCORE_QUANTIZATION_SCALE,
    ScoredChunk,
    SolverAlgorithm,
    TokenScoringEngine,
    execute_protected_recovery_sequence,
    solve_greedy_density_knapsack,
    solve_knapsack_with_protected_set,
)


@pytest.fixture(scope="module")
def integration_client(tmp_path_factory):
    temp_dir = tmp_path_factory.mktemp("pinocchio_final_int")
    db_path = str(temp_dir / "final_int.db")
    storage = StorageEngine(db_path=db_path)
    storage.initialize()
    StorageEngine._instance = storage

    app = create_app()
    with TestClient(app) as client:
        yield client


class TestAPIAndPipelineEdgeCases:

    def test_missing_repository_file_returns_understandable_error(self, integration_client: TestClient):
        res = integration_client.get("/api/repositories/nonexistent-repo-id/file?path=missing.py")
        assert res.status_code == 404
        assert "detail" in res.json()

    def test_empty_repository_handled_cleanly(self):
        opt = TokenOptimizer()
        result = opt.optimize_files(
            repo_files={},
            patch_diff="",
            token_budget=500,
            config=OptimizerConfiguration.CONFIG_D,
        )
        assert result.context_tokens_retained == 0
        assert result.retained_chunks_count == 0
        assert isinstance(result.serialized_context, str)
        # Verify JSON serializable
        json.dumps({"tokens": result.context_tokens_retained, "context": result.serialized_context})

    def test_missing_assessment_returns_404(self, integration_client: TestClient):
        res = integration_client.get("/api/assessments/nonexistent-id-12345")
        assert res.status_code == 404


class TestCriticalOptimizationAndProtectionChecks:

    def test_exact_knapsack_vs_greedy_disclosure_and_determinism(self):
        chunks = [
            ScoredChunk("c1", "def a(): pass", 60, "caller_context", False, score=60.0, occurrence_id="occ_1"),
            ScoredChunk("c2", "def b(): pass", 50, "caller_context", False, score=45.0, occurrence_id="occ_2"),
            ScoredChunk("c3", "def c(): pass", 50, "caller_context", False, score=45.0, occurrence_id="occ_3"),
        ]
        # Budget 100: Exact selects c2+c3 (90.0), Greedy selects c1 (60.0)
        exact_res = solve_knapsack_with_protected_set(chunks, 100, policy=OptimizationPolicy(solver_mode="exact"))
        assert exact_res.metadata.algorithm_used == SolverAlgorithm.EXACT_DP
        assert exact_res.metadata.is_approximated is False
        assert {c.chunk_id for c in exact_res.selected} == {"c2", "c3"}

        greedy_res = solve_knapsack_with_protected_set(chunks, 100, policy=OptimizationPolicy(solver_mode="greedy"))
        assert greedy_res.metadata.algorithm_used == SolverAlgorithm.GREEDY_DENSITY
        assert greedy_res.metadata.is_approximated is True

    def test_duplicate_chunk_ids_and_budget_conflict(self):
        c1 = ScoredChunk("dup", "x = 1", 10, "core_dependency", True, score=100.0, occurrence_id="occ_1")
        c2 = ScoredChunk("dup", "x = 1", 10, "core_dependency", True, score=100.0, occurrence_id="occ_2")
        # Both protected (20 tokens) in budget 15 -> splits into 2 targeted sub-bundles
        rec = execute_protected_recovery_sequence([c1, c2], [], net_budget=15, allow_dynamic_escalation=False)
        assert len(rec.bundles) == 2

        # Single oversized protected chunk (20 > 15) with escalation disabled -> BudgetConflictException
        oversized = ScoredChunk("dup", "x = 1", 20, "core_dependency", True, score=100.0, occurrence_id="occ_big")
        with pytest.raises(BudgetConflictException):
            execute_protected_recovery_sequence([oversized], [], net_budget=15, allow_dynamic_escalation=False)

        # Within budget 20 -> both preserved
        res = solve_knapsack_with_protected_set([c1, c2], 20)
        assert len(res.selected) == 2
        assert {c.occurrence_id for c in res.selected} == {"occ_1", "occ_2"}


class TestStage4GovernanceAndDemo1:

    def test_stage4_governed_knapsack_normal_exact_and_deterministic(self):
        chunks_a = [
            ScoredChunk("p1", "def p(): pass", 20, "changed_function", True, score=100.0, occurrence_id="occ_p"),
            ScoredChunk("a1", "def a(): pass", 30, "caller_context", False, score=45.0, occurrence_id="occ_1"),
            ScoredChunk("a2", "def b(): pass", 30, "caller_context", False, score=45.0, occurrence_id="occ_2"),
        ]
        chunks_b = list(reversed(chunks_a))

        sel_a, meta_a = AssessmentExecutionService.run_stage4_governed_knapsack(chunks_a, budget=80)
        sel_b, meta_b = AssessmentExecutionService.run_stage4_governed_knapsack(chunks_b, budget=80)

        assert meta_a.algorithm_used == SolverAlgorithm.EXACT_DP
        assert meta_a.is_approximated is False
        assert meta_a.resource_limit_status == ResourceLimitStatus.WITHIN_LIMITS
        assert sorted(c.chunk_id for c in sel_a) == sorted(c.chunk_id for c in sel_b)
        assert "p1" in {c.chunk_id for c in sel_a}

    def test_stage4_governed_knapsack_over_limit_uses_recorded_approximation(self):
        # 100 chunks * 6000 budget = 600,000 > 500,000 limit. Real PRs hit this (6 Dec 2026),
        # so the web pipeline permits the greedy method - and must say so in the metadata.
        chunks = [ScoredChunk(f"c_{i}", "x = 1", 50, "caller_context", False, score=10.0) for i in range(100)]
        selected, meta = AssessmentExecutionService.run_stage4_governed_knapsack(chunks, budget=6000)
        assert meta.is_approximated is True
        assert sum(c.tokens for c in selected) <= 6000

    def test_stage4_strict_policy_still_refuses_over_limit(self):
        # The optimizer's own strict default is unchanged: callers who ask for exact get exact or an error.
        chunks = [ScoredChunk(f"c_{i}", "x = 1", 50, "caller_context", False, score=10.0) for i in range(100)]
        strict = OptimizationPolicy(solver_mode="exact", allow_approximation=False)
        with pytest.raises(ResourceLimitExceededException):
            AssessmentExecutionService.run_stage4_governed_knapsack(chunks, budget=6000, policy=strict)

    def test_stage4_governed_knapsack_protected_evidence_and_budget_conflict(self):
        oversized_prot = ScoredChunk("prot_big", "def critical(): pass", 50, "changed_function", True, score=100.0)
        with pytest.raises(BudgetConflictException):
            AssessmentExecutionService.run_stage4_governed_knapsack(
                [oversized_prot], budget=20, allow_dynamic_escalation=False
            )

    def test_demo1_exact_vs_greedy_counterexample(self):
        class _Passthrough(TokenScoringEngine):
            def score_chunks(self, candidates, selected_seeds=None):
                for c in candidates:
                    c.density = c.score / c.tokens

        prot = ScoredChunk("auth_guard", "def check_auth(u): ...", 40, "changed_function", True, score=100.0, occurrence_id="occ_1")
        aux_exact = [
            ScoredChunk("high_density_trap", "def trap(): pass", 10, "caller_context", False, score=20.0, density=2.0, occurrence_id="occ_2"),
            ScoredChunk("opt_pair_1", "def test_a(): ...", 30, "regression_test", False, score=45.0, density=1.5, occurrence_id="occ_3"),
            ScoredChunk("opt_pair_2", "def test_b(): ...", 30, "regression_test", False, score=45.0, density=1.5, occurrence_id="occ_4"),
        ]
        aux_greedy = [ScoredChunk(c.chunk_id, c.content, c.tokens, c.category, c.is_protected, score=c.score, density=c.density, occurrence_id=c.occurrence_id) for c in aux_exact]

        exact_res = solve_knapsack_with_protected_set(
            [prot] + aux_exact,
            net_budget=100,
            scoring_engine=_Passthrough(),
            policy=OptimizationPolicy(solver_mode="exact", quantization_scale=SCORE_QUANTIZATION_SCALE),
        )
        greedy_aux, _, _ = solve_greedy_density_knapsack(aux_greedy, capacity=60, recalculate_scores=False)

        assert {c.chunk_id for c in exact_res.selected} == {"auth_guard", "opt_pair_1", "opt_pair_2"}
        assert sum(c.score for c in exact_res.selected) == 190.0
        assert {c.chunk_id for c in [prot] + greedy_aux} == {"auth_guard", "high_density_trap", "opt_pair_1"}
        assert sum(c.score for c in [prot] + greedy_aux) == 165.0

    def test_multi_bundle_recovery_preserves_all_occurrences_and_stage4_rejects_unsupported(self):
        p1 = ScoredChunk("p1", "def p1(): pass", 15, "changed_function", True, score=100.0, occurrence_id="occ_p1")
        p2 = ScoredChunk("p2", "def p2(): pass", 15, "changed_function", True, score=100.0, occurrence_id="occ_p2")
        p3 = ScoredChunk("p3", "def p3(): pass", 15, "changed_function", True, score=100.0, occurrence_id="occ_p3")
        reg = ScoredChunk("reg", "def r(): pass", 10, "caller_context", False, score=20.0, occurrence_id="occ_r")

        # 1 & 2. Multiple protected chunks (45 tokens > 20 budget, each <= 20) produce multiple bundles
        # and no protected occurrence is lost across bundles.
        knapsack_res = solve_knapsack_with_protected_set(
            [p1, p2, p3, reg],
            net_budget=20,
            allow_dynamic_escalation=True,
            policy=OptimizationPolicy(solver_mode="exact", quantization_scale=SCORE_QUANTIZATION_SCALE),
        )
        assert knapsack_res.recovery_result is not None
        assert len(knapsack_res.recovery_result.bundles) == 3
        recovered_occ = [c.occurrence_id for b in knapsack_res.recovery_result.bundles for c in b]
        assert recovered_occ == ["occ_p1", "occ_p2", "occ_p3"]

        # 4. Stage 4 single-bundle pipeline explicitly rejects unsupported multi-bundle recovery
        # instead of silently dropping bundles[1:].
        with pytest.raises(BudgetConflictException, match="UNSUPPORTED MULTI-BUNDLE RECOVERY"):
            AssessmentExecutionService.run_stage4_governed_knapsack(
                [p1, p2, p3, reg],
                budget=20,
                allow_dynamic_escalation=True,
            )

    def test_single_bundle_recovery_unchanged_and_preserves_order(self):
        p1 = ScoredChunk("p1", "def p1(): pass", 20, "changed_function", True, score=100.0, occurrence_id="occ_p1")
        p2 = ScoredChunk("p2", "def p2(): pass", 15, "changed_function", True, score=100.0, occurrence_id="occ_p2")
        reg = ScoredChunk("reg", "def r(): pass", 10, "caller_context", False, score=20.0, occurrence_id="occ_r")

        # Protected total (35) <= budget (35) while candidate total (45) > budget -> single bundle, reg pruned
        retained, meta = AssessmentExecutionService.run_stage4_governed_knapsack(
            [p1, p2, reg],
            budget=35,
            allow_dynamic_escalation=False,
        )
        assert [c.occurrence_id for c in retained] == ["occ_p1", "occ_p2"]
        assert meta.is_approximated is False

        # Single oversized protected chunk (50 > 20) with dynamic escalation -> single escalated bundle
        oversized = ScoredChunk("p_big", "def big(): pass", 50, "changed_function", True, score=100.0, occurrence_id="occ_big")
        retained_esc, meta_esc = AssessmentExecutionService.run_stage4_governed_knapsack(
            [oversized],
            budget=20,
            allow_dynamic_escalation=True,
        )
        assert [c.occurrence_id for c in retained_esc] == ["occ_big"]
        assert meta_esc.effective_budget == 4020
