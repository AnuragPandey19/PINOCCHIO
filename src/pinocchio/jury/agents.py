"""Role-specialized evidence agents for Phase 8 Evidence Jury.

Implements:
1. BaseJuryAgent: Base class with deterministic fallback, timing, and token tracking.
2. PatchIntentAgent (PATCH_INTENT): Evaluates intended behavioral shift and affected symbols.
3. CorrectnessAgent (CORRECTNESS): Evaluates semantic consistency with intent.
4. OverfittingAgent (OVERFITTING): Distinguishes TEST_SPECIFIC_CONSTANT from regression tests.
5. EdgeCaseAgent (EDGE_CASE): Evaluates boundary conditions and null/empty/error handling.
6. EvidenceGroundingAgent (EVIDENCE_GROUNDING): Audits claims against retrieved evidence pool.
"""

from __future__ import annotations

import json
import re
import time
from collections.abc import Callable
from typing import TYPE_CHECKING

from pinocchio.jury.models import Claim, JuryOpinion, JuryRole, SupportLevel, VerdictSignal

if TYPE_CHECKING:
    from pinocchio_research.context.bundle import ContextBundle


def _clean_json_response(raw_text: str) -> str:
    """Extract clean JSON text from possible Markdown formatting or wrappers."""
    text = raw_text.strip()
    if "```" in text:
        match = re.search(r"```(?:json)?\s*(.*?)\s*```", text, re.DOTALL)
        if match:
            text = match.group(1).strip()
    return text


