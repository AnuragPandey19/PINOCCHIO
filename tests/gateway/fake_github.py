"""A fake GitHub, so gateway tests never touch the internet.

Every value here is invented test data for a made-up repository "acme/shop". It
mirrors the bug01 fixture idea (a division by zero on an empty order list) so
the tests read like the project, but none of it is a result.

`httpx.MockTransport` lets the real `GitHubClient` run unchanged: it builds real
requests, and this file answers them instead of the network.
"""

from __future__ import annotations

import io
import json
import tarfile
from collections.abc import Callable
from typing import Any

import httpx

from pinocchio.ingest.github.client import GitHubClient

Handler = Callable[[httpx.Request], httpx.Response]

OWNER, REPO = "acme", "shop"
API = f"/repos/{OWNER}/{REPO}"
MERGE_BASE = "1" * 40
HEAD = "2" * 40
BASE_TIP = "3" * 40

BILLING_BEFORE = (
    "def average_order_value(orders):\n"
    "    total = sum(o.amount for o in orders)\n"
    "    return total / len(orders)\n"
)
OLD_NAME_BEFORE = "VALUE = 1\n"

PR_DIFF = """diff --git a/toy/billing.py b/toy/billing.py
index 1111111..2222222 100644
--- a/toy/billing.py
+++ b/toy/billing.py
@@ -1,3 +1,5 @@
 def average_order_value(orders):
+    if not orders:
+        return 0
     total = sum(o.amount for o in orders)
     return total / len(orders)
diff --git a/toy/old_name.py b/toy/new_name.py
similarity index 100%
rename from toy/old_name.py
rename to toy/new_name.py
diff --git a/tests/test_new.py b/tests/test_new.py
new file mode 100644
index 0000000..3333333
--- /dev/null
+++ b/tests/test_new.py
@@ -0,0 +1,2 @@
+def test_empty():
+    assert True
"""

TREE = [
    "README.md",
    "toy/__init__.py",
    "toy/billing.py",
    "toy/old_name.py",
    "tests/test_billing.py",
    "tests/test_billing_edge.py",
    "tests/test_other.py",
    ".github/workflows/ci.yml",
    "tox.ini",
    "assets/logo.png",
]

FILES_AT_MERGE_BASE: dict[str, bytes] = {
    "toy/billing.py": BILLING_BEFORE.encode(),
    "toy/old_name.py": OLD_NAME_BEFORE.encode(),
    "toy/__init__.py": b"",
    "tests/test_billing.py": b"def test_average():\n    assert True\n",
    "tests/test_billing_edge.py": b"def test_edge():\n    assert True\n",
    "tests/test_other.py": b"def test_other():\n    assert True\n",
    ".github/workflows/ci.yml": b"on: [pull_request]\njobs:\n  test:\n    runs-on: ubuntu-latest\n",
    "tox.ini": b"[tox]\nenvlist = py311\n",
    "README.md": b"# shop\n",
    "assets/logo.png": b"\x89PNG\r\n\x1a\n\x00\x00binary",
}


def _json(body: Any, status: int = 200, headers: dict[str, str] | None = None) -> httpx.Response:
    merged = {"x-ratelimit-remaining": "4990", **(headers or {})}
    return httpx.Response(status, content=json.dumps(body).encode(), headers=merged)


class FakeGitHub:
    """Routes keyed by URL path. Each route decides by the request (e.g. Accept header)."""

    def __init__(self) -> None:
        self.routes: dict[str, Handler] = {}
        self.requests: list[httpx.Request] = []

    def add(self, path: str, handler: Handler) -> None:
        self.routes[path] = handler

    def add_json(self, path: str, body: Any, status: int = 200) -> None:
        self.routes[path] = lambda _request: _json(body, status)

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        handler = self.routes.get(request.url.path)
        if handler is None:
            return _json({"message": "Not Found"}, 404)
        return handler(request)

    def client(self, token: str | None = "test-token") -> GitHubClient:
        return GitHubClient(
            token, transport=httpx.MockTransport(self.handle), sleep=lambda _s: None
        )

    def paths_requested(self) -> list[str]:
        return [r.url.path for r in self.requests]


def _contents(files: dict[str, bytes], sha: str) -> Handler:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.params.get("ref") != sha:
            return _json({"message": "No commit found for the ref"}, 404)
        path = request.url.path.split("/contents/", 1)[1]
        if path not in files:
            return _json({"message": "Not Found"}, 404)
        return httpx.Response(200, content=files[path])

    return handler


