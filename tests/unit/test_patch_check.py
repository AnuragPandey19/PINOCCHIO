"""Patch check: claims are compared with what the reviewers read; it never decides a verdict."""

from __future__ import annotations

from types import SimpleNamespace

from pinocchio.jury.patch_check import MAX_ITEMS, check_claims, code_names

PATCH = """--- a/FieldUtils.java
+++ b/FieldUtils.java
@@ -706,5 +706,7 @@
-        writeField(field, (Object) null, value, false);
+        writeStaticField(field, value, false);
"""


def _op(role: str, *claims: str, fallback: bool = False) -> SimpleNamespace:
    return SimpleNamespace(role=SimpleNamespace(value=role), is_fallback=fallback,
                           claims=[SimpleNamespace(text=c) for c in claims])


def test_code_names() -> None:
    assert code_names("calls writeStaticField instead of writeField(field, null)") == ["writeStaticField", "writeField"]
    assert code_names("Validate.isTrue rejects it") == ["Validate.isTrue"]
    assert code_names("throws IllegalArgumentException for `forceAccess`") == ["forceAccess", "IllegalArgumentException"]
    assert code_names("The change is small and handles null fields.") == []
    # abbreviations are not code names (a reviewer wrote "NPE" for NullPointerException)
    assert code_names("Prevents the NPE reported in CI.") == []
    assert code_names("Uses MAX_TOKENS and `NPE`") == ["NPE", "MAX_TOKENS"]


def test_each_claim_gets_a_status() -> None:
    result = check_claims([_op("CORRECTNESS",
                               "It now calls writeStaticField.",
                               "Validate.isTrue guards the field.",
                               "The fix is minimal.")], PATCH)
    assert (result["claims"], result["found"], result["not_found"], result["general"]) == (3, 1, 1, 1)
    first = result["items"][0]  # problems first
    assert first["status"] == "not_found" and first["missing"] == ["Validate.isTrue"]


def test_issue_text_counts_as_read() -> None:
    result = check_claims([_op("PATCH_INTENT", "Avoids the NullPointerException.")], PATCH,
                          issue_text="writeDeclaredStaticField throws NullPointerException")
    assert result["found"] == 1 and result["not_found"] == 0


def test_class_prefix_added_by_the_model_is_tolerated() -> None:
    result = check_claims([_op("EDGE_CASE", "FieldUtils.writeStaticField is used.")], PATCH)
    assert result["found"] == 1


def test_rule_based_opinions_are_skipped() -> None:
    result = check_claims([_op("EVIDENCE_GROUNDING", "Validate.isTrue", fallback=True)], PATCH)
    assert result["claims"] == 0


def test_list_is_capped() -> None:
    result = check_claims([_op("CORRECTNESS", *["calls fooBar%d" % i for i in range(40)])], PATCH)
    assert result["claims"] == 40 and result["not_found"] == 40 and len(result["items"]) == MAX_ITEMS