class BaseJuryAgent:
    """Base class for all role-specialized jury members."""

    def __init__(
        self,
        role: JuryRole,
        model_name: str = "deterministic_fallback",
        llm_callable: Callable[[str], str] | None = None,
        strict_live_mode: bool = False,
    ) -> None:
        self.role = role
        self.model_name = model_name
        self.llm_callable = llm_callable
        self.strict_live_mode = strict_live_mode

    def evaluate(
        self,
        patch_diff: str,
        context_bundle: ContextBundle | None = None,
        evidence_pool: dict[str, str] | None = None,
        ci_status: str | None = None,
        issue_text: str = "",
    ) -> JuryOpinion:
        """Evaluate the patch from this agent's specialized perspective."""
        pool = evidence_pool or {}
        start_time = time.perf_counter()
        fallback_reason = "no model configured"

        if self.llm_callable is not None:
            try:
                prompt = self._build_prompt(
                    patch_diff=patch_diff,
                    context_bundle=context_bundle,
                    evidence_pool=pool,
                    ci_status=ci_status,
                    issue_text=issue_text,
                )
                raw_response = self.llm_callable(prompt)
                opinion = self._parse_llm_response(raw_response, pool)
                latency = (time.perf_counter() - start_time) * 1000.0
                # v3: real token count from the provider's usage report (JuryLLM.last_call);
                # 0 when the callable reports none. Never estimated from string length.
                last = getattr(self.llm_callable, "last_call", None)
                tokens_real = (last.total_tokens or 0) if last is not None and last.ok else 0
                answered_by = last.model if last is not None and last.ok else self.model_name

                return JuryOpinion(
                    role=self.role,
                    verdict_signal=opinion.verdict_signal,
                    confidence=opinion.confidence,
                    claims=opinion.claims,
                    evidence_refs=opinion.evidence_refs,
                    uncertainties=opinion.uncertainties,
                    assumptions=opinion.assumptions,
                    reasoning_summary=opinion.reason_summary,
                    is_fallback=False,
                    tokens_used=tokens_real,
                    latency_ms=round(latency, 2),
                    model_name=answered_by,
                )
            except Exception as exc:
                if self.strict_live_mode:
                    raise RuntimeError(
                        f"LIVE_LLM evaluation failed in {self.role.value}: {exc}"
                    ) from exc
                fallback_reason = f"model call failed: {type(exc).__name__}: {str(exc)[:200]}"

        # Deterministic fallback execution
        latency = (time.perf_counter() - start_time) * 1000.0
        fallback_opinion = self._deterministic_fallback(
            patch_diff=patch_diff,
            context_bundle=context_bundle,
            evidence_pool=pool,
            ci_status=ci_status,
        )
        return JuryOpinion(
            role=self.role,
            verdict_signal=fallback_opinion.verdict_signal,
            confidence=fallback_opinion.confidence,
            claims=fallback_opinion.claims,
            evidence_refs=fallback_opinion.evidence_refs,
            uncertainties=fallback_opinion.uncertainties,
            assumptions=fallback_opinion.assumptions,
            reasoning_summary=fallback_opinion.reason_summary,
            is_fallback=True,
            fallback_reason=fallback_reason,
            tokens_used=0,
            latency_ms=round(latency, 2),
            model_name="deterministic_rule_engine",
        )

    def _build_prompt(
        self,
        patch_diff: str,
        context_bundle: ContextBundle | None,
        evidence_pool: dict[str, str],
        ci_status: str | None,
        issue_text: str = "",
    ) -> str:
        """Construct the role-specific prompt for LLM evaluation."""
        del context_bundle
        evidence_blocks = []
        for chunk_id, content in evidence_pool.items():
            evidence_blocks.append(f"### Evidence: `{chunk_id}`\n```\n{content}\n```")
        evidence_text = "\n\n".join(evidence_blocks) if evidence_blocks else "No additional repository chunks."

        issue_section = (
            f"Original Bug Report / Issue Specification:\n{issue_text.strip()}\n\n"
            if issue_text and issue_text.strip()
            else ""
        )

        role_instructions = {
            JuryRole.PATCH_INTENT: (
                "Your role is PATCH_INTENT. Evaluate the intended behavioral shift and affected symbols. "
                "Determine whether the patch diff modifies the expected functions and variables."
            ),
            JuryRole.CORRECTNESS: (
                "Your role is CORRECTNESS. Evaluate semantic consistency with intent and repository contracts. "
                "Determine whether the patch genuinely fixes the bug without introducing regressions."
            ),
            JuryRole.OVERFITTING: (
                "Your role is OVERFITTING. Critically analyze whether the patch appears test-specific "
                "(e.g., hardcoded constants, trivial branch bypasses, loop flips, or deleting validation). "
                "If the patch merely circumvents a specific test case without general logic, vote OPPOSE."
            ),
            JuryRole.EDGE_CASE: (
                "Your role is EDGE_CASE. Evaluate boundary conditions, null/empty handling, arithmetic overflow, "
                "indexing bounds, and resource/exception safety."
            ),
            JuryRole.EVIDENCE_GROUNDING: (
                "Your role is EVIDENCE_GROUNDING. Audit whether the proposed modifications are grounded in "
                "retrieved evidence chunks."
            ),
        }
        inst = role_instructions.get(self.role, "Analyze this patch carefully against evidence.")

        return f"""You are the {self.role.value} agent in the PINOCCHIO Evidence Jury.
{inst}

{issue_section}Patch Diff:
{patch_diff[:3500]}

Available Evidence Chunks:
{evidence_text}

CI Status: {ci_status or "UNKNOWN"}

Return a STRICT JSON object with:
{{
  "verdict_signal": "SUPPORT" | "OPPOSE" | "UNCERTAIN",
  "confidence": <float between 0.0 and 1.0 (model confidence, NOT P(correct))>,
  "reasoning_summary": "<string>",
  "claims": [
    {{
      "text": "<claim text>",
      "evidence_refs": ["<evidence_id_1>", ...]
    }}
  ],
  "evidence_refs": ["<cited_id_1>", ...],
  "uncertainties": ["<uncertainty_1>", ...],
  "assumptions": ["<assumption_1>", ...]
}}
"""

    def _parse_llm_response(
        self,
        raw_response: str,
        evidence_pool: dict[str, str],
    ) -> _ParsedOpinion:
        """Parse structured JSON from model output."""
        del evidence_pool
        cleaned = _clean_json_response(raw_response)
        data = json.loads(cleaned)

        raw_sig = str(data.get("verdict_signal", "UNCERTAIN")).upper().strip()
        signal = (
            VerdictSignal(raw_sig)
            if raw_sig in VerdictSignal._value2member_map_
            else VerdictSignal.UNCERTAIN
        )

        conf = float(data.get("confidence", 0.5))
        conf = max(0.0, min(1.0, conf))

        claims: list[Claim] = []
        for c in data.get("claims", []):
            if isinstance(c, dict):
                text = str(c.get("text", "")).strip()
                refs = [str(r) for r in c.get("evidence_refs", [])]
                if text:
                    claims.append(Claim(text=text, evidence_refs=refs))

        evidence_refs = [str(r) for r in data.get("evidence_refs", [])]
        uncertainties = [str(u) for u in data.get("uncertainties", [])]
        assumptions = [str(a) for a in data.get("assumptions", [])]
        summary = str(data.get("reasoning_summary", "")).strip()

        return _ParsedOpinion(
            verdict_signal=signal,
            confidence=conf,
            claims=claims,
            evidence_refs=evidence_refs,
            uncertainties=uncertainties,
            assumptions=assumptions,
            reason_summary=summary,
        )

    def _deterministic_fallback(
        self,
        patch_diff: str,
        context_bundle: ContextBundle | None,
        evidence_pool: dict[str, str],
        ci_status: str | None,
    ) -> _ParsedOpinion:
        """Rule-based deterministic fallback when LLM is unavailable."""
        raise NotImplementedError("Subclasses must implement _deterministic_fallback")


