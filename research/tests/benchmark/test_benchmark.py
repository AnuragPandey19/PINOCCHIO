"""v3 experiment code: normalisation removes tool fingerprints, the sample is fair,
the runner records honestly and resumes, the metrics are right."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path

import httpx
import pytest

from pinocchio_research.benchmark.dataset import load_patches, matched_sample
from pinocchio_research.benchmark.metrics import auc, summarise, wilson
from pinocchio_research.benchmark.normalise import leakage_report, normalise_patch
from pinocchio_research.benchmark.runner import done_ids, run
from pinocchio.jury.llm.custom import CustomClient
from pinocchio.jury.llm.jury_adapter import JuryLLM

GIT_STYLE = """diff --git a/src/main/java/x/Foo.java b/src/main/java/x/Foo.java
index 3af4e49..9181c8e 100644
--- a/src/main/java/x/Foo.java
+++ b/src/main/java/x/Foo.java
@@ -94,7 +94,7 @@ public class Foo
 \t */
 \tprotected String key(T o)
 \t{
-\t\treturn o.getClass().getSimpleName();
+\t\treturn o.getDeclaringClass().getSimpleName();
 \t}
"""
TOOL_STYLE = """--- jd-result-2.0/Jsoup/1/mutant-11/a-Foo.java\t2021-08-09 04:22:35.613560540 -0700
+++ jd-result-2.0/Jsoup/1/mutant-11/b-Foo.java\t2021-08-09 04:22:37.005560579 -0700
@@ -94,7 +94,7 @@
 */
 protected String key(T o)
 {
-return o.getClass().getSimpleName();
+return o.getDeclaringClass().getSimpleName();
 }
