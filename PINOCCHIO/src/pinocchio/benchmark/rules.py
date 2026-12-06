"""Decision rules for patch-only runs - FROZEN on 5 Dec 2026, before any test patch was judged.

Owner: Anurag (`benchmark/`).

Why these exist: in patch-only runs the jury's 5th juror (EVIDENCE_GROUNDING) is
rule-based and, with no repository evidence to check, ALWAYS answers OPPOSE 0.8.
The pipeline's support share counts it, so the share can never pass 0.8 and a
patch on which every model juror is UNCERTAIN gets 0.0 and is REJECTED. On the
d2 apr-only dev run that gave 17/20 REJECT and an 8/9 false-reject rate - the
fixed juror, not judgement. Both rules below use the MODEL jurors only.

Each rule reads fields every result line already stores (opinions, model_score),
so they are applied when a run is scored, and the same stored run can be scored
by all of them. Nothing here was tuned: the cut-off is 0 (the sign of the score).

    rule A (MAIN)       model jurors all UNCERTAIN -> ABSTAIN ("does not know";
                        the system escalates). Otherwise score > 0 -> ACCEPT,
                        score < 0 -> REJECT, exactly 0 (support and oppose cancel)
                        -> ABSTAIN.
    rule B (SECONDARY)  score > 0 -> ACCEPT, otherwise REJECT. Treats a model that
                        cannot tell as evidence against the patch. Reported beside A
                        because it was noticed on dev (7 of 9 all-UNCERTAIN patches
                        were overfitting, n=20) - too small to be the main claim.
    pipeline            the stored verdict (support share, 0.40/0.70) - kept so the
                        web pipeline's own behaviour stays on record.

A line with no model opinion at all (should not happen: strict live mode records
an error instead) is ABSTAIN under both rules.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

RULES_VERSION = "rules-v1-2026-12-05"
MAIN_RULE = "A"


def _model_opinions(record: dict[str, Any]) -> list[dict[str, Any]]:
    return [o for o in record.get("opinions", []) if o.get("from_model")]


def rule_a(record: dict[str, Any]) -> str:
    ops = _model_opinions(record)
    score = record.get("model_score")
    if not ops or score is None or all(o.get("signal") == "UNCERTAIN" for o in ops):
        return "ABSTAIN"
    if score > 0:
        return "ACCEPT"
    if score < 0:
        return "REJECT"
    return "ABSTAIN"


def rule_b(record: dict[str, Any]) -> str:
    score = record.get("model_score")
    if not _model_opinions(record) or score is None:
        return "ABSTAIN"
    return "ACCEPT" if score > 0 else "REJECT"


def pipeline(record: dict[str, Any]) -> str:
    return record["verdict"]


RULES: dict[str, tuple[str, Callable[[dict[str, Any]], str]]] = {
    "A": ("Rule A (main): model jurors only, all-UNCERTAIN -> ABSTAIN", rule_a),
    "B": ("Rule B (secondary): model jurors only, not positive -> REJECT", rule_b),
    "pipeline": ("Web pipeline: support share incl. rule-based juror, 0.40/0.70", pipeline),
}


def all_model_uncertain(record: dict[str, Any]) -> bool:
    ops = _model_opinions(record)
    return bool(ops) and all(o.get("signal") == "UNCERTAIN" for o in ops)