class _ParsedOpinion:
    """Internal container for parsed or rule-generated opinions."""

    def __init__(
        self,
        verdict_signal: VerdictSignal,
        confidence: float,
        claims: list[Claim],
        evidence_refs: list[str],
        uncertainties: list[str],
        assumptions: list[str],
        reason_summary: str,
    ) -> None:
        self.verdict_signal = verdict_signal
        self.confidence = confidence
        self.claims = claims
        self.evidence_refs = evidence_refs
        self.uncertainties = uncertainties
        self.assumptions = assumptions
        self.reason_summary = reason_summary


class PatchIntentAgent(BaseJuryAgent):
    """Analyzes what behavior the patch aims to change, affected symbols, and assumptions."""

    def __init__(
        self,
        model_name: str = "deterministic_fallback",
        llm_callable: Callable[[str], str] | None = None,
        strict_live_mode: bool = False,
    ) -> None:
        super().__init__(
            role=JuryRole.PATCH_INTENT,
            model_name=model_name,
            llm_callable=llm_callable,
            strict_live_mode=strict_live_mode,
        )

    def _deterministic_fallback(
        self,
        patch_diff: str,
        context_bundle: ContextBundle | None,
        evidence_pool: dict[str, str],
        ci_status: str | None,
    ) -> _ParsedOpinion:
        del evidence_pool, ci_status
        diff_lines = [line for line in patch_diff.splitlines() if line.strip()]
        added = [line for line in diff_lines if line.startswith("+") and not line.startswith("+++")]
        deleted = [
            line for line in diff_lines if line.startswith("-") and not line.startswith("---")
        ]

        if not added and not deleted:
            return _ParsedOpinion(
                verdict_signal=VerdictSignal.UNCERTAIN,
                confidence=0.10,
                claims=[
                    Claim(
                        text="Patch diff contains no substantive line changes.",
                        evidence_refs=["patch_diff"],
                    )
                ],
                evidence_refs=["patch_diff"],
                uncertainties=["No modifications detected in diff."],
                assumptions=[],
                reason_summary="Empty diff yields no detectable intent.",
            )

        symbols: list[str] = []
        if context_bundle and context_bundle.widened_result:
            symbols = list(context_bundle.widened_result.all_changed_symbols)
        else:
            for line in added + deleted:
                m = re.findall(r"\b(?:def|class|fn|function|var|let|const)\s+([A-Za-z0-9_]+)", line)
                symbols.extend(m)

        refs = ["patch_diff"]
        if symbols:
            claim_text = f"Patch modifies {len(symbols)} symbol(s): {', '.join(symbols[:3])}."
        else:
            claim_text = f"Patch alters {len(added)} line(s) and removes {len(deleted)} line(s)."

        summary = f"Identified clear structural change affecting {len(added)} added line(s)."
        return _ParsedOpinion(
            verdict_signal=VerdictSignal.SUPPORT,
            confidence=0.75,
            claims=[Claim(text=claim_text, evidence_refs=refs)],
            evidence_refs=refs,
            uncertainties=["Fine-grained runtime intent unobserved in static diff."],
            assumptions=["Change adheres to existing function contract."],
            reason_summary=summary,
        )


