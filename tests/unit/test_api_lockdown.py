"""Security (v4.1): the v3 API without sign-in is off in the product, and no other site may read answers.

Found 10 Dec 2026: /api/assessments, /api/repositories/{id}/file, /api/gateway/fetch and the rest
needed no sign-in, so anyone who could reach the server could read every user's runs and the code
downloaded with the owner's GitHub token, and start runs; allow_origins=["*"] let any web page
open in the browser do the same.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from pinocchio.web.app import LEGACY_API_ENV, create_app, legacy_api_enabled

OLD_ROUTES = [
    ("get", "/api/assessments"),
    ("get", "/api/assessments/asm_x"),
    ("get", "/api/projects"),
    ("get", "/api/repositories"),
    ("get", "/api/repositories/repo_x/file?path=a.py"),
    ("post", "/api/gateway/fetch"),
    ("get", "/api/monitoring/settings"),
    ("get", "/api/system/health"),
]


@pytest.fixture
def product() -> TestClient:
    return TestClient(create_app(legacy_api=False))


@pytest.mark.parametrize(("method", "path"), OLD_ROUTES)
def test_old_api_is_gone_in_the_product(product: TestClient, method: str, path: str) -> None:
    assert getattr(product, method)(path).status_code in (404, 405)


def test_website_and_signed_in_api_still_work(product: TestClient) -> None:
    assert product.get("/").status_code == 200
    assert product.get("/api/portal/assessments").status_code == 401  # exists, needs sign-in


def test_no_cross_site_reading(product: TestClient) -> None:
    r = product.get("/", headers={"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in {k.lower() for k in r.headers}
    pre = product.options("/api/portal/assessments", headers={
        "Origin": "https://evil.example", "Access-Control-Request-Method": "GET"})
    assert "access-control-allow-origin" not in {k.lower() for k in pre.headers}


def test_switch(monkeypatch: pytest.MonkeyPatch) -> None:
    for value, expected in (("", False), ("0", False), ("1", True), ("yes", True)):
        monkeypatch.setenv(LEGACY_API_ENV, value)
        assert legacy_api_enabled() is expected
    assert TestClient(create_app(legacy_api=True)).get("/api/system/health").status_code == 200
