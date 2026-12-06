"""Integration and contract tests for FastAPI API endpoints."""

import io
import zipfile
import pytest
from fastapi.testclient import TestClient

from token_optimizer.app.server import create_app

@pytest.fixture(scope="module")
def client():
    app = create_app()
    return TestClient(app)


def test_doctor_endpoint(client):
    """Verifies system diagnostics endpoint."""
    resp = client.get("/api/system/doctor")
    assert resp.status_code == 200
    data = resp.json()
    assert data["package_name"] in ("token_optimizer", "token-optimizer")
    assert "components" in data
    assert any("Python" in c["name"] for c in data["components"])


def test_playground_parse_endpoint(client):
    """Verifies AST parsing endpoint."""
    payload = {
        "content": "def calculate(a: int) -> int:\n    return a * 2\n",
        "filename": "calc.py",
        "language": "python",
    }
    resp = client.post("/api/playground/parse", json=payload)
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "PARSED_SUCCESSFULLY"
    assert "calculate" in data["functions"]
    assert data["tokens"] > 0


def test_playground_upload_valid_zip(client):
    """Verifies safe zip ingestion with valid source files."""
    bio = io.BytesIO()
    with zipfile.ZipFile(bio, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("main.py", "def main(): print('hello')\n")
        zf.writestr("src/util.py", "def util(): return 123\n")
    bio.seek(0)

    files = {"file": ("repo.zip", bio.getvalue(), "application/zip")}
    resp = client.post("/api/playground/upload-zip", files=files)
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "INGESTED_SUCCESSFULLY"
    assert data["files_count"] == 2
    assert "main.py" in data["files"]
    assert "src/util.py" in data["files"]


def test_playground_upload_traversal_rejected(client):
    """Verifies path traversal in ZIP archive is strictly rejected."""
    bio = io.BytesIO()
    with zipfile.ZipFile(bio, "w") as zf:
        zf.writestr("../../etc/passwd", "root:x:0:0:")
    bio.seek(0)

    files = {"file": ("malicious.zip", bio.getvalue(), "application/zip")}
    resp = client.post("/api/playground/upload-zip", files=files)
    assert resp.status_code == 400
    assert "traversal" in resp.json()["detail"].lower()


def test_playground_upload_drive_letter_rejected(client):
    """Verifies absolute Windows drive letter in ZIP entry is strictly rejected."""
    bio = io.BytesIO()
    with zipfile.ZipFile(bio, "w") as zf:
        info = zipfile.ZipInfo("C:evil.py")
        zf.writestr(info, "print('bad')")
    bio.seek(0)

    files = {"file": ("malicious_drive.zip", bio.getvalue(), "application/zip")}
    resp = client.post("/api/playground/upload-zip", files=files)
    assert resp.status_code == 400
    assert "drive path" in resp.json()["detail"].lower() or "traversal" in resp.json()["detail"].lower()


def test_playground_upload_symlink_rejected(client):
    """Verifies symlinks in ZIP archives are detected and rejected."""
    bio = io.BytesIO()
    with zipfile.ZipFile(bio, "w") as zf:
        info = zipfile.ZipInfo("symlink_target.py")
        # Unix mode for symlink: 0o120777
        info.external_attr = (0o120777) << 16
        zf.writestr(info, "/etc/shadow")
    bio.seek(0)

    files = {"file": ("symlink.zip", bio.getvalue(), "application/zip")}
    resp = client.post("/api/playground/upload-zip", files=files)
    assert resp.status_code == 400
    assert "symlinks are rejected" in resp.json()["detail"].lower()


def test_playground_upload_corrupt_zip(client):
    """Verifies corrupt zip file handling."""
    files = {"file": ("corrupt.zip", b"PK\x03\x04not-a-valid-zip", "application/zip")}
    resp = client.post("/api/playground/upload-zip", files=files)
    assert resp.status_code == 400
    assert "invalid or corrupt" in resp.json()["detail"].lower()


def test_playground_upload_nested_archive_rejected(client):
    """Verifies nested zip archives are strictly rejected for security."""
    bio = io.BytesIO()
    with zipfile.ZipFile(bio, "w") as zf:
        zf.writestr("nested.zip", b"PK\x03\x04dummy")
    bio.seek(0)
    files = {"file": ("repo_with_nested.zip", bio.getvalue(), "application/zip")}
    resp = client.post("/api/playground/upload-zip", files=files)
    assert resp.status_code == 400
    assert "nested archives are rejected" in resp.json()["detail"].lower()


def test_playground_source_length_limit_rejected(client):
    """Verifies source strings exceeding 10MB limit are rejected with HTTP 413."""
    oversized = "x = 1\n" * 2_000_000  # 12 MB
    resp = client.post("/api/playground/parse", json={"content": oversized, "filename": "huge.py"})
    assert resp.status_code == 413
    assert "exceeds maximum allowable length" in resp.json()["detail"].lower()


def test_benchmarks_run_endpoint(client):
    """Verifies benchmark execution comparing Knapsack DP and Greedy."""
    payload = {
        "budgets": [100, 300],
        "item_count": 20,
        "benchmark_type": "synthetic",
    }
    resp = client.post("/api/benchmarks/run", json=payload)
    assert resp.status_code == 200
    data = resp.json()
    assert len(data["comparisons"]) == 2
    for comp in data["comparisons"]:
        assert comp["budget"] in (100, 300)
        assert isinstance(comp["dp_tokens"], int)
        assert isinstance(comp["dp_dropped_tokens"], int)
        assert isinstance(comp["greedy_tokens"], int)
        assert isinstance(comp["greedy_dropped_tokens"], int)
        assert comp["dp_tokens"] <= comp["budget"]
        assert comp["greedy_tokens"] <= comp["budget"]
        assert comp["optimality_ratio"] <= 1.05


def test_test_center_suite_budget(client):
    """Verifies Test Center runs budget suite with non-zero collection."""
    resp = client.post("/api/tests/run", json={"suite": "budget"})
    assert resp.status_code == 200
    data = resp.json()
    assert data["total_collected"] > 0
    assert data["passed"] > 0
    assert data["failed"] == 0
    assert data["all_passed"] is True


def test_test_center_suite_parsers(client):
    """Verifies Test Center runs parsers suite."""
    resp = client.post("/api/tests/run", json={"suite": "parsers"})
    assert resp.status_code == 200
    data = resp.json()
    assert data["total_collected"] > 0
    assert data["all_passed"] is True


def test_test_center_suite_cli(client):
    """Verifies Test Center runs CLI suite."""
    resp = client.post("/api/tests/run", json={"suite": "cli"})
    assert resp.status_code == 200
    data = resp.json()
    assert data["total_collected"] > 0
    assert data["all_passed"] is True


def test_test_center_invalid_suite(client):
    """Verifies Test Center rejects unknown suites."""
    resp = client.post("/api/tests/run", json={"suite": "non_existent_suite_xyz"})
    assert resp.status_code == 400
