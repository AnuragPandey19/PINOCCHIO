"""Retrieval query generator for hybrid BM25 and dense retrieval.

Generates exact keyword queries, semantic natural language queries, and targeted test queries.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from pinocchio.ingest.widen.llm_understanding import PatchUnderstanding
from pinocchio.ingest.widen.patch_widener import WidenedPatchResult


@dataclass
class RetrievalQueries:
    """Set of keyword, semantic, and structural retrieval queries."""

    keyword_queries: list[str] = field(default_factory=list)  # For BM25
    dense_queries: list[str] = field(default_factory=list)  # For dense embeddings
    test_queries: list[str] = field(default_factory=list)  # Target test suites
    dependency_queries: list[str] = field(default_factory=list)  # Target callees/callers


def generate_retrieval_queries(
    widened_result: WidenedPatchResult,
    understanding: PatchUnderstanding,
    pr_title: str,
    pr_body: str,
) -> RetrievalQueries:
    """Create both exact/keyword and semantic queries from patch and issue metadata."""
    keyword_queries: list[str] = []
    dense_queries: list[str] = []
    test_queries: list[str] = []
    dependency_queries: list[str] = []

    # 1. Changed functions, classes, and symbols (as strings)
    changed_symbols: list[str] = (
        list(widened_result.all_changed_symbols)
        if widened_result.all_changed_symbols
        else list(understanding.changed_symbols)
    )
    important_ids: list[str] = (
        list(widened_result.all_referenced_symbols)
        if widened_result.all_referenced_symbols
        else list(understanding.important_identifiers)
    )

    # BM25 Keyword Query: e.g. "divide ZeroDivisionError calculator"
    for wf in widened_result.files:
        file_base = wf.file_path.split("/")[-1].split(".")[0]
        for sym_obj in wf.changed_symbols:
            # Combination: func + important id + file
            key_parts = [sym_obj.symbol_name]
            if sym_obj.enclosing_class:
                key_parts.append(sym_obj.enclosing_class)
            key_parts.extend(sym_obj.error_handling)
            key_parts.extend(wf.referenced_symbols[:3])
            key_parts.append(file_base)
            keyword_queries.append(" ".join(key_parts))

    # General keyword queries
    if changed_symbols:
        sym_str = " ".join(changed_symbols)
        id_str = " ".join(important_ids[:4])
        keyword_queries.append(f"{sym_str} {id_str}".strip())

    # Include LLM search queries
    for q in understanding.search_queries:
        if len(q.split()) <= 4:
            keyword_queries.append(q)
        else:
            dense_queries.append(q)

    # 2. Dense Semantic Queries
    # Example: "code responsible for handling division by zero"
    if understanding.bug_summary:
        dense_queries.append(f"code responsible for {understanding.bug_summary}")
        dense_queries.append(understanding.bug_summary)

    if pr_title:
        dense_queries.append(f"implementation for {pr_title}")

    if pr_body and len(pr_body.split()) < 30:
        dense_queries.append(pr_body.strip())

    for sym_name in changed_symbols:
        dense_queries.append(f"implementation and callers of function {sym_name}")

    # 3. Test Queries
    for sym_name in changed_symbols:
        test_queries.append(f"test_{sym_name}")
        test_queries.append(f"{sym_name} test")

    for kw in understanding.relevant_test_keywords:
        test_queries.append(kw)

    # 4. Dependency Queries
    for callee in widened_result.all_callees:
        dependency_queries.append(f"def {callee}")
    for imp in widened_result.all_imports:
        dependency_queries.append(imp)

    # Clean and deduplicate queries
    def _clean(q_list: list[str]) -> list[str]:
        cleaned: list[str] = []
        for q in q_list:
            q_clean = re.sub(r"\s+", " ", q).strip()
            if q_clean and q_clean not in cleaned:
                cleaned.append(q_clean)
        return cleaned

    return RetrievalQueries(
        keyword_queries=_clean(keyword_queries)[:6],
        dense_queries=_clean(dense_queries)[:6],
        test_queries=_clean(test_queries)[:6],
        dependency_queries=_clean(dependency_queries)[:6],
    )
