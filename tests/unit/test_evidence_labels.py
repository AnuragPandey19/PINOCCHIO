"""v4: which evidence is the change and which is its test, decided from the diff's line numbers.

The mini repository below copies the trap from apache/commons-lang PR #1919, where v3 protected
three wrong chunks: the first function of the file, a function whose name contains the letters
"test" (wri-TE-ST-atic_field), and the first function of the test file.
"""

from __future__ import annotations

from pinocchio.ingest.github.diffparse import parse_unified_diff
from pinocchio.retrieve import labels
from pinocchio.retrieve.evidence import TokenOptimizerPipelineConnector

FIELD_UTILS = """def get_all_fields(cls):
    return list(cls.fields)


def write_static_field(cls, name, value):
    setattr(cls, name, value)


def write_declared_static_field(cls, name, value):
    field = cls.fields[name]
    setattr(cls, name, value)
"""

FIELD_UTILS_TEST = """def call_remove_final_modifier_check():
    assert True


def test_write_declared_static_field():
    assert True


def test_get_all_fields():
    assert True
"""

# The PR changes the body of write_declared_static_field (line 10 of field_utils.py).
DIFF = """diff --git a/pkg/field_utils.py b/pkg/field_utils.py
--- a/pkg/field_utils.py
+++ b/pkg/field_utils.py
@@ -8,4 +8,6 @@ def write_static_field(cls, name, value):
 
 def write_declared_static_field(cls, name, value):
     field = cls.fields[name]
+    if not field.is_static:
+        raise ValueError(name)
     setattr(cls, name, value)
"""


def _labels(repo: dict[str, str], diff: str) -> dict[str, tuple[str, bool]]:
    chunks = TokenOptimizerPipelineConnector().extract_evidence_chunks(repo_files=repo, patch_diff=diff)
    return {c.symbol_name if c.symbol_name != "changed_region" else c.chunk_id: (c.category, c.is_protected) for c in chunks}


# --------------------------------------------------------------------------- the PR #1919 trap
def test_only_the_changed_function_and_its_test_are_protected() -> None:
    got = _labels({"pkg/field_utils.py": FIELD_UTILS, "tests/test_field_utils.py": FIELD_UTILS_TEST}, DIFF)
    protected = {k for k, (_, p) in got.items() if p}
    assert protected == {"write_declared_static_field", "test_write_declared_static_field"}
    assert got["write_declared_static_field"] == ("diff_gold", True)
    assert got["test_write_declared_static_field"] == ("test_gold", True)
    assert got["get_all_fields"] == ("hop1_core", False)          # v3: protected as "the change"
    assert got["write_static_field"] == ("hop1_core", False)      # v3: protected as a "test"
    assert got["call_remove_final_modifier_check"] == ("test_aux", False)  # v3: protected test


def test_no_related_test_means_no_protected_test() -> None:
    test_file = "def test_something_else():\n    assert True\n"
    got = _labels({"pkg/field_utils.py": FIELD_UTILS, "tests/test_other.py": test_file}, DIFF)
    assert got["test_something_else"] == ("test_aux", False)


# --------------------------------------------------------------------------- changes outside functions
CHANGELOG = "\n".join(f"<action>entry {i}</action>" for i in range(1, 2001)) + "\n"
XML_DIFF = """--- a/src/changes/changes.xml
+++ b/src/changes/changes.xml
@@ -1000,3 +1000,4 @@
 <action>entry 1000</action>
+<action>new entry</action>
 <action>entry 1001</action>
 <action>entry 1002</action>
"""


def test_a_changelog_edit_is_context_not_protected_evidence() -> None:
    # v3 protected the whole changelog here (PR #1918: 78,204 tokens), so the run failed.
    # A changelog line says nothing about whether the code is right; the diff shows it anyway.
    chunks = TokenOptimizerPipelineConnector().extract_evidence_chunks(
        repo_files={"src/changes/changes.xml": CHANGELOG}, patch_diff=XML_DIFF)
    assert not any(c.is_protected for c in chunks)
    (window,) = [c for c in chunks if c.symbol_name == "changed_region"]
    assert window.category == "hop1_core"
    assert window.end_line - window.start_line + 1 <= 2 * labels.WINDOW + 2  # a window, not the file
    assert window.start_line <= 1000 <= window.end_line