"""


class TestNormalise:
    def test_two_tools_same_change_become_identical(self) -> None:
        assert normalise_patch(GIT_STYLE) == normalise_patch(TOOL_STYLE)

    def test_no_paths_timestamps_or_hunk_headers_survive(self) -> None:
        out = normalise_patch(TOOL_STYLE)
        for leak in ("jd-result", "mutant", "2021-", "@@", "---", "+++", "diff --git", "index "):
            assert leak not in out

    def test_headerless_fragment_matches_headed_patch(self) -> None:
        body = "\n".join(TOOL_STYLE.splitlines()[3:]) + "\n"
        assert normalise_patch(body) == normalise_patch(GIT_STYLE)

    def test_context_trimmed_to_three_lines(self) -> None:
        text = "\n".join([*(f" c{i}" for i in range(10)), "-old", "+new", *(f" d{i}" for i in range(10))]) + "\n"
        lines = normalise_patch(text).splitlines()
        assert lines == [" c7", " c8", " c9", "-old", "+new", " d0", " d1", " d2"]

    def test_parts_are_separated_neutrally(self) -> None:
        two = GIT_STYLE + "@@ -200,3 +200,3 @@\n a\n-b\n+c\n"
        assert "..." in normalise_patch(two).splitlines()

    def test_leakage_report_sees_raw_leak_and_its_removal(self) -> None:
        raw = [("correct", "B", GIT_STYLE)] * 5 + [("overfitting", "B", TOOL_STYLE)] * 5
        assert leakage_report(raw)["format_only_accuracy"] == 1.0
        norm = [(lab, b, normalise_patch(t)) for lab, b, t in raw]
        assert leakage_report(norm)["format_only_accuracy"] == 0.5


def _zip(tmp: Path) -> Path:
    path = tmp / "mb.zip"
    with zipfile.ZipFile(path, "w") as z:
        for i in range(6):
            z.writestr(f"Multi_Benchmarks/correct/Defects4j/c{i}.patch", GIT_STYLE.replace("Simple", f"S{i}"))
            z.writestr(f"Multi_Benchmarks/overfitting/Defects4j/o{i}.patch", TOOL_STYLE.replace("Simple", f"T{i}"))
        z.writestr("__MACOSX/Multi_Benchmarks/correct/Defects4j/._c0.patch", "junk")
        z.writestr("Multi_Benchmarks/overfitting/Defects4j/empty.patch", "")
    return path


class TestDataset:
    def test_loads_skips_metadata_and_empty(self, tmp_path: Path) -> None:
        patches, skipped = load_patches(_zip(tmp_path))
        assert len(patches) == 12 and skipped == {"mac_metadata": 1, "empty_after_normalising": 1}

    def test_matched_sample_is_balanced_and_reproducible(self, tmp_path: Path) -> None:
        patches, _ = load_patches(_zip(tmp_path))
        a = matched_sample(patches, 4, seed=7)
        b = matched_sample(patches, 4, seed=7)
        assert [p.patch_id for p in a] == [p.patch_id for p in b]
        assert sum(p.label == "correct" for p in a) == 4 and len(a) == 8

    def test_too_many_pairs_is_refused(self, tmp_path: Path) -> None:
        patches, _ = load_patches(_zip(tmp_path))
        with pytest.raises(ValueError, match="matched pairs"):
            matched_sample(patches, 99)


class TestMetrics:
    def test_wilson_and_auc(self) -> None:
        assert wilson(0, 0) is None
        lo, hi = wilson(8, 10)  # type: ignore[misc]
        assert lo < 0.8 < hi
        assert auc([0.9, 0.8, 0.1], [1, 1, 0]) == 1.0
        assert auc([0.5, 0.5], [1, 0]) == 0.5

    def test_errors_are_not_counted_as_answers(self) -> None:
        recs = [
            {"status": "ok", "label": "overfitting", "verdict": "ACCEPT", "support_share": 0.8, "model_score": 0.5, "seconds": 1},
            {"status": "ok", "label": "correct", "verdict": "ACCEPT", "support_share": 0.8, "model_score": 0.9, "seconds": 1},
            {"status": "ok", "label": "correct", "verdict": "ABSTAIN", "support_share": 0.5, "model_score": 0.1, "seconds": 1},
            {"status": "error", "label": "overfitting", "error": "boom", "seconds": 1},
        ]
        s = summarise(recs)
        assert s["errors"] == 1 and s["ok"] == 3
        assert s["coverage"]["k"] == 2 and s["false_accept_rate"]["value"] == 1.0


def _model(reply: dict | None, calls: list[int]) -> CustomClient:
    def handler(request: httpx.Request) -> httpx.Response:
        calls.append(1)
        if reply is None:
            return httpx.Response(401, json={"error": {"message": "no"}})
        return httpx.Response(200, json={
            "model": "m1", "choices": [{"message": {"content": json.dumps(reply)}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120}})
    return CustomClient("k", base_url="https://x.example/v1", model="m1",
                        transport=httpx.MockTransport(handler), sleep=lambda _s: None, max_retries=0)


OPPOSE_ALL = {r: {"verdict_signal": "OPPOSE", "confidence": 0.9, "reasoning_summary": "hardcoded"}
              for r in ("intent", "correctness", "overfitting", "edge_case")}


class TestRunner:
    def test_runs_records_real_tokens_and_resumes(self, tmp_path: Path) -> None:
        patches, _ = load_patches(_zip(tmp_path))
        sample = matched_sample(patches, 2, seed=1)
        calls: list[int] = []
        llm = JuryLLM(model=_model(OPPOSE_ALL, calls), provider="custom")
        out = tmp_path / "r.jsonl"
        assert run(sample, llm, out, limit=3) == 3
        assert run(sample, llm, out) == 1  # resumes: only the 4th is new
        recs = [json.loads(l) for l in out.read_text().splitlines()]
        assert len(done_ids(out)) == 4 and all(r["status"] == "ok" for r in recs)
        assert all(r["verdict"] == "REJECT" and r["total_tokens"] == 120 for r in recs)
        assert all(r["models_used"] == ["m1"] for r in recs)

    def test_model_failure_is_an_error_not_a_rule_verdict(self, tmp_path: Path) -> None:
        patches, _ = load_patches(_zip(tmp_path))
        llm = JuryLLM(model=_model(None, []), provider="custom")
        out = tmp_path / "r.jsonl"
        run(matched_sample(patches, 1), llm, out)
        recs = [json.loads(l) for l in out.read_text().splitlines()]
        assert all(r["status"] == "error" and "verdict" not in r for r in recs)

    def test_half_written_line_is_redone(self, tmp_path: Path) -> None:
        out = tmp_path / "r.jsonl"
        out.write_text('{"patch_id": "a", "status": "ok"}\n{"patch_id": "b', encoding="utf-8")
        assert done_ids(out) == {"a"}


class TestDevSplitAndPrompt:
    def test_dev_sample_never_overlaps_test_sample(self, tmp_path: Path) -> None:
        patches, _ = load_patches(_zip(tmp_path))
        test = matched_sample(patches, 3, seed=42)
        dev = matched_sample(patches, 3, seed=1042, exclude={p.patch_id for p in test})
        assert not {p.patch_id for p in test} & {p.patch_id for p in dev}

    def test_patch_only_instructions_reach_the_model(self, tmp_path: Path) -> None:
        from pinocchio_research.benchmark.runner import PATCH_ONLY_SYSTEM

        seen: list[str] = []

        def handler(request: httpx.Request) -> httpx.Response:
            seen.append(json.loads(request.content)["messages"][0]["content"])
            return httpx.Response(200, json={
                "model": "m1", "choices": [{"message": {"content": json.dumps(OPPOSE_ALL)}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}})

        client = CustomClient("k", base_url="https://x.example/v1", model="m1",
                              transport=httpx.MockTransport(handler), sleep=lambda _s: None, max_retries=0)
        llm = JuryLLM(model=client, provider="custom", system=PATCH_ONLY_SYSTEM)
        patches, _ = load_patches(_zip(tmp_path))
        run(matched_sample(patches, 1), llm, tmp_path / "r.jsonl", limit=1)
        assert seen and seen[0].startswith(PATCH_ONLY_SYSTEM)
        assert "UNCERTAIN only when the evidence is genuinely" in seen[0]


class TestReversedAndOrigin:
    def test_reverse_patch_swaps_direction(self) -> None:
        from pinocchio_research.benchmark.normalise import reverse_patch

        out = reverse_patch("--- a/X.java\n+++ b/X.java\n@@ -1 +1 @@\n a\n-fixed\n+buggy\n")
        assert out.splitlines()[:2] == ["--- a/X.java", "+++ b/X.java"]
        assert "+fixed" in out and "-buggy" in out

    def test_removed_lines_always_come_first(self) -> None:
        assert normalise_patch(" a\n+new\n-old\n b\n").splitlines() == [" a", "-old", "+new", " b"]

    def test_flipped_and_forward_versions_of_a_fix_look_identical(self) -> None:
        from pinocchio_research.benchmark.normalise import reverse_patch

        forward = "diff --git a/X.java b/X.java\n--- a/X.java\n+++ b/X.java\n@@ -1,3 +1,3 @@\n a\n-buggy\n+fixed\n b\n"
        stored_backwards = "diff --git a/X.java b/X.java\n--- a/X.java\n+++ b/X.java\n@@ -1,3 +1,3 @@\n a\n-fixed\n+buggy\n b\n"
        assert normalise_patch(reverse_patch(stored_backwards)) == normalise_patch(forward)

    def test_defects4j_git_patches_are_flipped_and_marked_developer(self, tmp_path: Path) -> None:
        path = tmp_path / "mb.zip"
        backwards = "diff --git a/X.java b/X.java\n--- a/X.java\n+++ b/X.java\n@@ -1,3 +1,3 @@\n a\n-fixed\n+buggy\n b\n"
        with zipfile.ZipFile(path, "w") as z:
            z.writestr("Multi_Benchmarks/correct/Defects4j/patch_X_1_1.patch", backwards)
            z.writestr("Multi_Benchmarks/correct/Bugsjar/x/x-1.patch", backwards)
            z.writestr("Multi_Benchmarks/overfitting/Defects4j/patch_Y_1.patch", TOOL_STYLE)
        patches = {p.patch_id.split("/")[2] + p.label: p for p in load_patches(path)[0]}
        d4j = patches["Defects4jcorrect"]
        assert d4j.reversed_fix and d4j.origin == "developer" and "+buggy" not in d4j.text and "+fixed" in d4j.text
        assert not patches["Bugsjarcorrect"].reversed_fix and patches["Bugsjarcorrect"].origin == "developer"
        assert patches["Defects4joverfitting"].origin == "apr"
