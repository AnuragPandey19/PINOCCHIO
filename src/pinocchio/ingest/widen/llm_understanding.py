"""Step 1 — Structured LLM Patch Understanding with Pydantic Schema Validation.

Transforms:
    Patch + Bug Report + PR Metadata
        ↓
    LLM Completion (OpenRouter / Groq / Gemini / Offline)
        ↓
    Strict Pydantic Schema Validation:
        ├── intent: str
        ├── changed_behavior: str
        ├── affected_symbols: list[str]
        ├── assumptions: list[str]
        ├── suspected_edge_cases: list[str]
        ├── dependencies: list[str]
        ├── retrieval_queries: list[str]
        ├── confidence: float (self-reported 0.0 - 1.0)
        └── uncertainties: list[str]
"""

from __future__ import annotations

import json
import logging
import re
import time
from typing import Any

from pydantic import BaseModel, Field, field_validator

from pinocchio.core.llm_client import sanitize_secrets
from pinocchio.core.runtime_status import LLMRuntimeStatus
from pinocchio.ingest.widen.patch_widener import WidenedPatchResult

logger = logging.getLogger(__name__)

PROMPT_VERSION = "v1.3"
_FORBIDDEN_VERDICTS = {"CORRECT", "OVERFITTED", "ABSTAIN"}


class StructuredPatchUnderstanding(BaseModel):
    """Rigorous Pydantic schema for structured patch understanding.

    Enforces schema boundaries so LLM cannot output arbitrary prose that breaks
    downstream retrieval and pruning components.
    """

    intent: str = Field(
        ...,
        description="Concise description of the problem intent and proposed fix.",
    )
    changed_behavior: str = Field(
        ...,
        description="Detailed description of what behavior is changed by the patch.",
    )
    affected_symbols: list[str] = Field(
        default_factory=list,
        description="List of changed functions, classes, or methods.",
    )
    assumptions: list[str] = Field(
        default_factory=list,
        description="Assumptions made by the author or code regarding inputs or state.",
    )
    suspected_edge_cases: list[str] = Field(
        default_factory=list,
        description=(
            "Potential unhandled edge cases (e.g. None, empty collections, type mismatches)."
        ),
    )
    dependencies: list[str] = Field(
        default_factory=list,
        description="Direct callees, callers, or imported modules relied upon.",
    )
    retrieval_queries: list[str] = Field(
        default_factory=list,
        description="Targeted keyword and semantic queries for RAG.",
    )
    confidence: float = Field(
        default=0.85,
        ge=0.0,
        le=1.0,
        description=(
            "LLM self-reported patch understanding confidence"
            " (not final PINOCCHIO verification confidence P(correct))."
        ),
    )
    uncertainties: list[str] = Field(
        default_factory=list,
        description="Self-reported uncertainties or ambiguous aspects of the patch.",
    )

    @property
    def llm_understanding_confidence(self) -> float:
        """Explicit alias for LLM self-reported understanding confidence.

        NOTE: This represents understanding confidence,
        NOT final verification confidence P(correct).
        """
        return self.confidence

    important_identifiers_cache: list[str] = Field(
        default_factory=list,
        exclude=True,
    )
    test_keywords_cache: list[str] = Field(
        default_factory=list,
        exclude=True,
    )

    def __init__(
        self,
        intent: str | None = None,
        changed_behavior: str | None = None,
        bug_summary: str | None = None,
        patch_summary: str | None = None,
        affected_symbols: list[str] | None = None,
        changed_symbols: list[str] | None = None,
        assumptions: list[str] | None = None,
        suspected_edge_cases: list[str] | None = None,
        dependencies: list[str] | None = None,
        likely_dependencies: list[str] | None = None,
        retrieval_queries: list[str] | None = None,
        search_queries: list[str] | None = None,
        confidence: float = 0.85,
        uncertainties: list[str] | None = None,
        relevant_test_keywords: list[str] | None = None,
        important_identifiers: list[str] | None = None,
        important_identifiers_cache: list[str] | None = None,
        **data: Any,
    ) -> None:
        resolved_intent = intent or bug_summary or "Fix bug in patch"
        resolved_behavior = changed_behavior or patch_summary or "Modified code structure"
        resolved_affected = affected_symbols or changed_symbols or []
        resolved_deps = dependencies or likely_dependencies or []
        resolved_queries = retrieval_queries or search_queries or []
        resolved_ids = important_identifiers_cache or important_identifiers or []
        super().__init__(
            intent=resolved_intent,
            changed_behavior=resolved_behavior,
            affected_symbols=resolved_affected,
            assumptions=assumptions or [],
            suspected_edge_cases=suspected_edge_cases or [],
            dependencies=resolved_deps,
            retrieval_queries=resolved_queries,
            confidence=confidence,
            uncertainties=uncertainties or [],
            important_identifiers_cache=resolved_ids,
            test_keywords_cache=relevant_test_keywords or [],
            **data,
        )

    @field_validator("intent", "changed_behavior")
    @classmethod
    def sanitize_forbidden_verdicts(cls, value: str) -> str:
        """Ensure LLM does not preemptively decide verdicts in Step 1."""
        res = value
        for word in _FORBIDDEN_VERDICTS:
            res = re.sub(rf"\b{word}\b", "[REDACTED]", res, flags=re.IGNORECASE)
        return res

    # -------------------------------------------------------------------------
    # Backward compatibility properties for downstream RAG and Context Bundle
    # -------------------------------------------------------------------------
    @property
    def bug_summary(self) -> str:
        return self.intent

    @property
    def patch_summary(self) -> str:
        return self.changed_behavior

    @property
    def changed_symbols(self) -> list[str]:
        return self.affected_symbols

    @property
    def likely_dependencies(self) -> list[str]:
        return self.dependencies

    @property
    def search_queries(self) -> list[str]:
        return self.retrieval_queries

    @property
    def relevant_test_keywords(self) -> list[str]:
        if self.test_keywords_cache:
            return self.test_keywords_cache
        tests = [f"test_{s}" for s in self.affected_symbols]
        tests.extend(self.affected_symbols)
        return list(dict.fromkeys(tests))

    @property
    def important_identifiers(self) -> list[str]:
        if self.important_identifiers_cache:
            return self.important_identifiers_cache
        # Extract from symbols and queries
        ids = list(self.affected_symbols)
        for q in self.retrieval_queries:
            ids.extend(q.split())
        return list(dict.fromkeys(ids))[:10]

    def to_dict(self) -> dict[str, Any]:
        """Convert model to dictionary including compatibility fields."""
        data = self.model_dump()
        data["bug_summary"] = self.bug_summary
        data["patch_summary"] = self.patch_summary
        data["changed_symbols"] = self.changed_symbols
        data["likely_dependencies"] = self.likely_dependencies
        data["search_queries"] = self.search_queries
        data["relevant_test_keywords"] = self.relevant_test_keywords
        data["important_identifiers"] = self.important_identifiers
        return data


