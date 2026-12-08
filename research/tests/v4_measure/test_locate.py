"""Rebuilding a normalised patch (no file names, no line numbers, no indentation) as a real diff."""

from __future__ import annotations

import pytest

from pinocchio.ingest.github.diffparse import patched_files
from pinocchio_research.v4_measure.locate import LocateError, rebuild

SRC = """package x;

public class Calc {
    public int add(int a, int b) {
        int sum = a + b;

        return sum;
    }

    public int neg(int a) {
        return -a;
    }
}
"""
# what v3's normalisation leaves of a patch: markers kept, whitespace and headers gone
NORMALISED = " public int add(int a, int b) {\n-int sum = a + b;\n+long sum = (long) a + b;\n return sum;\n"


def test_rebuilt_diff_has_the_real_file_lines_and_indentation() -> None:
    diff = rebuild(NORMALISED, {"src/x/Calc.java": SRC, "src/x/Other.java": "class Other {}\n"})
    assert diff.splitlines()[:4] == [
        "diff --git a/src/x/Calc.java b/src/x/Calc.java", "--- a/src/x/Calc.java", "+++ b/src/x/Calc.java", "@@ -4,4 +4,4 @@",
    ]
    assert "-        int sum = a + b;" in diff and "+        long sum = (long) a + b;" in diff
    after = patched_files(diff, {"src/x/Calc.java": SRC})["src/x/Calc.java"]
    assert "long sum = (long) a + b;" in after and "int sum = a + b;" not in after


def test_a_patch_that_is_not_in_the_source_is_refused() -> None:
    with pytest.raises(LocateError, match="not found"):
        rebuild(" public int mul(int a, int b) {\n-return 0;\n+return a * b;\n", {"Calc.java": SRC})


def test_a_patch_that_fits_two_places_is_refused() -> None:
    with pytest.raises(LocateError, match="more than one place"):
        rebuild(" return -a;\n-}\n+ }\n", {"A.java": SRC, "B.java": SRC})
