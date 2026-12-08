"""Unit tests for Phase 2: Run Ledger V2.

Verifies:
1. Immutability and structural validation of RunLedgerV2.
2. Verified provider rate-card computation (CostStatus.VERIFIED).
3. Rejection of invented costs for unverified/free/unknown models (CostStatus.UNKNOWN).
4. Full serialization and deserialization roundtrip (JSON / dictionary).
5. Integration with Steps 1–3 ContextBundle and provenance extraction.
6. File persistence via save().
"""

from __future__ import annotations

from dataclasses import FrozenInstanceError
from pathlib import Path

import pytest

from pinocchio.core.run_ledger import (
    CostAccounting,
    CostStatus,
    EvidenceProvenance,
    ModelExecutionFacts,
    PatchIdentity,
    RepoProvenance,
    RunLedgerV2,
    TokenAccounting,
    compute_verified_cost,
)
from pinocchio_research.context.bundle import ContextBundle
from pinocchio.ingest.pr_models import IngestedPR, PRMetadata
from pinocchio_research.pruning.pruner import PruningReport
from pinocchio.ingest.widen.llm_understanding import PatchUnderstanding
from pinocchio.ingest.widen.patch_widener import WidenedPatchResult


def test_run_ledger_immutability_and_validation() -> None:
    """Verify RunLedgerV2 is frozen and rejects invalid run IDs."""
    provenance = RepoProvenance(repo="test/repo", pr_number=42, input_mode="github")
    patch = PatchIdentity(patch_hash="abc12345", size_bytes=100)
    model = ModelExecutionFacts(provider="OpenRouter", requested_model="openrouter/free")
    tokens = TokenAccounting(prompt_tokens=500, completion_tokens=100, total_tokens=600)
    evidence = EvidenceProvenance(retrieved_chunks_count=5)
    cost = CostAccounting(cost_status=CostStatus.UNKNOWN, usd_cost=None)

    ledger = RunLedgerV2(
        run_id="run-20261002-test",
        timestamp_utc="2026-10-02T11:00:00Z",
        provenance=provenance,
        patch=patch,
        model=model,
        tokens=tokens,
        evidence=evidence,
        cost=cost,
    )

    assert ledger.run_id == "run-20261002-test"

    # Verify immutability (frozen dataclass)
    with pytest.raises(FrozenInstanceError):
        ledger.run_id = "mutated-run-id"  # type: ignore[misc]

    # Verify non-empty run_id constraint
    with pytest.raises(ValueError, match="run_id must be a non-empty string"):
        RunLedgerV2(
            run_id="",
            timestamp_utc="2026-10-02T11:00:00Z",
            provenance=provenance,
            patch=patch,
            model=model,
            tokens=tokens,
            evidence=evidence,
            cost=cost,
        )


def test_cost_accounting_verified_rate_card() -> None:
    """Verify official verified rate-card computes exact non-invented USD cost."""
    # OpenAI gpt-4o-mini: input = $0.00015/1k, output = $0.0006/1k
    cost = compute_verified_cost(
        provider="openai",
        actual_model="gpt-4o-mini-2024-07-18",
        prompt_tokens=2000,
        completion_tokens=1000,
    )

    assert cost.cost_status == CostStatus.VERIFIED
    # 2 * 0.00015 + 1 * 0.0006 = 0.00030 + 0.00060 = 0.00090
    assert cost.usd_cost == pytest.approx(0.0009, rel=1e-5)
    assert cost.rate_card_source == "official_rate_card:openai"
    assert cost.price_per_1k_input == 0.00015
    assert cost.price_per_1k_output == 0.0006
    assert cost.currency == "USD"
    assert cost.pricing_source_url == "https://openai.com/api/pricing/"
    assert cost.effective_date == "2024-07-18"


def test_cost_accounting_unverified_model_unknown_status() -> None:
    """Verify that unverified providers, free models, or unknown rates NEVER invent USD costs."""
    # Case 1: OpenRouter free router route
    cost_openrouter = compute_verified_cost(
        provider="openrouter",
        actual_model="openrouter/free",
        prompt_tokens=5000,
        completion_tokens=1200,
    )
    assert cost_openrouter.cost_status == CostStatus.UNKNOWN
    assert cost_openrouter.usd_cost is None
    assert cost_openrouter.rate_card_source is None
    assert cost_openrouter.pricing_source_url is None
    assert cost_openrouter.effective_date is None

    # Case 2: Unknown model slug
    cost_unknown = compute_verified_cost(
        provider="unknown_provider",
        actual_model="custom-finetuned-llama",
        prompt_tokens=1000,
        completion_tokens=500,
    )
    assert cost_unknown.cost_status == CostStatus.UNKNOWN
    assert cost_unknown.usd_cost is None
    assert cost_unknown.pricing_source_url is None
    assert cost_unknown.effective_date is None


