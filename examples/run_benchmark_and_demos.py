"""
PINOCCHIO v2.4 — Final Reproducible Benchmark & Live Demonstration Script.

Executes:
- Task E: Reproducible benchmark across Python, Java, and JavaScript using actual tokenizer counts,
  separately measuring CONFIG_C and CONFIG_D execution times, reading actual compression/fallback
  telemetry (reporting None when unavailable, never hardcoding), and distinguishing optimization
  savings, compression savings, and combined final savings.
  Saves results to test_results/FINAL_BENCHMARK_RESULTS.csv.
- Task F: Three live demonstration scenarios (Token Budget Optimization with real Exact vs Greedy
  counterexample, Protected Evidence, Language & Fallback Handling) and saves verified outputs to
  test_results/FINAL_DEMO_OUTPUTS.json.
"""

from __future__ import annotations

import csv
import json
import sys
import time
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
DEV_SRC = ROOT / "TokenOptimizer_Developer_Edition" / "src"
if str(DEV_SRC) not in sys.path:
    sys.path.insert(0, str(DEV_SRC))

from token_optimizer import OptimizerConfiguration, TokenOptimizer
from token_optimizer.algorithms.scoring_and_knapsack import (
    OptimizationPolicy,
    SCORE_QUANTIZATION_SCALE,
    ScoredChunk,
    TokenScoringEngine,
    solve_exact_01_knapsack,
    solve_greedy_density_knapsack,
    solve_knapsack_with_protected_set,
)
from token_optimizer.algorithms.syntax_aware_compressor import (
    SyntaxAwareCompressor,
    syntax_aware_compress_evaluated,
)
from token_optimizer.utils.tokenizer import count_tokens


class _PassthroughScoringEngine(TokenScoringEngine):
    """Preserves caller-supplied chunk scores while updating density."""

    def score_chunks(self, candidates, selected_seeds=None):
        for c in candidates:
            c.density = c.score / c.tokens if c.tokens > 0 else 0.0


