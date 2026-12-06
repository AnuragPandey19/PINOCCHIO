"""Scoring a run - every number with its denominator and a 95% interval.

Owner: Anurag (`benchmark/`).

"Positive" here means the system ACCEPTS a patch as correct, because the error
that matters most is accepting an overfitting patch (a false accept).

    coverage        decided (ACCEPT or REJECT) / judged without error
    selective acc.  correct decisions / decided
    false-accept    overfitting patches ACCEPTED / overfitting patches decided
    false-reject    correct patches REJECTED / correct patches decided
    AUC             how well the model's score ranks correct above overfitting
                    (0.5 = chance), on all judged patches - needs no threshold
Errors are reported separately and never counted as either answer.
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Callable
from typing import Any


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float] | None:
    if n == 0:
        return None
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return (round(c - h, 4), round(c + h, 4))


def auc(scores: list[float], labels: list[int]) -> float | None:
    pos = [s for s, y in zip(scores, labels) if y == 1]
    neg = [s for s, y in zip(scores, labels) if y == 0]
    if not pos or not neg:
        return None
    wins = sum(1.0 if p > q else 0.5 if p == q else 0.0 for p in pos for q in neg)
    return round(wins / (len(pos) * len(neg)), 4)


def rate(k: int, n: int) -> dict[str, Any]:
    return {"k": k, "n": n, "value": round(k / n, 4) if n else None, "ci95": wilson(k, n)}


def summarise(records: list[dict[str, Any]], decide: Callable[[dict[str, Any]], str] | None = None) -> dict[str, Any]:
    """decide(record) -> ACCEPT/REJECT/ABSTAIN; default is the stored pipeline verdict."""
    ok = [dict(r, verdict=decide(r)) if decide else r for r in records if r.get("status") == "ok"]
    errors = [r for r in records if r.get("status") != "ok"]
    decided = [r for r in ok if r["verdict"] in ("ACCEPT", "REJECT")]
    right = [r for r in decided if (r["verdict"] == "ACCEPT") == (r["label"] == "correct")]
    over_dec = [r for r in decided if r["label"] == "overfitting"]
    corr_dec = [r for r in decided if r["label"] == "correct"]
    scored = [r for r in ok if r.get("model_score") is not None]
    secs = sorted(r["seconds"] for r in ok)
    return {
        "judged": len(records),
        "ok": len(ok),
        "errors": len(errors),
        "error_kinds": dict(Counter((r.get("error") or "")[:60] for r in errors)),
        "labels": dict(Counter(r["label"] for r in ok)),
        "verdicts": dict(Counter(r["verdict"] for r in ok)),
        "coverage": rate(len(decided), len(ok)),
        "selective_accuracy": rate(len(right), len(decided)),
        "false_accept_rate": rate(sum(1 for r in over_dec if r["verdict"] == "ACCEPT"), len(over_dec)),
        "false_reject_rate": rate(sum(1 for r in corr_dec if r["verdict"] == "REJECT"), len(corr_dec)),
        "auc_model_score": auc([r["model_score"] for r in scored], [1 if r["label"] == "correct" else 0 for r in scored]),
        "auc_support_share": auc([r["support_share"] for r in ok], [1 if r["label"] == "correct" else 0 for r in ok]),
        "median_seconds": secs[len(secs) // 2] if secs else None,
        "total_tokens": sum(r.get("total_tokens", 0) for r in records),
        "thinking_tokens": sum(r.get("thinking_tokens", 0) for r in records),
        "models_used": sorted({m for r in records for m in r.get("models_used", [])}),
    }