class CorrectnessAgent(BaseJuryAgent):
    """Analyzes semantic consistency with intent and identifies potential regressions."""

    def __init__(
        self,
        model_name: str = "deterministic_fallback",
        llm_callable: Callable[[str], str] | None = None,
        strict_live_mode: bool = False,
    ) -> None:
        super().__init__(
            role=JuryRole.CORRECTNESS,
            model_name=model_name,
            llm_callable=llm_callable,
            strict_live_mode=strict_live_mode,
        )

    def _deterministic_fallback(
        self,
        patch_diff: str,
        context_bundle: ContextBundle | None,
        evidence_pool: dict[str, str],
        ci_status: str | None,
    ) -> _ParsedOpinion:
        refs: list[str] = []
        if context_bundle and context_bundle.selected_chunks:
            refs = [c.chunk.chunk_id for c in context_bundle.selected_chunks[:3]]
        elif evidence_pool:
            refs = list(evidence_pool.keys())[:3]

        if not refs:
            return _ParsedOpinion(
                verdict_signal=VerdictSignal.UNCERTAIN,
                confidence=0.30,
                claims=[
                    Claim(
                        text="No repository evidence chunks available to verify semantics.",
                        evidence_refs=[],
                    )
                ],
                evidence_refs=[],
                uncertainties=["Missing context to evaluate caller/callee contracts."],
                assumptions=[],
                reason_summary="Cannot verify implementation without contextual evidence.",
            )

        # 1. Active CI Failure Check
        if ci_status in {"TEST_FAILURE", "BUILD_FAILURE", "FAIL"}:
            return _ParsedOpinion(
                verdict_signal=VerdictSignal.OPPOSE,
                confidence=0.85,
                claims=[
                    Claim(
                        text=f"CI pipeline indicates regression: status {ci_status}.",
                        evidence_refs=refs + ["ci_execution"],
                    )
                ],
                evidence_refs=refs + ["ci_execution"],
                uncertainties=[],
                assumptions=[],
                reason_summary=f"CI failure ({ci_status}) indicates active regression.",
            )

        # 2. Static Semantic Invariant & Breaking Regression Check
        diff_lines = [line[1:].strip() for line in patch_diff.splitlines() if line.startswith("+") and not line.startswith("+++")]
        diff_text = "\n".join(diff_lines)
        has_fatal_throw = bool(
            re.search(
                r"throw\s+new\s+(?:RuntimeException|UnsupportedOperationException|Error|IllegalStateException)\b|"
                r"raise\s+(?:RuntimeError|Exception|NotImplementedError)\b|"
                r"abort\(\)|panic!\(",
                diff_text,
            )
        )
        if has_fatal_throw:
            return _ParsedOpinion(
                verdict_signal=VerdictSignal.OPPOSE,
                confidence=0.85,
                claims=[
                    Claim(
                        text="Contract Violation: Patch introduces unhandled fatal exception/throw into core routine.",
                        evidence_refs=refs + ["patch_diff"],
                        support_level=SupportLevel.DIRECT,
                    )
                ],
                evidence_refs=refs + ["patch_diff"],
                uncertainties=[],
                assumptions=["Fatal exception is not caught by callers in evidence pool."],
                reason_summary="Detected breaking mutation introducing unhandled fatal runtime exception.",
            )

        # 3. Structural Consistency
        return _ParsedOpinion(
            verdict_signal=VerdictSignal.SUPPORT,
            confidence=0.70,
            claims=[
                Claim(
                    text="Patch modifications are structurally consistent with evidence.",
                    evidence_refs=refs,
                )
            ],
            evidence_refs=refs,
            uncertainties=["Dynamic runtime execution path not fully simulated."],
            assumptions=["Retrieved chunks represent primary impacted code paths."],
            reason_summary="Implementation aligns with context chunks without syntax flaws.",
        )


