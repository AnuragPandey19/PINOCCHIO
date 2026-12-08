"""Saving a fetch to a JSON file and loading it back.

Owner: Anurag (`gateway/`).

Why: a saved fetch is a frozen snapshot of the evidence. The verifier can be run
on it again and again without touching GitHub (no rate limit, no network on demo
day), and a result can always be traced back to exactly what was fetched.

The token is never part of a `GatewayResult`, so it cannot end up in these files.
"""

from __future__ import annotations

import dataclasses
import json
from pathlib import Path
from typing import Any

from pinocchio.core.errors import GatewayError
from pinocchio.core.models import CICheck, ContextBundle, Instance
from pinocchio.ingest.github.fetch import GatewayResult

FORMAT_VERSION = 1


def result_to_dict(result: GatewayResult) -> dict[str, Any]:
    return {
        "format": "pinocchio-gateway",
        "format_version": FORMAT_VERSION,
        "fetched_at": result.fetched_at,
        "api_calls": result.api_calls,
        "authenticated": result.authenticated,
        "snapshot_dir": result.snapshot_dir,
        "instance": dataclasses.asdict(result.instance),
        "bundle": dataclasses.asdict(result.bundle),
    }


def result_from_dict(data: dict[str, Any]) -> GatewayResult:
    if data.get("format") != "pinocchio-gateway":
        raise GatewayError("not a PINOCCHIO gateway file")
    if data.get("format_version") != FORMAT_VERSION:
        raise GatewayError(
            f"gateway file format {data.get('format_version')} is not supported "
            f"(this version reads {FORMAT_VERSION})"
        )
    bundle = dict(data["bundle"])
    bundle["ci_checks"] = tuple(CICheck(**c) for c in bundle.get("ci_checks", []))
    bundle["warnings"] = tuple(bundle.get("warnings", []))
    return GatewayResult(
        instance=Instance(**data["instance"]),
        bundle=ContextBundle(**bundle),
        fetched_at=str(data["fetched_at"]),
        api_calls=int(data["api_calls"]),
        authenticated=bool(data["authenticated"]),
        snapshot_dir=data.get("snapshot_dir"),
    )


def save_result(result: GatewayResult, out_dir: Path) -> Path:
    """Write `<out_dir>/<instance_id>.json` and return its path."""
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{result.instance.instance_id}.json"
    text = json.dumps(result_to_dict(result), indent=2, ensure_ascii=False)
    path.write_text(text + "\n", encoding="utf-8")
    return path


def load_result(path: Path) -> GatewayResult:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise GatewayError(f"cannot read {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise GatewayError(f"{path} is not a PINOCCHIO gateway file")
    return result_from_dict(data)