def test_serialization_and_roundtrip(tmp_path: Path) -> None:
    """Verify 100% loss-free serialization roundtrip to JSON and file."""
    provenance = RepoProvenance(
        repo="pallets/flask",
        pr_number=15448,
        input_mode="github",
        title="Fix division edge case",
        base_commit="a1b2c3d4",
        head_commit="e5f6a7b8",
    )
    patch = PatchIdentity(
        patch_hash="sha256:fedcba9876543210",
        size_bytes=256,
        changed_files_count=1,
        added_lines_count=3,
        removed_lines_count=1,
    )
    model = ModelExecutionFacts(
        provider="OpenRouter",
        requested_model="meta-llama/llama-3.3-70b-instruct:free",
        actual_model="meta-llama/llama-3.3-70b-instruct:free",
        calls_made=1,
        successful_calls=1,
        failed_calls=0,
        fallback_used=False,
        latency_ms=1250.5,
    )
    tokens = TokenAccounting(
        prompt_tokens=1500,
        completion_tokens=350,
        total_tokens=1850,
        context_budget=8000,
        pruned_context_tokens=1200,
    )
    evidence = EvidenceProvenance(
        retrieved_chunks_count=12,
        pruned_chunks_count=7,
        protected_chunks_count=3,
        candidate_chunk_ids=["chunk_1", "chunk_2"],
        selected_chunk_ids=["chunk_1"],
        overfitting_score=0.54,
        overfitting_signals_count=4,
        overfitting_groups_count=1,
    )
    cost = CostAccounting(cost_status=CostStatus.UNKNOWN, usd_cost=None)

    original_ledger = RunLedgerV2(
        run_id="pinocchio-run-15448-audit",
        timestamp_utc="2026-10-02T11:15:30Z",
        provenance=provenance,
        patch=patch,
        model=model,
        tokens=tokens,
        evidence=evidence,
        cost=cost,
    )

    # 1. Dictionary roundtrip
    d = original_ledger.to_dict()
    assert d["cost"]["cost_status"] == "UNKNOWN"
    reconstructed_from_dict = RunLedgerV2.from_dict(d)
    assert reconstructed_from_dict == original_ledger

    # 2. JSON string roundtrip
    json_str = original_ledger.to_json()
    reconstructed_from_json = RunLedgerV2.from_json(json_str)
    assert reconstructed_from_json == original_ledger

    # 3. File persistence roundtrip
    out_file = tmp_path / "audit_runs" / "run_ledger.json"
    saved_path = original_ledger.save(out_file)
    assert saved_path.is_file()
    loaded_from_file = RunLedgerV2.from_json(saved_path.read_text(encoding="utf-8"))
    assert loaded_from_file == original_ledger


def test_from_context_bundle_provenance_integration() -> None:
    """Verify RunLedgerV2 seamlessly derives all provenance facts from ContextBundle."""
    metadata = PRMetadata(
        repo_owner="astropy",
        repo_name="astropy",
        pr_number=7794,
        title="Refactor coordinates transform",
        body="Fixes coordinates transform edge case",
        state="open",
        author="dev",
        base_sha="commit_base_001",
        head_sha="commit_head_002",
        input_mode="github",
    )
    ingested_pr = IngestedPR(
        metadata=metadata,
        unified_diff="--- a/mod.py\n+++ b/mod.py\n@@ -1,2 +1,3 @@\n+x = 1\n",
        changed_files=[],
        commits=[],
        repo_tree=[],
        primary_language="python",
        relevant_test_files=[],
    )
    bundle = ContextBundle.create(
        ingested_pr=ingested_pr,
        widened_result=WidenedPatchResult(),
        understanding=PatchUnderstanding(
            bug_summary="coords bug",
            patch_summary="adds x=1",
            confidence=0.88,
        ),
        selected_chunks=[],
        pruning_report=PruningReport(
            tokens_before=300,
            tokens_after=100,
            chunks_before=5,
            chunks_after=2,
            protected_chunks_kept=1,
            pruned_chunks_count=3,
            max_budget=1000,
        ),
        token_budget=1000,
    )

    assert bundle.run_ledger is not None
    ledger = bundle.run_ledger

    assert ledger.run_id == bundle.run_id
    assert ledger.provenance.repo == "astropy/astropy"
    assert ledger.provenance.pr_number == 7794
    assert ledger.provenance.base_commit == "commit_base_001"
    assert ledger.patch.added_lines_count == 1
    assert ledger.patch.removed_lines_count == 0
    assert ledger.evidence.pruned_chunks_count == 3  # 5 - 2
    assert ledger.evidence.protected_chunks_count == 1
    assert ledger.cost.cost_status == CostStatus.UNKNOWN
    assert ledger.cost.usd_cost is None