# Type alias for drop-in compatibility
PatchUnderstanding = StructuredPatchUnderstanding


def understand_patch(
    bug_description: str,
    pr_title: str,
    pr_description: str,
    patch_diff: str,
    widened_result: WidenedPatchResult,
    llm_callable: Any | None = None,
    runtime_status: LLMRuntimeStatus | None = None,
    llm_client: Any | None = None,
) -> StructuredPatchUnderstanding:
    """Produce structured PatchUnderstanding using an LLM or deterministic fallback.

    CRITICAL: The LLM must NOT decide CORRECT, OVERFITTED, or ABSTAIN.
    """
    changed_symbols_str = ", ".join(widened_result.all_changed_symbols)
    surrounding_snippets = "\n\n".join(
        f.surrounding_file_context for f in widened_result.files if f.surrounding_file_context
    )

    schema_example = json.dumps(
        {
            "intent": "Concise 1-2 sentence problem intent description",
            "changed_behavior": "Concise 1-2 sentence patch behavioral description",
            "affected_symbols": ["symbol_a", "symbol_b"],
            "assumptions": ["Assumes input is non-empty string"],
            "suspected_edge_cases": ["Null pointer if value is None"],
            "dependencies": ["external_fn", "HelperClass"],
            "retrieval_queries": ["query term 1", "query term 2"],
            "confidence": 0.85,
            "uncertainties": ["Could not verify whether input can be negative"],
        },
        indent=2,
    )

    prompt = (
        f"You are Step 1 Patch Understanding for PINOCCHIO (version: {PROMPT_VERSION}).\n"
        "Analyze the bug description, PR title, PR description, patch diff, and AST context.\n\n"
        "CRITICAL INSTRUCTIONS:\n"
        "1. Do NOT evaluate whether the patch is CORRECT, OVERFITTED, or ABSTAIN.\n"
        "2. You MUST return ONLY a valid JSON object matching this exact schema:\n\n"
        f"{schema_example}\n\n"
        "---\nINPUT DATA:\n"
        f"Bug / Issue Description:\n{bug_description[:2000]}\n\n"
        f"PR Title:\n{pr_title}\n\n"
        f"PR Description:\n{pr_description[:2000]}\n\n"
        f"Changed Functions / Classes:\n{changed_symbols_str or 'None identified'}\n\n"
        f"Patch Diff:\n{patch_diff[:3000]}\n\n"
        f"Surrounding Source Code:\n{surrounding_snippets[:3000]}\n"
    )

    active_callable = llm_callable
    has_client = llm_client is not None and getattr(llm_client, "is_available", False)
    if active_callable is None and has_client and llm_client is not None:
        active_callable = llm_client.complete

    if active_callable is not None:
        try:
            start_t = time.perf_counter()
            raw_response = active_callable(prompt)
            data = _parse_llm_json(raw_response)
            if data:
                result = _validate_and_build(data, widened_result)
                if runtime_status is not None:
                    actual_model = (
                        getattr(llm_client, "last_actual_model", "unknown")
                        if llm_client
                        else "unknown"
                    )
                    lat_ms = (time.perf_counter() - start_t) * 1000.0
                    runtime_status.record_call_success(
                        actual_model=actual_model,
                        latency_ms=lat_ms,
                    )
                return result

            err_msg = "LLM response could not be parsed as valid JSON matching schema"
            if runtime_status is not None:
                runtime_status.record_call_failure(err_msg)
            logger.warning(f"LLM patch understanding: {err_msg}. Using deterministic fallback.")
        except Exception as exc:
            sanitized = sanitize_secrets(str(exc))
            if runtime_status is not None:
                runtime_status.record_call_failure(sanitized)
            msg = f"LLM patch understanding call failed: {sanitized}. Using deterministic fallback."
            logger.warning(msg)

    # Deterministic fallback
    return _deterministic_patch_understanding(
        bug_description=bug_description,
        pr_title=pr_title,
        pr_description=pr_description,
        patch_diff=patch_diff,
        widened_result=widened_result,
    )