SETTINGS = "\n".join(f"LIMIT_{i} = {i}" for i in range(1, 301)) + "\n"  # code, but no functions
SETTINGS_DIFF = """--- a/pkg/settings.py
+++ b/pkg/settings.py
@@ -149,3 +149,3 @@
 LIMIT_149 = 149
-LIMIT_150 = 150
+LIMIT_150 = 500
 LIMIT_151 = 151
"""


def test_a_code_change_outside_functions_protects_a_window_not_the_file() -> None:
    chunks = TokenOptimizerPipelineConnector().extract_evidence_chunks(
        repo_files={"pkg/settings.py": SETTINGS}, patch_diff=SETTINGS_DIFF)
    (window,) = [c for c in chunks if c.is_protected]
    assert (window.category, window.start_line, window.end_line) == ("diff_gold", 140, 160)
    assert not any(c.symbol_name == "module" for c in chunks)


def test_at_most_three_tests_are_guaranteed_a_place() -> None:
    # PR #1918 adds lines to nine near-identical tests; all of them in full did not fit.
    tests = "\n\n".join(f"def test_remove_all_null_{i}():\n    x = {i}\n    assert x" for i in range(5)) + "\n"
    hunks = "".join(f"@@ -{2 + 4 * i},1 +{2 + 5 * i},2 @@\n     x = {i}\n+    assert x is not None\n" for i in range(5))  # x = i is on line 2 + 4i
    diff = "--- a/tests/test_remove.py\n+++ b/tests/test_remove.py\n" + hunks
    chunks = TokenOptimizerPipelineConnector().extract_evidence_chunks(repo_files={"tests/test_remove.py": tests}, patch_diff=diff)
    protected = [c for c in chunks if c.is_protected]
    assert len(protected) == labels.MAX_PROTECTED_TESTS == 3
    assert all(c.category == "test_gold" for c in protected)
    assert sum(c.category == "test_related" for c in chunks) == 2  # still ranked high by the budget score


def test_an_untouched_file_without_functions_is_one_unprotected_piece() -> None:
    chunks = TokenOptimizerPipelineConnector().extract_evidence_chunks(
        repo_files={"README.md": "# shop\nsome text\n"}, patch_diff=DIFF)
    assert [(c.symbol_name, c.is_protected) for c in chunks] == [("module", False)]


# --------------------------------------------------------------------------- the helpers
def test_hunk_span_skips_context_lines() -> None:
    (fp,) = parse_unified_diff(DIFF)
    assert labels.hunk_span(fp.hunks[0]) == (10, 11)  # between "field = ..." (10) and "setattr" (11)


def test_hunk_span_for_a_replacement() -> None:
    diff = "--- a/x.py\n+++ b/x.py\n@@ -40,5 +40,5 @@\n a\n b\n-old\n+new\n c\n"
    (fp,) = parse_unified_diff(diff)
    assert labels.hunk_span(fp.hunks[0]) == (42, 42)


def test_new_files_have_no_region_in_the_old_repository() -> None:
    diff = "--- /dev/null\n+++ b/new.py\n@@ -0,0 +1,2 @@\n+def f():\n+    return 1\n"
    assert labels.changed_regions(diff) == {}


def test_unreadable_diff_falls_back_to_header_names() -> None:
    assert labels.changed_regions("this is not a diff") == {}
    header = "@@ -5,7 +5,7 @@ public static void writeDeclaredStaticField(final Class<?> cls, String n) {\n"
    assert labels.hunk_header_names(header) == {"writeDeclaredStaticField"}


def test_names_are_matched_as_whole_words() -> None:
    assert labels.mentions("x = get(a)", {"get"})
    assert not labels.mentions("x = getAll(a)", {"get"})


def test_a_test_name_names_a_changed_function() -> None:
    assert labels.names_a_changed_function("testWriteDeclaredStaticField", {"writeDeclaredStaticField"})
    assert not labels.names_a_changed_function("testGetAll", {"get"})  # too short to look for


def test_test_files_are_judged_by_path_not_by_letters_in_a_name() -> None:
    assert labels.is_test_path("src/test/java/org/x/FieldUtilsTest.java")
    assert labels.is_test_path("tests/test_billing.py")
    assert not labels.is_test_path("src/main/java/org/x/FieldUtils.java")