def add_repository_files(fake: FakeGitHub, sha: str, files: dict[str, bytes]) -> None:
    """Serve a tree listing and every file's contents at one commit."""
    fake.add_json(
        f"{API}/git/trees/{sha}",
        {"sha": sha, "truncated": False, "tree": [{"path": p, "type": "blob"} for p in files]},
    )
    for path in files:
        fake.add(f"{API}/contents/{path}", _contents(files, sha))


def shop_pull_request(*, body: str = "Fixes #3\n\nReturn 0 for an empty order list.") -> FakeGitHub:
    """acme/shop#7 — the full happy path a real pull request would produce."""
    fake = FakeGitHub()
    pr = {
        "number": 7,
        "title": "Fix crash on empty order list",
        "body": body,
        "state": "closed",
        "merged": True,
        "draft": False,
        "user": {"login": "some-bot"},
        "head": {"sha": HEAD},
        "base": {"sha": BASE_TIP, "ref": "main"},
    }

    def pull(request: httpx.Request) -> httpx.Response:
        if request.headers.get("accept") == "application/vnd.github.diff":
            return httpx.Response(200, text=PR_DIFF)
        return _json(pr)

    fake.add(f"{API}/pulls/7", pull)
    fake.add_json(
        f"{API}/pulls/7/files",
        [
            {"filename": "toy/billing.py", "status": "modified"},
            {
                "filename": "toy/new_name.py",
                "status": "renamed",
                "previous_filename": "toy/old_name.py",
            },
            {"filename": "tests/test_new.py", "status": "added"},
        ],
    )
    fake.add_json(f"{API}/compare/{BASE_TIP}...{HEAD}", {"merge_base_commit": {"sha": MERGE_BASE}})
    fake.add_json(
        f"{API}/issues/3",
        {"number": 3, "title": "Crash on empty orders", "body": "average_order_value([]) crashes"},
    )
    add_repository_files(fake, MERGE_BASE, {p: FILES_AT_MERGE_BASE[p] for p in TREE})
    fake.add_json(
        f"{API}/commits/{HEAD}/check-runs",
        {
            "total_count": 2,
            "check_runs": [
                {
                    "name": "pytest (3.11)",
                    "status": "completed",
                    "conclusion": "success",
                    "html_url": "https://example.invalid/run/1",
                },
                {"name": "lint", "status": "in_progress", "conclusion": None, "html_url": None},
            ],
        },
    )
    fake.add_json(
        f"{API}/commits/{HEAD}/status",
        {
            "state": "failure",
            "statuses": [
                {
                    "context": "ci/travis",
                    "state": "failure",
                    "target_url": "https://example.invalid",
                }
            ],
        },
    )
    return fake


def shop_repository(base_sha: str = MERGE_BASE) -> FakeGitHub:
    """acme/shop with no pull request — for the repo + patch-file input."""
    fake = FakeGitHub()
    fake.add_json(API, {"full_name": f"{OWNER}/{REPO}", "default_branch": "main"})
    fake.add_json(f"{API}/commits/main", {"sha": base_sha})
    fake.add_json(
        f"{API}/issues/3",
        {"number": 3, "title": "Crash on empty orders", "body": "average_order_value([]) crashes"},
    )
    add_repository_files(fake, base_sha, {p: FILES_AT_MERGE_BASE[p] for p in TREE})
    return fake


BILLING_PATCH = """--- a/toy/billing.py
+++ b/toy/billing.py
@@ -1,3 +1,5 @@
 def average_order_value(orders):
+    if not orders:
+        return 0
     total = sum(o.amount for o in orders)
     return total / len(orders)
"""


# -- whole-project archives, commits and repository scans ---------------------


OPEN_PR_HEAD = "4" * 40
BROKEN_PUSH = "5" * 40
CODELOAD = "https://codeload.github.com"