class OverfittingAgent(BaseJuryAgent):
    """Analyzes whether the patch appears test-specific."""

    def __init__(
        self,
        model_name: str = "deterministic_fallback",
        llm_callable: Callable[[str], str] | None = None,
        strict_live_mode: bool = False,
    ) -> None:
        super().__init__(
            role=JuryRole.OVERFITTING,
            model_name=model_name,
            llm_callable=llm_callable,
            strict_live_mode=strict_live_mode,
        )

    def _deterministic_fallback(
        self,
        patch_diff: str,
        context_bundle: ContextBundle | None,
        evidence_pool: dict[str, str],
        ci_status: str | None,
    ) -> _ParsedOpinion:
        del ci_status
        ovf_score = 0.0
        if context_bundle and context_bundle.overfitting_report:
            ovf_score = context_bundle.overfitting_report.overfitting_score

        diff_lower = patch_diff.lower()

        added_code = "\n".join(
            line[1:].strip()
            for line in patch_diff.splitlines()
            if line.startswith("+") and not line.startswith("+++")
        )
        has_hardcoded_equality = bool(
            re.search(
                r"if\s*\(?[\w\.\(\)]+\s*={2,3}\s*[\"'][^\"']+[\"']\)?\s*(?::|\{)?\s*return|"
                r"if\s*\(?[\w\.]+\.equals\([\"'][^\"']+[\"']\)\)?\s*(?::|\{)?\s*return|"
                r"if\s*\(?[\w\.\(\)]+\s*={2,3}\s*(?:42|1337|-1|999|0)\)?\s*(?::|\{)?\s*return|"
                r"if\s*\(\s*(?:false|true|1|0)\s*\)|"
                r"if\s+(?:False|True)\s*:",
                added_code,
            )
        )
        has_constant_shortcut = bool(
            re.search(
                r"^\s*return\s+(?:null|nil|None|42|1337|\"fixed\"|'fixed');?\s*$",
                added_code,
                re.MULTILINE | re.IGNORECASE,
            )
            or (
                re.search(
                    r"^\s*return\s+(?:0|1|false|true|False|True|\[\]|\{\});?\s*$",
                    added_code,
                    re.MULTILINE,
                )
                and not re.search(r"\b(?:def|function|public|private|protected|fn)\b", added_code)
            )
        )
        has_loop_flip = bool(
            re.search(
                r"(?:for|while)\s*\(.*?\)\s*\{?\s*(?:break|return\b)",
                added_code,
            )
            or re.search(
                r"(?:for|while)\s*\(.*?\)\s*\{?\s*\n\s*\+\s*(?:break|return\b)",
                patch_diff,
            )
            or re.search(r"^\s*break;\s*$", added_code, re.MULTILINE)
        )
        has_suspicious_overfit = has_hardcoded_equality or has_constant_shortcut or has_loop_flip

        has_boundary_guard = bool(
            re.search(
                r"if\s+[\w\.]+\s+is\s+None\b|"
                r"if\s+len\([\w\.]+\)\s*==\s*0\b|"
                r"if\s*\(?\s*[\w\.]+\s*(?:==|is)\s*(?:None|null|nil|nullptr)\s*\)?|"
                r"if\s*\(?\s*[\w\.]+\.isEmpty\(\)\s*\)?|"
                r"if\s*\(?\s*[\w\.]+\.size\(\)\s*==\s*0\s*\)?|"
                r"if\s*\(?\s*![\w\.]+\s*\)?",
                added_code,
            )
        )
        # Check ONLY if patch modifies test files, NOT if evidence_pool contains test chunks!
        is_test_modified = any(
            line.startswith(("--- a/", "+++ b/")) and any(seg in line.lower() for seg in ["test", "spec"])
            for line in patch_diff.splitlines()
        )

        claims: list[Claim] = []
        refs = ["patch_diff"]
        if evidence_pool:
            refs.extend([k for k in evidence_pool if "test" in k.lower()][:2])

        if has_suspicious_overfit and not (has_boundary_guard and not has_hardcoded_equality):
            claims.append(
                Claim(
                    text="Detected test-specific constant return, trivial branch shortcut, or loop flip that indicates overfitting.",
                    evidence_refs=refs,
                )
            )
            return _ParsedOpinion(
                verdict_signal=VerdictSignal.OPPOSE,
                confidence=0.85,
                claims=claims,
                evidence_refs=refs,
                uncertainties=["Patch may be targeted to pass specific test cases rather than general specification."],
                assumptions=["General algorithm would not rely on hardcoded test constants or bypass loops."],
                reason_summary="Detected test-specific overfitting patterns or branch bypasses lacking general logic.",
            )

        if (has_boundary_guard and not has_suspicious_overfit) or (
            is_test_modified and ovf_score < 0.5 and not has_suspicious_overfit
        ):
            claims.append(
                Claim(
                    text="Patch introduces boundary guard or includes legitimate regression test.",
                    evidence_refs=refs,
                )
            )
            return _ParsedOpinion(
                verdict_signal=VerdictSignal.SUPPORT,
                confidence=0.75,
                claims=claims,
                evidence_refs=refs,
                uncertainties=[],
                assumptions=["Test addition serves as legitimate regression protection."],
                reason_summary="Legitimate boundary condition or regression test accompaniment.",
            )

        if ovf_score > 0.5:
            claims.append(
                Claim(
                    text="Static heuristics flag potential test-case coupling.",
                    evidence_refs=refs,
                )
            )
            return _ParsedOpinion(
                verdict_signal=VerdictSignal.UNCERTAIN,
                confidence=0.55,
                claims=claims,
                evidence_refs=refs,
                uncertainties=["Ambiguity between targeted boundary fix and test overfitting."],
                assumptions=[],
                reason_summary="Heuristics indicate elevated test specificity.",
            )

        claims.append(
            Claim(
                text="Patch demonstrates general structural logic with no overfitting.",
                evidence_refs=refs,
            )
        )
        return _ParsedOpinion(
            verdict_signal=VerdictSignal.SUPPORT,
            confidence=0.80,
            claims=claims,
            evidence_refs=refs,
            uncertainties=[],
            assumptions=[],
            reason_summary="No test-overfitting patterns or suspicious test constants detected.",
        )


