"""Evidence Jury Engine for Phase 8.

Coordinates:
1. Dispatching role-specialized evidence agents.
2. Grounding audit via EvidenceGroundingAgent.
3. Deterministic consensus aggregation via JuryAggregator.
4. Structured conflict detection via JuryConflictDetector.
5. Budget cap enforcement and graceful partial report generation.
6. Run Ledger V2 cost accounting and immutable reproducibility trace.
"""

from __future__ import annotations

import hashlib
import json
import re
import time
from collections.abc import Callable
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any

from pinocchio.core.run_ledger import CostStatus, compute_verified_cost
from pinocchio.jury.agents import (
    CorrectnessAgent,
    EdgeCaseAgent,
    EvidenceGroundingAgent,
    OverfittingAgent,
    PatchIntentAgent,
)
from pinocchio.jury.aggregator import JuryAggregator
from pinocchio.jury.conflict import JuryConflictDetector
from pinocchio.jury.models import (
    Claim,
    ConflictSeverity,
    JuryOpinion,
    JuryReport,
    JuryRole,
    JuryRunProvenance,
    VerdictSignal,
)

if TYPE_CHECKING:
    from pinocchio_research.context.bundle import ContextBundle


class EvidenceJuryEngine:
    """Orchestrates multi-view evidence deliberation, grounding, and conflict analysis."""

    def __init__(
        self,
        llm_callable: Callable[[str], str] | None = None,
        provider: str = "None",
        requested_model: str = "None",
        actual_model: str = "unknown",
        seed: int | None = None,
        strict_live_mode: bool = False,
        consolidated_deliberation: bool = True,
    ) -> None:
        self.llm_callable = llm_callable
        self.provider = provider
        self.requested_model = requested_model
        self.actual_model = actual_model
        self.seed = seed
        self.strict_live_mode = strict_live_mode
        self.consolidated_deliberation = consolidated_deliberation

        # Initialize role agents
        self.intent_agent = PatchIntentAgent(
            model_name=actual_model, llm_callable=llm_callable, strict_live_mode=strict_live_mode
        )
        self.correctness_agent = CorrectnessAgent(
            model_name=actual_model, llm_callable=llm_callable, strict_live_mode=strict_live_mode
        )
        self.overfitting_agent = OverfittingAgent(
            model_name=actual_model, llm_callable=llm_callable, strict_live_mode=strict_live_mode
        )
        self.edge_case_agent = EdgeCaseAgent(
            model_name=actual_model, llm_callable=llm_callable, strict_live_mode=strict_live_mode
        )
        self.grounding_agent = EvidenceGroundingAgent(
            model_name=actual_model, llm_callable=llm_callable, strict_live_mode=strict_live_mode
        )

    def _parse_consolidated_json(self, raw_text: str) -> dict[str, Any]:
        """Robustly parse consolidated multi-view JSON, handling markdown blocks and truncation."""
        text = raw_text.strip()
        # 1. Strip markdown fences if present
        if "```" in text:
            m = re.search(r"```(?:json)?\s*([\s\S]*?)\s*```", text)
            if m:
                text = m.group(1).strip()
            else:
                m_open = re.search(r"```(?:json)?\s*([\s\S]*)", text)
                if m_open:
                    text = m_open.group(1).strip()

        # 2. Direct parse attempt
        try:
            return json.loads(text)
        except Exception:
            pass

        # 3. Extract JSON object between outer braces
        first_brace = text.find("{")
        last_brace = text.rfind("}")
        if first_brace != -1 and last_brace > first_brace:
            candidate = text[first_brace : last_brace + 1]
            try:
                return json.loads(candidate)
            except Exception:
                pass

        # 4. Truncation repair: auto-close open quotes, arrays, or braces
        if first_brace != -1:
            truncated = text[first_brace:]
            for suffix in ['"}', '"}}', '"]}}', '}]}}', '"]}}}', '}]}}}', '}}}', '}}']:
                try:
                    return json.loads(truncated + suffix)
                except Exception:
                    continue

        # 5. Regex extraction per role
        recovered: dict[str, Any] = {}
        for role_name in ("intent", "correctness", "overfitting", "edge_case"):
            pattern = rf'"{role_name}"\s*:\s*\{{([^}}]*)\}}'
            match = re.search(pattern, text, re.DOTALL)
            if match:
                body = match.group(1)
                sig_m = re.search(r'"verdict_signal"\s*:\s*"([A-Za-z]+)"', body)
                conf_m = re.search(r'"confidence"\s*:\s*([0-9.]+)', body)
                summary_m = re.search(r'"reasoning_summary"\s*:\s*"([^"]*)"', body)
                recovered[role_name] = {
                    "verdict_signal": sig_m.group(1).upper() if sig_m else "UNCERTAIN",
                    "confidence": float(conf_m.group(1)) if conf_m else 0.5,
                    "reasoning_summary": summary_m.group(1) if summary_m else "Extracted from partial response",
                    "claims": [],
                    "evidence_refs": [],
                }
        if recovered:
            return recovered

        # 6. Fallback: if model returned unparseable text, represent as UNCERTAIN opinions
        return {
            role_name: {
                "verdict_signal": "UNCERTAIN",
                "confidence": 0.5,
                "reasoning_summary": f"Unparseable LLM output: {raw_text[:120].strip()}",
                "claims": [],
                "evidence_refs": [],
            }
            for role_name in ("intent", "correctness", "overfitting", "edge_case")
        }

    def _evaluate_consolidated(
        self,
        patch_diff: str,
        pool: dict[str, str],
        ci_status: str | None,
        issue_text: str = "",
    ) -> list[JuryOpinion]:
        """Executes unified multi-view deliberation across all 4 roles in a single LLM request."""
        evidence_blocks = []
        for chunk_id, content in pool.items():
            evidence_blocks.append(f"### Evidence Chunk `{chunk_id}`:\n```\n{content}\n```")
        evidence_text = (
            "\n\n".join(evidence_blocks) if evidence_blocks else "No repository evidence chunks provided."
        )

        issue_section = (
            f"Original Bug Report / Issue Specification:\n{issue_text.strip()}\n\n"
            if issue_text and issue_text.strip()
            else ""
        )

        prompt = f"""You are the PINOCCHIO Multi-View Evidence Jury.
Analyze the following patch against the repository evidence from four specialized perspectives:
1. intent: Evaluate intended behavioral shift and affected symbols.
2. correctness: Evaluate semantic consistency with intent and repository contracts. Detect fatal regressions or contract violations.
3. overfitting: Critically analyze whether the patch is test-specific (hardcoded constants, trivial branch bypasses, loop flips, or deleting validation). If so, vote OPPOSE.
4. edge_case: Evaluate boundary conditions, null/empty safety, division by zero, and exception safety.

{issue_section}Patch Diff:
{patch_diff[:3500]}

Available Evidence Chunks:
{evidence_text}

CI Status: {ci_status or "UNKNOWN"}

CRITICAL INSTRUCTIONS:
- Keep each reasoning_summary and claim text strictly under 20 words.
- Do NOT output any conversational text, introductory notes, markdown preamble, or explanation outside the JSON.
- Output ONLY the valid, complete JSON object.

Return a STRICT JSON object containing assessments for all 4 roles:
{{
  "intent": {{
    "verdict_signal": "SUPPORT" | "OPPOSE" | "UNCERTAIN",
    "confidence": <float 0.0-1.0>,
    "reasoning_summary": "<string>",
    "claims": [{{"text": "<claim text>", "evidence_refs": ["<chunk_id>"]}}],
    "evidence_refs": ["<chunk_id>"]
  }},
  "correctness": {{
    "verdict_signal": "SUPPORT" | "OPPOSE" | "UNCERTAIN",
    "confidence": <float 0.0-1.0>,
    "reasoning_summary": "<string>",
    "claims": [{{"text": "<claim text>", "evidence_refs": ["<chunk_id>"]}}],
    "evidence_refs": ["<chunk_id>"]
  }},
  "overfitting": {{
    "verdict_signal": "SUPPORT" | "OPPOSE" | "UNCERTAIN",
    "confidence": <float 0.0-1.0>,
    "reasoning_summary": "<string>",
    "claims": [{{"text": "<claim text>", "evidence_refs": ["<chunk_id>"]}}],
    "evidence_refs": ["<chunk_id>"]
  }},
  "edge_case": {{
    "verdict_signal": "SUPPORT" | "OPPOSE" | "UNCERTAIN",
    "confidence": <float 0.0-1.0>,
    "reasoning_summary": "<string>",
    "claims": [{{"text": "<claim text>", "evidence_refs": ["<chunk_id>"]}}],
    "evidence_refs": ["<chunk_id>"]
  }}
}}"""

        t0 = time.perf_counter()
        if self.llm_callable is None:
            raise RuntimeError("llm_callable is not set for consolidated deliberation")

        raw_response = ""
        # v3: only an EMPTY answer is asked again. A failed request is not re-sent:
        # against a local model server a re-send after a timeout doubles the load
        # (the server keeps generating the first answer) - measured 4 Dec 2026.
        for _attempt in range(2):
            raw_response = self.llm_callable(prompt)
            if raw_response and raw_response.strip():
                break

        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        # v3: one call answers for four roles; its REAL token count (from the provider's
        # usage report) is split evenly across them so the per-opinion sum equals it.
        last = getattr(self.llm_callable, "last_call", None)
        call_tokens = (last.total_tokens or 0) if last is not None and last.ok else 0
        answered_by = last.model if last is not None and last.ok else self.actual_model

        data = self._parse_consolidated_json(raw_response)

        role_mapping = {
            "intent": JuryRole.PATCH_INTENT,
            "correctness": JuryRole.CORRECTNESS,
            "overfitting": JuryRole.OVERFITTING,
            "edge_case": JuryRole.EDGE_CASE,
        }

        opinions = []
        for idx, (key, role) in enumerate(role_mapping.items()):
            role_data = data.get(key, {})
            sig_str = str(role_data.get("verdict_signal", "UNCERTAIN")).upper().strip()
            signal = (
                VerdictSignal(sig_str)
                if sig_str in VerdictSignal._value2member_map_
                else VerdictSignal.UNCERTAIN
            )
            conf = float(role_data.get("confidence", 0.5))
            conf = max(0.0, min(1.0, conf))
            claims = [
                Claim(
                    text=str(c.get("text", "")),
                    evidence_refs=[str(r) for r in c.get("evidence_refs", [])],
                )
                for c in role_data.get("claims", [])
                if isinstance(c, dict) and c.get("text")
            ]
            refs = [str(r) for r in role_data.get("evidence_refs", [])]
            summary = str(role_data.get("reasoning_summary", "")).strip()

            opinions.append(
                JuryOpinion(
                    role=role,
                    verdict_signal=signal,
                    confidence=conf,
                    claims=claims,
                    evidence_refs=refs,
                    uncertainties=[str(u) for u in role_data.get("uncertainties", [])],
                    assumptions=[str(a) for a in role_data.get("assumptions", [])],
                    reasoning_summary=summary,
                    is_fallback=False,
                    tokens_used=call_tokens // 4 + (1 if idx < call_tokens % 4 else 0),
                    latency_ms=round(elapsed_ms / 4, 2),
                    model_name=answered_by,
                )
            )

        return opinions

    def evaluate_patch(
        self,
        patch_diff: str,
        context_bundle: ContextBundle | None = None,
        evidence_pool: dict[str, str] | None = None,
        ci_status: str | None = None,
        budget_cap_usd: float | None = None,
        run_id: str | None = None,
        custom_agents: list[Any] | None = None,
        issue_text: str = "",
    ) -> JuryReport:
        """Run complete jury evaluation over the candidate patch."""
        # 1. Prepare evidence pool
        pool: dict[str, str] = {}
        if evidence_pool:
            pool.update(evidence_pool)
        if context_bundle and context_bundle.selected_chunks:
            for c in context_bundle.selected_chunks:
                pool[c.chunk.chunk_id] = c.chunk.content

        # 2. Patch identity & provenance setup
        patch_hash = (
            hashlib.sha256(patch_diff.encode("utf-8")).hexdigest()[:16]
            if patch_diff
            else "empty_patch"
        )
        timestamp = datetime.now(UTC).isoformat()
        resolved_run_id = run_id or f"jury_{patch_hash}_{int(datetime.now(UTC).timestamp())}"

        # 3. Agents to execute
        primary_agents = (
            custom_agents
            if custom_agents is not None
            else [
                self.intent_agent,
                self.correctness_agent,
                self.overfitting_agent,
                self.edge_case_agent,
            ]
        )

        opinions: list[JuryOpinion] = []
        total_tokens = 0
        budget_exhausted = False

        # 4. Consolidated or Sequential execution
        if self.llm_callable is not None and self.consolidated_deliberation and custom_agents is None:
            try:
                opinions = self._evaluate_consolidated(
                    patch_diff=patch_diff,
                    pool=pool,
                    ci_status=ci_status,
                    issue_text=issue_text,
                )
                total_tokens = sum(o.tokens_used for o in opinions)
            except Exception as exc:
                if self.strict_live_mode:
                    raise RuntimeError(f"LIVE_LLM consolidated evaluation failed: {exc}") from exc
                opinions = []

        if not opinions:
            for agent in primary_agents:
                if budget_cap_usd is not None:
                    # Check current verified cost estimate
                    current_cost = compute_verified_cost(
                        provider=self.provider,
                        actual_model=self.actual_model,
                        prompt_tokens=int(total_tokens * 0.7),
                        completion_tokens=int(total_tokens * 0.3),
                    )
                    if current_cost.usd_cost is not None and current_cost.usd_cost >= budget_cap_usd:
                        budget_exhausted = True
                        break

                op = agent.evaluate(
                    patch_diff=patch_diff,
                    context_bundle=context_bundle,
                    evidence_pool=pool,
                    ci_status=ci_status,
                    issue_text=issue_text,
                )
                opinions.append(op)
                total_tokens += op.tokens_used

        # 5. Evidence Grounding Audit
        grounding_op, audited_opinions = self.grounding_agent.audit_opinions(
            opinions=opinions,
            evidence_pool=pool,
            patch_diff=patch_diff,
        )
        all_opinions = audited_opinions + [grounding_op]

        # 6. Consensus Metrics
        metrics = JuryAggregator.aggregate_metrics(
            opinions=all_opinions,
            evidence_pool=pool,
        )

        # 7. Conflict Detection
        conflicts = JuryConflictDetector.detect_conflicts(
            opinions=all_opinions,
            metrics=metrics,
            ci_status=ci_status,
            evidence_pool=pool,
        )

        # 8. Summary Signal
        summary_signal, summary_reason = JuryAggregator.determine_summary_signal(
            metrics=metrics,
            conflicts=conflicts,
        )

        # 9. High conflict & escalation flags
        has_high_severity = any(c.severity == ConflictSeverity.HIGH for c in conflicts)
        # Escalate if high severity conflict exists or grounding gap is critical
        recommended_escalation = (
            has_high_severity
            or metrics.unsupported_claim_ratio >= 0.40
            or summary_signal == "UNCERTAIN"
        )

        # 10. Cost Accounting via Run Ledger V2
        prompt_tokens = int(total_tokens * 0.7)
        completion_tokens = int(total_tokens * 0.3)
        cost_acc = compute_verified_cost(
            provider=self.provider,
            actual_model=self.actual_model,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
        )

        provenance = JuryRunProvenance(
            run_id=resolved_run_id,
            patch_hash=patch_hash,
            timestamp_utc=timestamp,
            requested_model=self.requested_model,
            actual_model=self.actual_model,
            provider=self.provider,
            evidence_ids=sorted(pool.keys()),
            deterministic_seed=self.seed,
            budget_cap_usd=budget_cap_usd,
            budget_exhausted=budget_exhausted,
        )

        return JuryReport(
            opinions=all_opinions,
            metrics=metrics,
            conflicts=conflicts,
            provenance=provenance,
            has_high_severity_conflict=has_high_severity,
            recommended_escalation=recommended_escalation,
            total_tokens=total_tokens,
            total_usd=cost_acc.usd_cost,
            cost_status=(
                CostStatus.VERIFIED.value
                if cost_acc.cost_status == CostStatus.VERIFIED
                else CostStatus.UNKNOWN.value
            ),
            summary_verdict_signal=summary_signal,
            summary_explanation=summary_reason,
        )
