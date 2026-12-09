"""Patch check: do the reviewers' claims name code that is really in what they read?

When the jury reads the patch alone (the v4 default), the old grounding audit has no evidence
to check claims against, so it marks every claim "unsupported" and its stored vote is OPPOSE on
almost every run. That vote is kept unchanged: only the old v3 "support share" rule counts it,
and that rule's published number was measured with it. This check is shown instead, and it is
never counted in any verdict.

For each claim it looks for names that look like code and asks whether they appear in the
patch or the issue text (the two things the reviewers read):

    claim: "The fix calls writeStaticField instead of writeField(field, null, ...)"
    names: writeStaticField, writeField      -> both in the patch -> "found"
    claim: "Validate.isTrue rejects instance fields"   (Validate.isTrue not in the patch)
                                                  -> "not found: Validate.isTrue"
    claim: "The change is small and focused"      -> no code names -> "general"

A claim naming code the reviewers never saw is a warning sign (the model may be guessing).
"""

from __future__ import annotations

import re
from typing import Any, Iterable

IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*")
MAX_ITEMS = 20


def code_names(text: str) -> list[str]:
    """Names in a sentence that look like code, in order, without repeats.

    Counted as code: anything in `backticks`; dotted names (Validate.notNull); names with an
    underscore (max_tokens); camelCase (writeField); names with two or more capitals
    (FieldUtils, NullPointerException); a name directly followed by "(" (getField(...)).
    Plain words ("field", "null", "The") are not, and neither are all-caps abbreviations
    ("NPE", "CI") unless they are in backticks or have an underscore (MAX_TOKENS).
    """
    found: list[str] = []

    def add(name: str) -> None:
        name = name.strip(".")
        if len(name) >= 3 and name not in found:
            found.append(name)

    for span in re.findall(r"`([^`]+)`", text):
        for m in IDENT.finditer(span):
            add(m.group(0))
    plain = re.sub(r"`[^`]+`", " ", text)
    for m in IDENT.finditer(plain):
        name = m.group(0)
        follows_paren = plain[m.end():m.end() + 1] == "("
        if name.isupper() and "_" not in name and "." not in name and not follows_paren:
            continue  # all-caps abbreviation (NPE, API, CI, JSON), not a code name (found 9 Dec 2026)
        if ("." in name or "_" in name or re.search(r"[a-z][A-Z]", name)
                or sum(ch.isupper() for ch in name) >= 2 or follows_paren):
            add(name)
    return found


def _present(name: str, source: str) -> bool:
    if name in source:
        return True
    # "Validate.notNull" counts if its last part appears ("notNull"), as models often add the class
    return "." in name and name.rsplit(".", 1)[1] in source


def check_claims(opinions: Iterable[Any], patch_diff: str, issue_text: str = "") -> dict[str, Any]:
    """Check every claim of the model reviewers (rule-based opinions are skipped)."""
    source = f"{patch_diff}\n{issue_text}"
    items: list[dict[str, Any]] = []
    counts = {"found": 0, "not_found": 0, "general": 0}
    for op in opinions:
        if getattr(op, "is_fallback", False):
            continue
        role = getattr(op.role, "value", str(op.role))
        for claim in op.claims:
            text = getattr(claim, "text", str(claim))
            names = code_names(text)
            missing = [n for n in names if not _present(n, source)]
            status = "general" if not names else "not_found" if missing else "found"
            counts[status] += 1
            items.append({"role": role, "text": text[:300], "status": status, "missing": missing[:5]})
    items.sort(key=lambda x: {"not_found": 0, "found": 1, "general": 2}[x["status"]])
    return {"claims": len(items), **counts, "items": items[:MAX_ITEMS]}