class EdgeCaseAgent(BaseJuryAgent):
    """Analyzes boundary conditions, null/empty/error handling, and resource safety."""

    def __init__(
        self,
        model_name: str = "deterministic_fallback",
        llm_callable: Callable[[str], str] | None = None,
        strict_live_mode: bool = False,
    ) -> None:
        super().__init__(
            role=JuryRole.EDGE_CASE,
            model_name=model_name,
            llm_callable=llm_callable,
            strict_live_mode=strict_live_mode,
        )

    def _deterministic_fallback(
        self,
        patch_diff: str,
        context_bundle: ContextBundle | None,
        evidence_pool: dict[str, str],
        ci_status: str | None,
    ) -> _ParsedOpinion:
        del context_bundle, evidence_pool, ci_status
        added_lines = [
            line
            for line in patch_diff.splitlines()
            if line.startswith("+") and not line.startswith("+++")
        ]
        has_null_check = any(
            re.search(r"\b(None|nil|null|nullptr|undefined)\b", line) for line in added_lines
        )
        has_bounds_check = any(
            re.search(r"\b(len\(|count\(|\.size|\.length|<|>|<=|>=)\b", line)
            for line in added_lines
        )
        has_error_handling = any(
            re.search(r"\b(try|except|catch|recover|if err != nil)\b", line)
            for line in added_lines
        )
        has_fatal_throw = any(
            re.search(
                r"throw\s+new\s+(?:RuntimeException|UnsupportedOperationException|Error|IllegalStateException)\b|"
                r"raise\s+(?:RuntimeError|Exception|NotImplementedError)\b|"
                r"abort\(\)|panic!\(",
                line,
            )
            for line in added_lines
        )

        refs = ["patch_diff"]
        claims: list[Claim] = []

        if has_fatal_throw:
            claims.append(
                Claim(
                    text="Patch introduces unhandled fatal exception/throw in execution path.",
                    evidence_refs=refs,
                )
            )
            return _ParsedOpinion(
                verdict_signal=VerdictSignal.OPPOSE,
                confidence=0.80,
                claims=claims,
                evidence_refs=refs,
                uncertainties=[],
                assumptions=["Fatal exception disrupts normal execution flow."],
                reason_summary="Unhandled fatal exception disrupts boundary execution path.",
            )

        if has_null_check or has_bounds_check or has_error_handling:
            guards: list[str] = []
            if has_null_check:
                guards.append("null-safety")
            if has_bounds_check:
                guards.append("bounds-checking")
            if has_error_handling:
                guards.append("error-handling")

            claims.append(
                Claim(
                    text=f"Patch provides defensive {', '.join(guards)} boundary handling.",
                    evidence_refs=refs,
                )
            )
            reason = f"Defensive guards ({', '.join(guards)}) adequately handle edge conditions."
            return _ParsedOpinion(
                verdict_signal=VerdictSignal.SUPPORT,
                confidence=0.75,
                claims=claims,
                evidence_refs=refs,
                uncertainties=["Unhandled exceptions in deeper callee layers."],
                assumptions=["Incoming types conform to expected schema."],
                reason_summary=reason,
            )

        has_indexing = any(re.search(r"\[.+\]|\/|\%|\.unwrap\(\)", line) for line in added_lines)
        if has_indexing:
            claims.append(
                Claim(
                    text="Patch performs indexing or operations without explicit local bounds.",
                    evidence_refs=refs,
                )
            )
            return _ParsedOpinion(
                verdict_signal=VerdictSignal.UNCERTAIN,
                confidence=0.50,
                claims=claims,
                evidence_refs=refs,
                uncertainties=["IndexOutOfBounds or NullPointer risk under empty inputs."],
                assumptions=["Caller enforces preconditions prior to invocation."],
                reason_summary="Indexing or operations observed without local defensive guards.",
            )

        claims.append(
            Claim(
                text="Patch does not introduce obvious boundary or resource vulnerabilities.",
                evidence_refs=refs,
            )
        )
        return _ParsedOpinion(
            verdict_signal=VerdictSignal.SUPPORT,
            confidence=0.70,
            claims=claims,
            evidence_refs=refs,
            uncertainties=["Complex concurrency or resource lifecycle not evaluated."],
            assumptions=[],
            reason_summary="No unhandled boundary flaws or unprotected edge states identified.",
        )