def _parse_llm_json(text: str) -> dict[str, Any] | None:
    text = text.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        if lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].startswith("```"):
            lines = lines[:-1]
        text = "\n".join(lines).strip()

    try:
        data = json.loads(text)
        if isinstance(data, dict):
            return data
    except Exception:
        match = re.search(r"\{.*\}", text, re.DOTALL)
        if match:
            try:
                parsed = json.loads(match.group(0))
                if isinstance(parsed, dict):
                    return parsed
            except Exception:
                pass
    return None


def _validate_and_build(
    data: dict[str, Any],
    widened_result: WidenedPatchResult,
) -> StructuredPatchUnderstanding:
    """Validate JSON payload using Pydantic schema with graceful field adaptation."""
    # Map legacy keys if provided by LLM
    intent = str(data.get("intent") or data.get("bug_summary") or "Fix bug in patch").strip()
    changed_behavior = str(
        data.get("changed_behavior") or data.get("patch_summary") or "Modified code structure"
    ).strip()

    affected = (
        data.get("affected_symbols")
        or data.get("changed_symbols")
        or widened_result.all_changed_symbols
    )
    if isinstance(affected, str):
        affected = [affected]

    assumptions = data.get("assumptions") or []
    if isinstance(assumptions, str):
        assumptions = [assumptions]

    edge_cases = data.get("suspected_edge_cases") or []
    if isinstance(edge_cases, str):
        edge_cases = [edge_cases]

    dependencies = (
        data.get("dependencies")
        or data.get("likely_dependencies")
        or widened_result.all_callees[:10]
    )
    if isinstance(dependencies, str):
        dependencies = [dependencies]

    queries = data.get("retrieval_queries") or data.get("search_queries") or []
    if isinstance(queries, str):
        queries = [queries]

    try:
        conf = float(data.get("confidence", 0.85))
        conf = max(0.0, min(1.0, conf))
    except (ValueError, TypeError):
        conf = 0.85

    uncertainties = data.get("uncertainties") or []
    if isinstance(uncertainties, str):
        uncertainties = [uncertainties]

    important_ids = data.get("important_identifiers") or widened_result.all_referenced_symbols[:10]
    if isinstance(important_ids, str):
        important_ids = [important_ids]

    # Validate strictly via Pydantic model constructor
    return StructuredPatchUnderstanding(
        intent=intent,
        changed_behavior=changed_behavior,
        affected_symbols=list(dict.fromkeys(affected)),
        assumptions=list(dict.fromkeys(assumptions)),
        suspected_edge_cases=list(dict.fromkeys(edge_cases)),
        dependencies=list(dict.fromkeys(dependencies)),
        retrieval_queries=list(dict.fromkeys(queries)),
        confidence=conf,
        uncertainties=list(dict.fromkeys(uncertainties)),
        important_identifiers_cache=list(dict.fromkeys(important_ids)),
    )


