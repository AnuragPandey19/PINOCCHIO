"""The T8 evaluation-lab API, moved out of the product in v4, still works on its own small app."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.testclient import TestClient

from pinocchio_research.t8_lab.routes import router


def test_cohort_inspection() -> None:
    app = FastAPI()
    app.include_router(router, prefix="/api")
    res = TestClient(app).get("/api/evaluation/cohort")
    assert res.status_code == 200
    cohort = res.json()
    assert "manifest_id" in cohort and "T8" in cohort["manifest_id"]
    assert cohort["total_instances"] > 0 and len(cohort["instances"]) > 0
    first = cohort["instances"][0]
    assert "instance_id" in first and "dataset" in first


def test_product_release_record_points_at_the_t8_pilot_manifest() -> None:
    from pinocchio.version import MANIFEST_ANCHOR_IDENTIFIER
    from pinocchio_research.t8_lab.manifest_loader import ANCHOR_PILOT_MANIFEST_SHA256

    assert MANIFEST_ANCHOR_IDENTIFIER == ANCHOR_PILOT_MANIFEST_SHA256
