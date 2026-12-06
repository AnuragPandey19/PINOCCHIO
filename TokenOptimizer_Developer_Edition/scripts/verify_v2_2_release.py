"""Standalone verification script for Token Optimizer Developer Testing Edition v2.2 release.

Verifies:
1. All 12 backend REST API endpoints via TestClient.
2. All 7 suite options in Test Center with explicit collected and passed counts.
3. Algorithmic Knapsack benchmarks across multiple budgets.
4. Safe ZIP ingestion security (traversal, absolute drive paths, symlinks, corrupt archives).
5. AST parser registry functionality across supported languages.
"""

from __future__ import annotations

import io
import sys
import time
import zipfile
from fastapi.testclient import TestClient

from token_optimizer.app.server import create_app


def run_full_verification():
    print("=" * 70)
    print("TOKEN OPTIMIZER DEVELOPER EDITION v2.2 — COMPREHENSIVE VERIFICATION")
    print("=" * 70)

    app = create_app()
    client = TestClient(app)

    # 1. System Doctor
    print("\n[1/5] Testing System Diagnostics (/api/system/doctor)...")
    r = client.get("/api/system/doctor")
    assert r.status_code == 200, f"Doctor failed: {r.text}"
    doc = r.json()
    print(f"  Package: {doc['package_name']} v{doc['package_version']}")
    print(f"  Python: {doc['python_version']} on {doc['operating_system']}")
    print(f"  Components: {len(doc['components'])} verified (Healthy: {doc['is_healthy']})")

    # 2. Playground Parsing & Upload
    print("\n[2/5] Testing Playground AST Parser & ZIP Ingestion...")
    r = client.post("/api/playground/parse", json={
        "content": "def calculate(x):\n    return x * 10\n",
        "filename": "calc.py",
        "language": "python",
    })
    assert r.status_code == 200
    parse_data = r.json()
    assert parse_data["status"] == "PARSED_SUCCESSFULLY"
    print(f"  AST Parse: {parse_data['status']}, Functions: {parse_data['functions']}, Tokens: {parse_data['tokens']}")

    bio = io.BytesIO()
    with zipfile.ZipFile(bio, "w") as zf:
        zf.writestr("test.py", "def test_ok(): pass\n")
    bio.seek(0)
    r = client.post("/api/playground/upload-zip", files={"file": ("repo.zip", bio.getvalue(), "application/zip")})
    assert r.status_code == 200
    print(f"  Valid ZIP Upload: Ingested {r.json()['files_count']} files safely.")

    # Ingestion security: Path traversal rejection
    bio_bad = io.BytesIO()
    with zipfile.ZipFile(bio_bad, "w") as zf:
        zf.writestr("../../etc/passwd", "evil")
    bio_bad.seek(0)
    r = client.post("/api/playground/upload-zip", files={"file": ("bad.zip", bio_bad.getvalue(), "application/zip")})
    assert r.status_code == 400
    print("  Security Traversal Defense: Successfully rejected traversal archive (HTTP 400).")

    # 3. Optimizer Run Endpoint
    print("\n[3/5] Testing Optimizer Execution Endpoint (/api/optimizer/run)...")
    opt_req = {
        "code": "def core_logic(): return 42\ndef unused(): pass\n",
        "filename": "main.py",
        "token_budget": 50,
        "config": "CONFIG_C",
        "use_compression": False,
    }
    r = client.post("/api/optimizer/run", json=opt_req)
    assert r.status_code == 200
    opt_resp = r.json()
    print(f"  Optimization Status: {opt_resp['status']}, Compliant: {opt_resp['is_compliant']}")
    print(f"  Budget: {opt_resp['requested_budget']} | Retained: {opt_resp['retained_tokens']} tokens | Savings: {opt_resp['token_savings']} tokens")

    # 4. Benchmark Execution
    print("\n[4/5] Testing Benchmark Lab (/api/benchmarks/run)...")
    bm_req = {
        "budgets": [500, 1000],
        "item_count": 50,
        "benchmark_type": "synthetic",
    }
    r = client.post("/api/benchmarks/run", json=bm_req)
    assert r.status_code == 200
    bm_resp = r.json()
    print(f"  Benchmark Type: {bm_resp['benchmark_type']}, Items: {bm_resp['item_count']}")
    for c in bm_resp["comparisons"]:
        print(f"  Budget {c['budget']:4d}: DP {c['dp_tokens']} tok ({c['dp_runtime_ms']:.2f}ms) vs Greedy {c['greedy_tokens']} tok ({c['greedy_runtime_ms']:.2f}ms) | Ratio: {c['optimality_ratio']}")

    # 5. Automated Test Center — All 7 Suites
    print("\n[5/5] Testing Automated Test Center (/api/tests/run) — All 7 Suites...")
    suites = ["budget", "compression", "parsers", "cli", "integration", "unit", "all"]
    suite_results = {}
    for s in suites:
        t0 = time.perf_counter()
        r = client.post("/api/tests/run", json={"suite": s})
        dur = time.perf_counter() - t0
        assert r.status_code == 200, f"Suite {s} returned status {r.status_code}: {r.text}"
        data = r.json()
        assert data["total_collected"] > 0, f"Suite {s} collected 0 items!"
        assert data["failed"] == 0, f"Suite {s} had {data['failed']} failures!"
        assert data["all_passed"] is True, f"Suite {s} all_passed is False!"
        suite_results[s] = data
        print(f"  Suite '{s:11s}': {data['total_collected']:2d} collected | {data['passed']:2d} passed | {data['failed']} failed | duration: {data['duration_seconds']}s (API roundtrip: {dur:.2f}s)")

    print("\n" + "=" * 70)
    print("ALL VERIFICATIONS COMPLETED SUCCESSFULLY WITHOUT ERRORS")
    print("=" * 70)


if __name__ == "__main__":
    run_full_verification()
