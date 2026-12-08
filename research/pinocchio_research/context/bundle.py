"""Context bundle data model aggregating results from Steps 1–3."""

from __future__ import annotations

import hashlib
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from pinocchio_research.analysis.overfitting import OverfittingReport
from pinocchio.core.runtime_status import LLMRuntimeStatus
from pinocchio.ingest.pr_models import IngestedPR
from pinocchio_research.pruning.pruner import PruningReport
from pinocchio.retrieve.models import RetrievedChunk
from pinocchio.ingest.widen.llm_understanding import PatchUnderstanding
from pinocchio.ingest.widen.patch_widener import WidenedPatchResult

if TYPE_CHECKING:
    from pinocchio.core.run_ledger import RunLedgerV2


@dataclass
class ContextBundle:
    """Optimized Context Bundle passed from Step 3 to Step 4."""

    run_id: str
    generated_at: str
    ingested_pr: IngestedPR
    widened_result: WidenedPatchResult
    understanding: PatchUnderstanding
    selected_chunks: list[RetrievedChunk]
    pruning_report: PruningReport
    token_budget: int
    overfitting_report: OverfittingReport | None = None
    runtime_status: LLMRuntimeStatus | None = None
    patch_hash: str = ""
    run_ledger: RunLedgerV2 | None = None

    @classmethod
    def create(
        cls,
        ingested_pr: IngestedPR,
        widened_result: WidenedPatchResult,
        understanding: PatchUnderstanding,
        selected_chunks: list[RetrievedChunk],
        pruning_report: PruningReport,
        token_budget: int,
        overfitting_report: OverfittingReport | None = None,
        runtime_status: LLMRuntimeStatus | None = None,
        patch_hash: str = "",
        run_ledger: RunLedgerV2 | None = None,
    ) -> ContextBundle:
        now_str = datetime.now(UTC).isoformat()
        run_id = f"pinocchio-{uuid.uuid4().hex[:10]}"
        computed_hash = patch_hash
        if not computed_hash and ingested_pr.unified_diff:
            digest = hashlib.sha256(ingested_pr.unified_diff.encode("utf-8"))
            computed_hash = digest.hexdigest()[:16]
        bundle = ContextBundle(
            run_id=run_id,
            generated_at=now_str,
            ingested_pr=ingested_pr,
            widened_result=widened_result,
            understanding=understanding,
            selected_chunks=selected_chunks,
            pruning_report=pruning_report,
            token_budget=token_budget,
            overfitting_report=overfitting_report,
            runtime_status=runtime_status,
            patch_hash=computed_hash,
            run_ledger=run_ledger,
        )
        if bundle.run_ledger is None:
            try:
                from pinocchio.core.run_ledger import RunLedgerV2

                bundle.run_ledger = RunLedgerV2.from_context_bundle(bundle)
            except Exception:
                pass
        return bundle