def make_tarball(sha: str, files: dict[str, bytes], *, hostile: bool = False) -> bytes:
    """Build the .tar.gz GitHub would serve: everything inside '<owner>-<repo>-<sha7>/'."""
    buffer = io.BytesIO()
    top = f"{OWNER}-{REPO}-{sha[:7]}"
    with tarfile.open(fileobj=buffer, mode="w:gz") as tar:
        folder = tarfile.TarInfo(top)
        folder.type = tarfile.DIRTYPE
        tar.addfile(folder)
        for path, data in files.items():
            info = tarfile.TarInfo(f"{top}/{path}")
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
        if hostile:
            escape = tarfile.TarInfo(f"{top}/../escaped.txt")
            escape.size = 4
            tar.addfile(escape, io.BytesIO(b"evil"))
            link = tarfile.TarInfo(f"{top}/link-to-passwd")
            link.type = tarfile.SYMTYPE
            link.linkname = "/etc/passwd"
            tar.addfile(link)
    return buffer.getvalue()


def add_tarball(
    fake: FakeGitHub, sha: str, files: dict[str, bytes], *, hostile: bool = False
) -> None:
    """Serve /tarball/<sha> the way GitHub does: a redirect to the download server."""
    archive = make_tarball(sha, files, hostile=hostile)
    download_path = f"/{OWNER}/{REPO}/legacy.tar.gz/{sha}"
    fake.add(
        f"{API}/tarball/{sha}",
        lambda _r: httpx.Response(302, headers={"location": f"{CODELOAD}{download_path}"}),
    )
    fake.add(download_path, lambda _r: httpx.Response(200, content=archive))


def add_commit(fake: FakeGitHub, sha: str, parents: list[str], message: str) -> None:
    """A commit that applies BILLING_PATCH on top of its first parent."""
    body = {
        "sha": sha,
        "parents": [{"sha": p} for p in parents],
        "commit": {"message": message},
        "author": {"login": "some-dev"},
        "files": [{"filename": "toy/billing.py", "status": "modified"}],
    }

    def handler(request: httpx.Request) -> httpx.Response:
        if request.headers.get("accept") == "application/vnd.github.diff":
            return httpx.Response(200, text=BILLING_PATCH)
        return _json(body)

    fake.add(f"{API}/commits/{sha}", handler)
    fake.add_json(f"{API}/commits/{sha}/check-runs", {"total_count": 1, "check_runs": [
        {"name": "tests", "status": "completed", "conclusion": "failure", "html_url": None}
    ]})  # fmt: skip
    fake.add_json(f"{API}/commits/{sha}/status", {"state": "pending", "statuses": []})


def shop_scan(*, pulls: bool = True, actions_status: int = 200) -> FakeGitHub:
    """acme/shop as a scan sees it: two PRs, CI history, one bug report."""
    fake = FakeGitHub()
    fake.add_json(API, {"default_branch": "main", "description": "A toy shop", "private": False})
    fake.add_json(f"{API}/commits/main", {"sha": MERGE_BASE})
    fake.add_json(
        f"{API}/pulls",
        [
            {"number": 8, "title": "Add discounts", "state": "open", "merged_at": None,
             "draft": False, "head": {"sha": OPEN_PR_HEAD}, "html_url": None},
            {"number": 7, "title": "Fix crash on empty order list", "state": "closed",
             "merged_at": "2026-10-01T00:00:00Z", "draft": False, "head": {"sha": HEAD},
             "html_url": None},
        ]
        if pulls
        else [],
    )  # fmt: skip
    runs = {
        "workflow_runs": [
            {"name": "tests", "head_sha": HEAD, "status": "completed", "conclusion": "success",
             "event": "pull_request", "head_branch": "fix", "pull_requests": [{"number": 7}]},
            {"name": "tests", "head_sha": OPEN_PR_HEAD, "status": "completed",
             "conclusion": "failure", "event": "pull_request", "head_branch": "discounts",
             "pull_requests": [{"number": 8}], "html_url": "https://example.invalid/run/2"},
            {"name": "tests", "head_sha": BROKEN_PUSH, "status": "completed",
             "conclusion": "failure", "event": "push", "head_branch": "main",
             "pull_requests": []},
        ]
    }  # fmt: skip
    fake.add_json(f"{API}/actions/runs", runs if actions_status == 200 else {"message": "no"},
                  status=actions_status)  # fmt: skip
    fake.add_json(
        f"{API}/issues",
        [
            {"number": 3, "title": "Crash on empty orders", "labels": [{"name": "Bug"}]},
            {"number": 9, "title": "Add dark mode", "labels": []},
            {"number": 8, "title": "Add discounts", "pull_request": {}},
        ],
    )
    add_tarball(fake, MERGE_BASE, {p: FILES_AT_MERGE_BASE[p] for p in TREE})
    return fake