def run_task_e_benchmark() -> list[dict]:
    opt = TokenOptimizer()

    scenarios = [
        {
            "name": "python_billing_service",
            "language": "python",
            "budget": 140,
            "patch": (
                "--- a/billing.py\n"
                "+++ b/billing.py\n"
                "@@ -1,3 +1,4 @@\n"
                " def charge(amount: float) -> float:\n"
                "+    if amount <= 0: raise ValueError('invalid')\n"
                "     return amount * 1.05\n"
            ),
            "files": {
                "billing.py": (
                    "def charge(amount: float) -> float:\n"
                    "    if amount <= 0:\n"
                    "        raise ValueError('invalid')\n"
                    "    return amount * 1.05\n\n"
                    "def reconcile_ledger(entries):\n"
                    "    # Non-essential comment 1\n"
                    "    # Non-essential comment 2\n"
                    "    total = 0\n"
                    "    for i in range(50):\n"
                    "        for j in range(50):\n"
                    "            total += i * j + len(entries)\n"
                    "            tmp = [x * 2 for x in entries]\n"
                    "            total -= sum(tmp)\n"
                    "    return total\n\n"
                    "def unused_formatter(v):\n"
                    "    # Extra helper\n"
                    "    return f'{v:.2f}'\n"
                ),
            },
        },
        {
            "name": "java_account_service",
            "language": "java",
            "budget": 120,
            "patch": (
                "--- a/Account.java\n"
                "+++ b/Account.java\n"
                "@@ -1,3 +1,4 @@\n"
                " public class Account {\n"
                "+    // guard\n"
                "     public int debit(int amt) { return amt; }\n"
                " }\n"
            ),
            "files": {
                "Account.java": (
                    "package com.demo;\n"
                    "public class Account {\n"
                    "    public int debit(int amt) {\n"
                    "        if (amt <= 0) throw new IllegalArgumentException(\"bad\");\n"
                    "        return amt;\n"
                    "    }\n"
                    "    public int auditSum(int n) {\n"
                    "        // trivial loop comment\n"
                    "        int s = 0;\n"
                    "        for (int i = 0; i < n; i++) {\n"
                    "            s += i;\n"
                    "        }\n"
                    "        return s;\n"
                    "    }\n"
                    "}\n"
                ),
            },
        },
        {
            "name": "javascript_order_validator",
            "language": "javascript",
            "budget": 110,
            "patch": (
                "--- a/order.js\n"
                "+++ b/order.js\n"
                "@@ -1,3 +1,4 @@\n"
                " function validateOrder(o) {\n"
                "+    if (!o) return false;\n"
                "     return true;\n"
                " }\n"
            ),
            "files": {
                "order.js": (
                    "function validateOrder(o) {\n"
                    "    if (!o) return false;\n"
                    "    return true;\n"
                    "}\n\n"
                    "function computeDiscount(items) {\n"
                    "    // trivial comment 1\n"
                    "    // trivial comment 2\n"
                    "\n\n\n"
                    "    let total = 0;\n"
                    "    for (let i = 0; i < items.length; i++) {\n"
                    "        total += items[i].price;\n"
                    "    }\n"
                    "    return total;\n"
                    "}\n"
                ),
            },
        },
    ]

    rows = []
    for sc in scenarios:
        raw_repo_file_tokens = sum(count_tokens(txt) for txt in sc["files"].values())

        t_c0 = time.perf_counter()
        res_c = opt.optimize_files(
            repo_files=sc["files"],
            patch_diff=sc["patch"],
            token_budget=sc["budget"],
            config=OptimizerConfiguration.CONFIG_C,
            language=sc["language"],
        )
        config_c_time_ms = round((time.perf_counter() - t_c0) * 1000, 2)

        t_d0 = time.perf_counter()
        res_d = opt.optimize_files(
            repo_files=sc["files"],
            patch_diff=sc["patch"],
            token_budget=sc["budget"],
            config=OptimizerConfiguration.CONFIG_D,
            language=sc["language"],
        )
        config_d_time_ms = round((time.perf_counter() - t_d0) * 1000, 2)

        config_c_serialized_tokens = res_c.context_tokens_retained
        config_d_serialized_tokens = res_d.context_tokens_retained
        # Same measurement boundary (serialized retained context): positive = saved, negative = expansion
        compression_serialized_delta = config_c_serialized_tokens - config_d_serialized_tokens
        # Different measurement boundaries (raw repository files vs serialized retained context):
        # reported as an explicit boundary-crossing delta, not directly comparable savings.
        serialized_vs_raw_repo_delta = config_d_serialized_tokens - raw_repo_file_tokens

        # Read solver_algorithm from metadata if exposed by PipelineOptimizationResult, else None
        solver_alg = getattr(res_d, "solver_algorithm", None)

        # Measure actual fallback cases from compression_records if available, else None
        comp_records = getattr(res_d, "compression_records", None)
        if isinstance(comp_records, dict) and comp_records:
            has_fb_field = any(isinstance(v, dict) and "fallback_used" in v for v in comp_records.values())
            fallback_cases = (
                sum(1 for v in comp_records.values() if isinstance(v, dict) and v.get("fallback_used"))
                if has_fb_field
                else None
            )
        else:
            fallback_cases = None

        rows.append({
            "scenario": sc["name"],
            "language": sc["language"],
            "original_candidate_chunks": len(res_d.selected_items) + len(res_d.excluded_items),
            "selected_chunks": res_d.retained_chunks_count,
            "raw_repo_file_tokens": raw_repo_file_tokens,
            "token_budget": sc["budget"],
            "config_c_serialized_retained_tokens": config_c_serialized_tokens,
            "config_d_serialized_retained_tokens": config_d_serialized_tokens,
            "compression_serialized_tokens_saved": compression_serialized_delta,
            "serialized_vs_raw_repo_token_delta": serialized_vs_raw_repo_delta,
            "config_c_time_ms": config_c_time_ms,
            "config_d_time_ms": config_d_time_ms,
            "solver_algorithm": solver_alg if solver_alg is not None else "unavailable",
            "protected_evidence_retained": res_d.protected_chunks_retained,
            "fallback_cases": fallback_cases if fallback_cases is not None else "unavailable",
        })

    out_csv = ROOT / "FINAL_BENCHMARK_RESULTS.csv"
    with out_csv.open("w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)

    return rows


def run_task_f_demos() -> dict:
    # Demo 1: Genuine Exact vs Greedy Counterexample
    # Protected chunk: 40 tokens, score 100 -> remaining budget = 60
    # Aux: high_density_trap (10 tok, score 20, density 2.0) vs opt_pair_1 (30 tok, 45, 1.5) + opt_pair_2 (30 tok, 45, 1.5)
    prot = ScoredChunk("auth_guard", "def check_auth(u): ...", 40, "changed_function", True, score=100.0, occurrence_id="occ_1")
    aux_exact = [
        ScoredChunk("high_density_trap", "def trap(): pass", 10, "caller_context", False, score=20.0, density=2.0, occurrence_id="occ_2"),
        ScoredChunk("opt_pair_1", "def test_a(): ...", 30, "regression_test", False, score=45.0, density=1.5, occurrence_id="occ_3"),
        ScoredChunk("opt_pair_2", "def test_b(): ...", 30, "regression_test", False, score=45.0, density=1.5, occurrence_id="occ_4"),
    ]
    aux_greedy = [
        ScoredChunk("high_density_trap", "def trap(): pass", 10, "caller_context", False, score=20.0, density=2.0, occurrence_id="occ_2"),
        ScoredChunk("opt_pair_1", "def test_a(): ...", 30, "regression_test", False, score=45.0, density=1.5, occurrence_id="occ_3"),
        ScoredChunk("opt_pair_2", "def test_b(): ...", 30, "regression_test", False, score=45.0, density=1.5, occurrence_id="occ_4"),
    ]

    exact_res = solve_knapsack_with_protected_set(
        [prot] + aux_exact,
        net_budget=100,
        scoring_engine=_PassthroughScoringEngine(),
        policy=OptimizationPolicy(solver_mode="exact", quantization_scale=SCORE_QUANTIZATION_SCALE),
    )
    greedy_aux_sel, _, greedy_aux_score = solve_greedy_density_knapsack(aux_greedy, capacity=60, recalculate_scores=False)

    exact_total_score = sum(c.score for c in exact_res.selected)
    greedy_selected_all = [prot] + greedy_aux_sel
    greedy_total_score = sum(c.score for c in greedy_selected_all)

    demo1 = {
        "budget": 100,
        "exact": {
            "selected_ids": [c.chunk_id for c in exact_res.selected],
            "dropped_ids": [c.chunk_id for c in exact_res.dropped],
            "retained_tokens": sum(c.tokens for c in exact_res.selected),
            "total_score": exact_total_score,
            "algorithm_used": exact_res.metadata.algorithm_used.value,
            "optimality_guarantee": exact_res.metadata.optimality_guarantee.value,
        },
        "greedy": {
            "selected_ids": [c.chunk_id for c in greedy_selected_all],
            "retained_tokens": sum(c.tokens for c in greedy_selected_all),
            "total_score": greedy_total_score,
            "algorithm_used": "GREEDY_DENSITY",
            "optimality_guarantee": "HEURISTIC_NO_GUARANTEE",
        },
    }

    # Demo 2: Protected Evidence Survival Under Compression
    demo2_code = (
        "def process_payment(user, amount):\n"
        "    # trivial comment to remove\n"
        "    if user is None:\n"
        "        return None\n"
        "    try:\n"
        "        def inner_fee(x):\n"
        "            return x * 0.02\n"
        "        fee = inner_fee(amount)\n"
        "        amount += fee\n"
        "    except ValueError:\n"
        "        raise\n"
        "    return amount\n"
    )
    ev2 = syntax_aware_compress_evaluated(demo2_code, language="python")
    demo2 = {
        "original_tokens": ev2.original_tokens,
        "compressed_tokens": ev2.compressed_tokens,
        "syntax_validated": ev2.syntax_validated,
        "preserved_return": "return amount" in ev2.final_code,
        "preserved_guard": "if user is None:" in ev2.final_code,
        "preserved_exception": "except ValueError:" in ev2.final_code,
        "preserved_nested_fn": "def inner_fee(x):" in ev2.final_code,
        "preserved_augassign": "amount += fee" in ev2.final_code,
        "removed_trivial_comment": "trivial comment" not in ev2.final_code,
    }

    # Demo 3: Language and Fallback Handling
    ev_py = syntax_aware_compress_evaluated("def ok(x):\n    # c\n    return x\n", file_path="ok.py")
    ev_js = syntax_aware_compress_evaluated("function ok(x) {\n    // c\n    return x;\n}\n", file_path="ok.js")
    ev_unk = syntax_aware_compress_evaluated("arbitrary unknown text 123", language=None, file_path=None)
    with patch.dict("sys.modules", {"tree_sitter_cpp": None}):
        comp_no_cpp = SyntaxAwareCompressor()
        ev_no_cpp = comp_no_cpp.compress_with_evaluation("int f() { return 1; }\n", language="cpp")

    demo3 = {
        "python": {"lang": ev_py.detected_language, "parser": ev_py.selected_parser, "fallback": ev_py.fallback_used},
        "javascript": {"lang": ev_js.detected_language, "parser": ev_js.selected_parser, "fallback": ev_js.fallback_used},
        "unknown": {"lang": ev_unk.detected_language, "fallback": ev_unk.fallback_used, "reason": ev_unk.fallback_reason},
        "missing_cpp_grammar": {"lang": ev_no_cpp.detected_language, "available": ev_no_cpp.parser_available, "fallback": ev_no_cpp.fallback_used, "reason": ev_no_cpp.fallback_reason},
    }

    demos = {"demo1_budget_optimization": demo1, "demo2_protected_evidence": demo2, "demo3_language_and_fallback": demo3}
    (ROOT / "FINAL_DEMO_OUTPUTS.json").write_text(json.dumps(demos, indent=2), encoding="utf-8")
    return demos


if __name__ == "__main__":
    b_rows = run_task_e_benchmark()
    print("=== TASK E BENCHMARK ===")
    for r in b_rows:
        print(r)
    d_out = run_task_f_demos()
    print("=== TASK F DEMOS ===")
    print(json.dumps(d_out, indent=2))
