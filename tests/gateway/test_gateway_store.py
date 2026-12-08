"""Saving a fetch and loading it back must lose nothing and leak nothing."""

from __future__ import annotations

import dataclasses
import json
from pathlib import Path

import pytest

from pinocchio.core.errors import GatewayError
from pinocchio.ingest.github.fetch import Gateway
from pinocchio.ingest.github.store import load_result, save_result
from tests.gateway.fake_github import shop_pull_request


def test_round_trip_is_exact(tmp_path: Path) -> None:
    original = Gateway(shop_pull_request().client("ghp_TOPSECRET")).fetch_pull_request(
        "acme/shop#7"
    )
    path = save_result(original, tmp_path / "out")
    assert path.name == f"{original.instance.instance_id}.json"
    assert load_result(path) == original


def test_snapshot_folder_survives_the_round_trip(tmp_path: Path) -> None:
    original = Gateway(shop_pull_request().client()).fetch_pull_request("acme/shop#7")
    with_folder = dataclasses.replace(original, snapshot_dir="data/repos/acme__shop__111")
    assert (
        load_result(save_result(with_folder, tmp_path)).snapshot_dir == "data/repos/acme__shop__111"
    )


def test_token_never_reaches_the_file(tmp_path: Path) -> None:
    result = Gateway(shop_pull_request().client("ghp_TOPSECRET")).fetch_pull_request("acme/shop#7")
    path = save_result(result, tmp_path)
    assert "ghp_TOPSECRET" not in path.read_text(encoding="utf-8")


def test_unknown_format_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "x.json"
    path.write_text(json.dumps({"format": "something-else"}), encoding="utf-8")
    with pytest.raises(GatewayError, match="not a PINOCCHIO gateway file"):
        load_result(path)


def test_future_version_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "x.json"
    path.write_text(json.dumps({"format": "pinocchio-gateway", "format_version": 99}), "utf-8")
    with pytest.raises(GatewayError, match="not supported"):
        load_result(path)


def test_broken_json_is_a_clear_error(tmp_path: Path) -> None:
    path = tmp_path / "x.json"
    path.write_text("{", encoding="utf-8")
    with pytest.raises(GatewayError, match="cannot read"):
        load_result(path)
