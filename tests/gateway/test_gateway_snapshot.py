"""Downloading the whole project: one request, safe unpacking, reuse on the next run."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

from pinocchio.core.errors import GatewayError
from pinocchio.ingest.github.links import RepoRef
from pinocchio.ingest.github.snapshot import MARKER, download_snapshot, list_files
from tests.gateway.fake_github import (
    BILLING_BEFORE,
    CODELOAD,
    FILES_AT_MERGE_BASE,
    MERGE_BASE,
    TREE,
    FakeGitHub,
    add_tarball,
)

SHOP = RepoRef("acme", "shop")
FILES = {p: FILES_AT_MERGE_BASE[p] for p in TREE}


def _fake(*, hostile: bool = False) -> FakeGitHub:
    fake = FakeGitHub()
    add_tarball(fake, MERGE_BASE, FILES, hostile=hostile)
    return fake


def test_whole_project_in_one_request(tmp_path: Path) -> None:
    fake = _fake()
    client = fake.client()
    snap = download_snapshot(client, SHOP, MERGE_BASE, tmp_path)
    assert snap.path == tmp_path / f"acme__shop__{MERGE_BASE[:12]}"
    assert (snap.path / "toy" / "billing.py").read_text(encoding="utf-8") == BILLING_BEFORE
    assert snap.files == len(FILES)
    assert list_files(snap.path) == sorted(FILES)  # the marker file is not a project file
    assert client.calls == 1  # the redirect is followed inside one request


def test_token_is_not_sent_to_the_download_server(tmp_path: Path) -> None:
    fake = _fake()
    download_snapshot(fake.client("ghp_SECRET"), SHOP, MERGE_BASE, tmp_path)
    to_codeload = [r for r in fake.requests if str(r.url).startswith(CODELOAD)]
    assert len(to_codeload) == 1
    assert "authorization" not in to_codeload[0].headers


def test_download_server_headers_do_not_overwrite_the_api_allowance(tmp_path: Path) -> None:
    fake = _fake()  # the fake stamps x-ratelimit-remaining only on API answers
    client = fake.client()
    original = fake.routes["/repos/acme/shop/tarball/" + MERGE_BASE]

    def redirect(request: httpx.Request) -> httpx.Response:
        response = original(request)
        response.headers["x-ratelimit-remaining"] = "4321"
        return response

    fake.add("/repos/acme/shop/tarball/" + MERGE_BASE, redirect)
    archive_route = f"/acme/shop/legacy.tar.gz/{MERGE_BASE}"
    archive = fake.routes[archive_route]
    fake.add(
        archive_route,
        lambda r: httpx.Response(
            200, content=archive(r).content, headers={"x-ratelimit-remaining": "60"}
        ),
    )
    download_snapshot(client, SHOP, MERGE_BASE, tmp_path)
    assert client.rate_limit_remaining == 4321


def test_second_run_reuses_the_folder(tmp_path: Path) -> None:
    download_snapshot(_fake().client(), SHOP, MERGE_BASE, tmp_path)
    fake = _fake()
    again = download_snapshot(fake.client(), SHOP, MERGE_BASE, tmp_path)
    assert fake.requests == []
    assert again.downloaded_bytes == 0
    assert again.files == len(FILES)


def test_interrupted_folder_without_marker_is_redone(tmp_path: Path) -> None:
    snap = download_snapshot(_fake().client(), SHOP, MERGE_BASE, tmp_path)
    (snap.path / MARKER).unlink()
    (snap.path / "toy" / "billing.py").write_text("half-written", encoding="utf-8")
    redone = download_snapshot(_fake().client(), SHOP, MERGE_BASE, tmp_path)
    assert (redone.path / "toy" / "billing.py").read_text(encoding="utf-8") == BILLING_BEFORE


def test_hostile_archive_cannot_escape_or_plant_links(tmp_path: Path) -> None:
    root = tmp_path / "repos"
    snap = download_snapshot(_fake(hostile=True).client(), SHOP, MERGE_BASE, root)
    assert not (tmp_path / "escaped.txt").exists()
    assert not (root / "escaped.txt").exists()
    assert not (snap.path / "link-to-passwd").exists()
    reasons = " ".join(snap.skipped)
    assert "unsafe path" in reasons
    assert "link or special file" in reasons
    marker = json.loads((snap.path / MARKER).read_text(encoding="utf-8"))
    assert len(marker["skipped"]) == 2


def test_size_limit_stops_the_download_and_leaves_nothing(tmp_path: Path) -> None:
    with pytest.raises(GatewayError, match="MB limit"):
        download_snapshot(_fake().client(), SHOP, MERGE_BASE, tmp_path, max_bytes=10)
    assert list(tmp_path.iterdir()) == []