def _deterministic_patch_understanding(
    bug_description: str,
    pr_title: str,
    pr_description: str,
    patch_diff: str,
    widened_result: WidenedPatchResult,
) -> StructuredPatchUnderstanding:
    """High-quality deterministic fallback extracting structured understanding."""
    # 1. Intent / Bug summary
    if bug_description.strip():
        first_line = bug_description.strip().splitlines()[0]
        intent = first_line[:200]
    elif pr_description.strip():
        first_line = pr_description.strip().splitlines()[0]
        intent = first_line[:200]
    else:
        intent = f"Issue addressed in PR: {pr_title}"

    # 2. Changed behavior / Patch summary
    files_changed_count = len(widened_result.files)
    syms = widened_result.all_changed_symbols
    sym_str = ", ".join(syms) if syms else "module-level code"
    changed_behavior = (
        f"PR '{pr_title}' modifies {files_changed_count} file(s) focusing on {sym_str}."
    )

    # 3. Affected symbols
    affected_symbols = widened_result.all_changed_symbols

    # 4. Important identifiers & assumptions
    important_identifiers: list[str] = []
    assumptions: list[str] = []
    for sym in widened_result.all_referenced_symbols:
        is_type = sym.endswith("Error") or sym.endswith("Exception")
        is_pascal = sym[0].isupper() and len(sym) > 2
        is_identifier = len(sym) >= 4 and not sym.isdigit()
        if is_type or is_pascal or is_identifier:
            important_identifiers.append(sym)

    for err in widened_result.error_handling_contexts:
        parts = err.split()
        if len(parts) >= 2:
            important_identifiers.append(parts[1].strip("()"))

    for term in re.findall(r"\b[A-Za-z0-9_]+Error\b", patch_diff):
        important_identifiers.append(term)

    important_identifiers = list(dict.fromkeys(important_identifiers))[:12]

    # Check for basic assumptions in diff
    if "None" in patch_diff:
        assumptions.append("Guards against None/null inputs")
    if "len(" in patch_diff:
        assumptions.append("Expects collection or sequence input")

    # 5. Suspected edge cases
    suspected_edge_cases: list[str] = []
    if "if " in patch_diff and "else" not in patch_diff:
        suspected_edge_cases.append("Branch without explicit else fallback")
    if "==" in patch_diff:
        suspected_edge_cases.append("Exact equality check may not cover alternative equivalents")

    # 6. Search queries
    queries: list[str] = []
    for sym in affected_symbols:
        queries.append(sym)
        for idf in important_identifiers[:3]:
            queries.append(f"{sym} {idf}")

    if intent and len(intent.split()) > 2:
        words = [w for w in re.findall(r"\b\w+\b", intent) if len(w) > 3]
        if words:
            queries.append(" ".join(words[:4]))

    queries = list(dict.fromkeys(queries))[:8]

    # 7. Likely dependencies
    deps = widened_result.all_callees + widened_result.all_imports[:6]
    likely_dependencies = list(dict.fromkeys(deps))

    return StructuredPatchUnderstanding(
        intent=intent,
        changed_behavior=changed_behavior,
        affected_symbols=affected_symbols,
        assumptions=assumptions,
        suspected_edge_cases=suspected_edge_cases,
        dependencies=likely_dependencies,
        retrieval_queries=queries,
        confidence=0.80,
        uncertainties=["Deterministic offline extraction — external documentation not queried"],
        important_identifiers_cache=important_identifiers,
    )