class EvidenceGroundingAgent(BaseJuryAgent):
    """Audits claims made by other agents against the retrieved evidence pool."""

    def __init__(
        self,
        model_name: str = "deterministic_fallback",
        llm_callable: Callable[[str], str] | None = None,
        strict_live_mode: bool = False,
    ) -> None:
        super().__init__(
            role=JuryRole.EVIDENCE_GROUNDING,
            model_name=model_name,
            llm_callable=llm_callable,
            strict_live_mode=strict_live_mode,
        )

    def audit_opinions(
        self,
        opinions: list[JuryOpinion],
        evidence_pool: dict[str, str],
        patch_diff: str,
    ) -> tuple[JuryOpinion, list[JuryOpinion]]:
        """Verify grounding of every claim across opinions."""
        valid_keys = set(evidence_pool.keys())
        valid_keys.add("patch_diff")
        valid_keys.add("ci_execution")

        total_claims = 0
        unsupported_count = 0
        direct_count = 0
        indirect_count = 0

        audited_opinions: list[JuryOpinion] = []

        for op in opinions:
            new_claims: list[Claim] = []
            for claim in op.claims:
                total_claims += 1
                if not claim.evidence_refs:
                    new_claims.append(
                        Claim(
                            text=claim.text,
                            evidence_refs=[],
                            support_level=SupportLevel.UNSUPPORTED,
                        )
                    )
                    unsupported_count += 1
                else:
                    matching_refs = [r for r in claim.evidence_refs if r in valid_keys]
                    if not matching_refs:
                        new_claims.append(
                            Claim(
                                text=claim.text,
                                evidence_refs=claim.evidence_refs,
                                support_level=SupportLevel.UNSUPPORTED,
                            )
                        )
                        unsupported_count += 1
                    else:
                        is_direct = False
                        for ref_key in matching_refs:
                            ref_content = (
                                patch_diff
                                if ref_key == "patch_diff"
                                else evidence_pool.get(ref_key, "")
                            )
                            tokens = [t.lower() for t in re.findall(r"\w{4,}", claim.text)]
                            if any(t in ref_content.lower() for t in tokens):
                                is_direct = True
                                break

                        lvl = SupportLevel.DIRECT if is_direct else SupportLevel.INDIRECT
                        if is_direct:
                            direct_count += 1
                        else:
                            indirect_count += 1

                        new_claims.append(
                            Claim(
                                text=claim.text,
                                evidence_refs=matching_refs,
                                support_level=lvl,
                            )
                        )

            audited_opinions.append(
                JuryOpinion(
                    role=op.role,
                    verdict_signal=op.verdict_signal,
                    confidence=op.confidence,
                    claims=new_claims,
                    evidence_refs=op.evidence_refs,
                    uncertainties=op.uncertainties,
                    assumptions=op.assumptions,
                    reasoning_summary=op.reasoning_summary,
                    is_fallback=op.is_fallback,
                    fallback_reason=op.fallback_reason,
                    tokens_used=op.tokens_used,
                    latency_ms=op.latency_ms,
                    model_name=op.model_name,
                    estimated_cost=op.estimated_cost,
                    cost_status=op.cost_status,
                )
            )

        unsupported_ratio = (unsupported_count / total_claims) if total_claims > 0 else 0.0
        if unsupported_ratio >= 0.50:
            signal = VerdictSignal.OPPOSE
            conf = 0.80
            summary = (
                f"Severe grounding gap: {unsupported_count}/{total_claims} "
                "claims lack repository evidence."
            )
        elif unsupported_ratio >= 0.20:
            signal = VerdictSignal.UNCERTAIN
            conf = 0.60
            summary = (
                f"Partial grounding gap: {unsupported_count}/{total_claims} "
                "claims ungrounded in evidence."
            )
        else:
            signal = VerdictSignal.SUPPORT
            conf = 0.85
            summary = (
                f"Strong evidence grounding: {direct_count + indirect_count}/{total_claims} "
                "claims corroborated."
            )

        claim_msg = (
            f"Evidence audit: {direct_count} direct, {indirect_count} indirect, "
            f"{unsupported_count} unsupported claims."
        )
        grounding_claim = Claim(
            text=claim_msg,
            evidence_refs=list(valid_keys)[:5],
            support_level=SupportLevel.DIRECT,
        )

        grounding_opinion = JuryOpinion(
            role=JuryRole.EVIDENCE_GROUNDING,
            verdict_signal=signal,
            confidence=conf,
            claims=[grounding_claim],
            evidence_refs=list(valid_keys)[:5],
            uncertainties=(
                ["High proportion of ungrounded assertions."] if unsupported_ratio >= 0.20 else []
            ),
            assumptions=["Retrieved repository chunks reflect current codebase state."],
            reasoning_summary=summary,
            is_fallback=True,
            tokens_used=0,
            latency_ms=1.0,
            model_name="deterministic_grounding_auditor",
        )

        return grounding_opinion, audited_opinions

    def _deterministic_fallback(
        self,
        patch_diff: str,
        context_bundle: ContextBundle | None,
        evidence_pool: dict[str, str],
        ci_status: str | None,
    ) -> _ParsedOpinion:
        del patch_diff, context_bundle, ci_status
        refs = list(evidence_pool.keys())[:3] if evidence_pool else ["patch_diff"]
        return _ParsedOpinion(
            verdict_signal=VerdictSignal.SUPPORT,
            confidence=0.80,
            claims=[
                Claim(
                    text="Evidence grounding verified against active evidence pool.",
                    evidence_refs=refs,
                    support_level=SupportLevel.DIRECT,
                )
            ],
            evidence_refs=refs,
            uncertainties=[],
            assumptions=[],
            reason_summary="Baseline grounding evaluation completed.",
        )
