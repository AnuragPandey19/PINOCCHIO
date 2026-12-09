"""v4: relevance (R in the budget score) is real, so the knapsack keeps related code.

v3 gave every chunk the same R and none of the evidence labels had a prior, so the only thing
that varied was size, and the knapsack kept the most small chunks it could fit.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

import pytest

from pinocchio.budget.scoring_and_knapsack import ScoredChunk, TokenScoringEngine
from pinocchio.core import pipeline as services
from pinocchio.core.storage import StorageEngine
from pinocchio.retrieve import relevance as rel


@dataclass
class Item:  # the EvidenceItem fields relevance reads
    chunk_id: str
    content: str
    is_protected: bool = False
    category: str = "hop2_helper"
    symbol_name: str = "f"
    file_path: str = "x.py"
    start_line: int = 1
    end_line: int = 2
    language: str = "python"
    tokens: int = 20


DIFF = """--- a/pkg/billing.py
+++ b/pkg/billing.py
@@ -1,2 +1,4 @@
 def apply_discount(total, rate):
+    if rate > 1:
+        raise ValueError(rate)
     return total * (1 - rate)
"""


def test_query_has_the_changed_names_the_issue_and_the_changed_lines() -> None:
    q = rel.build_query(DIFF, "Discount over 100% gives negative totals", {"apply_discount"})
    assert "apply_discount" in q and "negative totals" in q and "raise ValueError(rate)" in q
    assert "+++" not in q and "---" not in q


def test_keyword_search_ranks_related_code_first_and_skips_protected() -> None:
    items = [
        Item("changed", "def apply_discount(total, rate): ...", is_protected=True, category="diff_gold"),
        Item("caller", "def checkout(cart):\n    return apply_discount(cart.total, cart.rate)"),
        Item("unrelated", "def format_date(d):\n    return d.isoformat()"),
    ]
    scores, status = rel.score_relevance(items, rel.build_query(DIFF, "", {"apply_discount"}), mode="bm25")
    assert "changed" not in scores
    assert scores["caller"] == 1.0 and scores.get("unrelated", 0.0) < scores["caller"]
    assert status["keyword"] is True and status["embeddings"] == "not used" and status["reranker"] == "not used"


def test_off_mode_scores_nothing_like_v3() -> None:
    scores, status = rel.score_relevance([Item("a", "x")], "x", mode="off")
    assert scores == {} and status["mode"] == "off"


def test_unknown_mode_is_a_clear_error(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(rel.MODE_ENV, "turbo")
    with pytest.raises(ValueError, match="full, bm25, off"):
        rel.retrieval_mode()


def test_full_mode_records_which_models_really_ran(monkeypatch: pytest.MonkeyPatch) -> None:
    import pinocchio.retrieve.dense as dense_mod
    import pinocchio.retrieve.reranker as rerank_mod

    class FakeDense:
        def __init__(self, chunks: list) -> None:
            self.chunks, self._is_fallback, self.model_name = chunks, True, "BAAI/bge-small-en-v1.5"

        def search(self, query: str, top_k: int = 20) -> list:
            return [(c, i + 1, 1.0 / (i + 1)) for i, c in enumerate(self.chunks)]

    class FakeReranker:
        model_name, _model = "cross-encoder/ms-marco-MiniLM-L-6-v2", object()

        def rerank(self, query: str, candidates: list, top_k: int | None = None) -> list:
            return candidates

    monkeypatch.setattr(dense_mod, "DenseRetriever", FakeDense)
    monkeypatch.setattr(rerank_mod, "CrossEncoderReranker", FakeReranker)
    items = [Item("caller", "apply_discount(x, y)"), Item("other", "format_date(d)")]
    _scores, status = rel.score_relevance(items, "apply_discount", mode="full")
    assert status["embeddings"] == "fallback encoder (model not loaded)"   # said, not hidden
    assert status["reranker"] == "cross-encoder/ms-marco-MiniLM-L-6-v2"


def test_labels_have_real_priors_now() -> None:
    engine = TokenScoringEngine()
    caller = ScoredChunk(chunk_id="c", content="x", tokens=50, category="hop1_core", is_protected=False, relevance_raw=1.0)
    helper = ScoredChunk(chunk_id="h", content="y", tokens=50, category="hop2_helper", is_protected=False, relevance_raw=0.0)
    engine.score_chunks([caller, helper])
    assert caller.score > helper.score
    assert engine.category_priors["hop1_core"] == 0.75 and engine.category_priors["test_related"] == 0.90


# --------------------------------------------------------------------------- end to end
CHANGED = "def apply_discount(total, rate):\n    return total * (1 - rate)\n"
CALLER = "def checkout(cart):\n    subtotal = sum(i.price for i in cart.items)\n    return apply_discount(subtotal, cart.rate)\n"
HELPER = "def format_receipt(lines):\n    header = 'RECEIPT'\n    return header + chr(10).join(str(x) for x in lines)\n"


def test_knapsack_keeps_the_caller_not_an_unrelated_helper(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    repo = tmp_path / "repo"
    (repo / "pkg").mkdir(parents=True)
    (repo / "pkg" / "billing.py").write_text(CHANGED)
    (repo / "pkg" / "cart.py").write_text(CALLER)
    (repo / "pkg" / "receipt.py").write_text(HELPER)
    s = StorageEngine(db_path=tmp_path / "r.db")
    monkeypatch.setattr(StorageEngine, "_instance", s)
    s.create_repository(repo_id="repo_1", name="shop", source_type="local", storage_path=str(repo), file_count=3,
                        total_bytes=1, languages={"python": 3},
                        files_manifest=["pkg/billing.py", "pkg/cart.py", "pkg/receipt.py"])
    from pinocchio.budget.tokenizer import count_tokens

    protected = count_tokens(CHANGED)  # the whole changed function
    budget = protected + max(count_tokens(CALLER), count_tokens(HELPER)) + 2  # room for ONE of the two
    s.create_assessment(assessment_id="asm_k", title="t", patch_diff=DIFF, repository_id="repo_1",
                        patch_hash=hashlib.sha256(DIFF.encode()).hexdigest(), token_budget=max(budget, 100))
    services.AssessmentExecutionService(s)._execute_pipeline_sync("asm_k")
    a = s.get_assessment("asm_k")
    assert a["status"] == "COMPLETED", a.get("error_message")
    with s.connection() as conn:
        kept = {r[0] for r in conn.execute("SELECT symbol_name FROM evidence_items WHERE assessment_id='asm_k'")}
        stages = json.loads(conn.execute("SELECT stages_json FROM execution_traces WHERE assessment_id='asm_k'").fetchone()[0])
    assert "apply_discount" in kept and "checkout" in kept
    retrieval = next(st for st in stages if st["name"] == "Semantic Dependency Retrieval")["metrics"]["retrieval"]
    assert retrieval["mode"] == "bm25" and retrieval["keyword"] is True


def test_reranker_model_is_loaded_once_per_server(monkeypatch: pytest.MonkeyPatch) -> None:
    import sys
    import types

    import pinocchio.retrieve.reranker as rr

    loads = []

    class FakeCrossEncoder:
        def __init__(self, name: str) -> None:
            loads.append(name)

    monkeypatch.setitem(sys.modules, "sentence_transformers", types.SimpleNamespace(CrossEncoder=FakeCrossEncoder))
    monkeypatch.setattr(rr, "_MODEL_CACHE", {})
    first, second = rr.CrossEncoderReranker(), rr.CrossEncoderReranker()
    assert first._get_model() is second._get_model()
    assert loads == ["cross-encoder/ms-marco-MiniLM-L-6-v2"]


def test_keyword_ranking_is_the_default(monkeypatch) -> None:  # noqa: ANN001
    """v4 ranking comparison, 9 Dec 2026: full ranking cost 15-22 s and did not pick better code."""
    import pinocchio.retrieve.relevance as rel

    monkeypatch.delenv(rel.MODE_ENV, raising=False)
    assert rel.retrieval_mode() == "bm25"
