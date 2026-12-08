"""Run the model jury on labelled patches, one JSON line per patch, resumable.

Owner: Anurag (`benchmark/`).

What is measured: the SAME jury + decision rule the web pipeline uses (Stage 6
jury, Stage 7 thresholds 0.40 / 0.70 on the support share), applied to the
normalised patch text alone. This dataset has no bug reports and no repository
source, so the jury sees no issue text and no extra evidence, and CI is UNKNOWN.
That is a test of patch judgement, NOT of the token-budget optimizer: with no
repository there is nothing for the optimizer to choose from.

Honesty rules built in:
* The jury runs with strict_live_mode=True: if the model fails, the patch is
  recorded as an ERROR - never silently judged by the rule-based fallback.
* Every line carries the model actually used, its token counts and seconds, as
  the server reported them.
* Lines are appended and flushed one by one; a crash or Ctrl+C loses at most the
  patch in progress, and the next run skips patches already done.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from pinocchio_research.benchmark.dataset import LabelledPatch
from pinocchio.core.calibration_models import CalibratedPrediction, CalibrationMethod
from pinocchio.core.decision.models import DecisionThresholds
from pinocchio.core.decision.policy import DecisionPolicy
from pinocchio.jury.engine import EvidenceJuryEngine
from pinocchio.jury.models import VerdictSignal
from pinocchio.jury.llm.jury_adapter import JuryLLM

TAU_LOW, TAU_HIGH = 0.40, 0.70
"""The web pipeline's Stage 7 thresholds - kept identical so results describe the real system."""

PROMPT_VERSION = "patch-only-v2"
DATA_VERSION = "d2"  # d2 = Defects4J developer diffs flipped to buggy->fixed (5 Dec 2026)
"""Recorded with every run. Change it whenever PATCH_ONLY_SYSTEM changes: results made
with different instructions must never be pooled."""

PATCH_ONLY_SYSTEM = (
    "You are an expert Java code reviewer serving on a jury that judges patches produced by "
    "automated program repair. Every patch you see already passes the project's existing test "
    "suite. Some genuinely fix the underlying bug in a general way; others are OVERFITTED: they "
    "make the tests pass without a correct general fix - for example by hard-coding values the "
    "tests check, deleting or weakening checks and conditions, swallowing errors, or changing "
    "behaviour only for the inputs the tests use. You are shown ONLY the code change: no bug "
    "report, no surrounding repository and no test results are available. Judge from the change "
    "itself and give your honest best judgement: SUPPORT if it looks like a correct, general fix; "
    "OPPOSE if it looks overfitted or wrong. Use UNCERTAIN only when the evidence is genuinely "
    "balanced - not merely because context is missing. Your confidence must reflect how sure you are."
)
"""v1 (4-5 Dec 2026) used the pipeline's general jury instructions, which say to answer
UNCERTAIN when evidence is thin. With patch text only, Qwen3-14B then answered
"UNCERTAIN 0.5" for every role on 3 of 5 patches - no signal. v2 states the actual task.
Designed on the 5-patch smoke run and checked on a DEV sample disjoint from the test
sample (run_patch_eval.py --dev-pairs) before any test patch is judged with it."""


def done_ids(results: Path) -> set[str]:
    if not results.is_file():
        return set()
    ids: set[str] = set()
    for line in results.read_text(encoding="utf-8").splitlines():
        try:
            rec = json.loads(line)
        except ValueError:
            continue  # a half-written last line from a crash: that patch is simply redone
        # Only finished judgements count as done. A patch that ERRORED (model down,
        # context overflow) is tried again on the next run; the old error line stays
        # in the file as a record, and scoring keeps the LAST line for each patch.
        if rec.get("status") == "ok" and "patch_id" in rec:
            ids.add(rec["patch_id"])
    return ids


def latest_per_patch(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """One record per patch - the last one written (a retry replaces an earlier error)."""
    last: dict[str, dict[str, Any]] = {}
    for r in records:
        last[r["patch_id"]] = r
    return list(last.values())


def judge_one(patch: LabelledPatch, llm: JuryLLM) -> dict[str, Any]:
    before = len(llm.calls)
    started = time.perf_counter()
    record: dict[str, Any] = {
        "patch_id": patch.patch_id,
        "label": patch.label,
        "benchmark": patch.benchmark,
        "cell": patch.cell,
        "patch_sha256": patch.sha256,
    }
    engine = EvidenceJuryEngine(
        llm_callable=llm,
        provider=llm.provider,
        requested_model=llm.name,
        actual_model=llm.name,
        strict_live_mode=True,
    )
    try:
        report = engine.evaluate_patch(patch_diff=patch.text, evidence_pool={}, ci_status="UNKNOWN", issue_text="")
    except Exception as exc:  # recorded, not hidden; the run continues
        record.update(status="error", error=f"{type(exc).__name__}: {exc}"[:500])
    else:
        opinions = report.opinions
        support = sum(1 for o in opinions if o.verdict_signal == VerdictSignal.SUPPORT)
        share = support / max(1, len(opinions))
        signed = [
            (o.confidence if o.verdict_signal == VerdictSignal.SUPPORT else -o.confidence if o.verdict_signal == VerdictSignal.OPPOSE else 0.0)
            for o in opinions
            if not o.is_fallback
        ]
        decision = DecisionPolicy(thresholds=DecisionThresholds(tau_low=TAU_LOW, tau_high=TAU_HIGH)).decide(
            calibrated_prediction=CalibratedPrediction(
                uncalibrated_soft_score=share, p_correct=share, calibration_method=CalibrationMethod.UNCALIBRATED
            ),
            fused_report=None,
        )
        record.update(
            status="ok",
            verdict=decision.verdict.value,
            support_share=round(share, 4),
            model_score=round(sum(signed) / len(signed), 4) if signed else None,
            opinions=[
                {
                    "role": o.role.value,
                    "signal": o.verdict_signal.value,
                    "confidence": o.confidence,
                    "from_model": not o.is_fallback,
                    "summary": (o.reasoning_summary or "")[:300],
                }
                for o in opinions
            ],
        )
    calls = [c.as_dict() for c in llm.calls[before:]]
    record.update(
        seconds=round(time.perf_counter() - started, 2),
        model_calls=calls,
        models_used=sorted({c["model"] for c in calls if c["ok"]}),
        total_tokens=sum(c["total_tokens"] or 0 for c in calls if c["ok"]),
        thinking_tokens=sum(c["thinking_tokens"] or 0 for c in calls if c["ok"]),
    )
    return record


def run(
    sample: list[LabelledPatch],
    llm: JuryLLM,
    results: Path,
    *,
    limit: int | None = None,
    max_minutes: float | None = None,
    on_result: Callable[[int, int, dict[str, Any]], None] | None = None,
) -> int:
    """Judge patches not yet in `results`. Returns how many were judged this run."""
    results.parent.mkdir(parents=True, exist_ok=True)
    skip = done_ids(results)
    todo = [p for p in sample if p.patch_id not in skip]
    if limit is not None:
        todo = todo[:limit]
    deadline = None if max_minutes is None else time.monotonic() + max_minutes * 60
    judged = 0
    with results.open("a", encoding="utf-8") as out:
        for patch in todo:
            if deadline is not None and time.monotonic() > deadline:
                break
            record = judge_one(patch, llm)
            out.write(json.dumps(record) + "\n")
            out.flush()
            judged += 1
            if on_result is not None:
                on_result(judged, len(todo), record)
    return judged
