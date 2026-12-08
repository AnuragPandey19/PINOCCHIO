"""Generate demo context.md showcasing Steps 1–3 pipeline."""

from __future__ import annotations

from pathlib import Path

from pinocchio.ingest.pr_models import ChangedFileInfo, CommitInfo, IngestedPR, PRMetadata
from pinocchio_research.pipeline import prepare_context

CALC_DIFF = """--- a/requests/models.py
+++ b/requests/models.py
@@ -740,6 +740,8 @@
     def iter_content(self, chunk_size=1, decode_unicode=False):
         \"\"\"Iterates over the response data.\"\"\"
+        if chunk_size is not None and chunk_size <= 0:
+            raise ValueError("chunk_size must be a positive integer or None")
         def generate():
             for chunk in self.raw.stream(chunk_size, decode_content=True):
                 yield chunk
"""

MODELS_PY = """from .utils import validate_chunk_size

class Response:
    def __init__(self):
        self.raw = None
        self.status_code = 200

    def iter_content(self, chunk_size=1, decode_unicode=False):
        \"\"\"Iterates over the response data.\"\"\"
        if chunk_size is not None and chunk_size <= 0:
            raise ValueError("chunk_size must be a positive integer or None")
        def generate():
            for chunk in self.raw.stream(chunk_size, decode_content=True):
                yield chunk
        return generate()

    def json(self, **kwargs):
        return {}
"""

UTILS_PY = """def validate_chunk_size(size):
    if size is not None and size <= 0:
        raise ValueError("Invalid chunk size")
"""

TEST_MODELS_PY = """import pytest
from requests.models import Response

def test_iter_content_zero_chunk_size():
    r = Response()
    with pytest.raises(ValueError, match="chunk_size must be a positive integer"):
        list(r.iter_content(chunk_size=0))
"""


def main() -> None:
    meta = PRMetadata(
        repo_owner="psf",
        repo_name="requests",
        pr_number=5947,
        title="Fix ZeroDivisionError in stream chunk computation and validate chunk size",
        body=(
            "Resolves #5946. When iter_content is invoked with an invalid or zero chunk_size, "
            "stream reading crashes with ZeroDivisionError instead of raising ValueError. "
            "This patch adds defensive checks in stream chunk calculation."
        ),
        state="open",
        author="octocat",
        base_sha="da39a3ee5e6b4b0d3255bfef95601890afd80709",
        head_sha="b399a3ee5e6b4b0d3255bfef95601890afd80710",
        base_ref="main",
        head_ref="fix-stream-chunks",
        created_at="2026-09-30T10:00:00Z",
        updated_at="2026-09-30T11:00:00Z",
        html_url="https://github.com/psf/requests/pull/5947",
        linked_issues=["5946"],
        issue_text="Issue #5946: iter_content crashes with ZeroDivisionError when chunk_size=0.",
    )

    changed_file = ChangedFileInfo(
        filename="requests/models.py",
        status="modified",
        additions=2,
        deletions=0,
        patch_diff=CALC_DIFF,
        base_content=MODELS_PY,
        head_content=MODELS_PY,
    )

    test_file = ChangedFileInfo(
        filename="tests/test_models.py",
        status="modified",
        additions=6,
        deletions=0,
        patch_diff=(
            "--- a/tests/test_models.py\n"
            "+++ b/tests/test_models.py\n"
            "@@ -10,3 +10,6 @@\n"
            "+def test_iter_content_zero_chunk_size():\n"
            "+    with pytest.raises(ValueError):\n"
            "+        r.iter_content(chunk_size=0)\n"
        ),
        base_content=TEST_MODELS_PY,
        head_content=TEST_MODELS_PY,
    )

    ingested = IngestedPR(
        metadata=meta,
        unified_diff=CALC_DIFF,
        changed_files=[changed_file, test_file],
        commits=[
            CommitInfo(
                sha="b399a3ee",
                message="Validate chunk_size in iter_content",
                author="octocat",
                date="2026-09-30T10:30:00Z",
            )
        ],
        repo_tree=[
            "requests/models.py",
            "requests/utils.py",
            "tests/test_models.py",
            ".github/workflows/tests.yml",
        ],
        primary_language="Python",
        relevant_test_files=["tests/test_models.py"],
        ci_workflows={
            ".github/workflows/tests.yml": (
                "name: CI\n"
                "on: [push, pull_request]\n"
                "jobs:\n"
                "  test:\n"
                "    runs-on: ubuntu-latest\n"
                "    steps:\n"
                "    - uses: actions/checkout@v4\n"
                "    - run: pytest\n"
            )
        },
    )

    out_path = Path("context.md")
    bundle = prepare_context(
        repo="psf/requests",
        pr_number=5947,
        token_budget=8000,
        output_path=out_path,
        ingested_pr_override=ingested,
        local_repo_files={
            "requests/models.py": MODELS_PY,
            "requests/utils.py": UTILS_PY,
            "tests/test_models.py": TEST_MODELS_PY,
        },
    )
    print(f"Generated context.md successfully! Run ID: {bundle.run_id}")
    print(f"Tokens: {bundle.pruning_report.tokens_before} -> {bundle.pruning_report.tokens_after}")
    print(f"Chunks: {bundle.pruning_report.chunks_before} -> {bundle.pruning_report.chunks_after}")


if __name__ == "__main__":
    main()
