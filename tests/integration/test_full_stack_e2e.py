"""End-to-End System Validation for PINOCCHIO Full-Stack Platform.

Executes complete life-cycle validation:
1. Workspace Project creation
2. Repository ZIP archive ingestion with Zip-Slip defense audit
3. AST analysis & source navigation
4. Full 8-stage assessment execution under Token Knapsack optimization
5. 5-view jury deliberation, consensus synthesis, and selective verdict
6. Execution trace, logs, token metrics, and dashboard aggregation
7. T8 pilot benchmark cohort isolation verification
"""

import io
import zipfile
import pytest
from fastapi.testclient import TestClient

from pinocchio.web.app import create_app
from pinocchio.core.storage import StorageEngine


@pytest.fixture(scope="module")
def e2e_client(tmp_path_factory):
    temp_dir = tmp_path_factory.mktemp("pinocchio_e2e_data")
    db_path = str(temp_dir / "pinocchio_e2e.db")
    storage = StorageEngine(db_path=db_path)
    storage.initialize()
    StorageEngine._instance = storage

    app = create_app()
    with TestClient(app) as test_client:
        yield test_client


def test_full_stack_end_to_end_assessment_workflow(e2e_client: TestClient):
    print("\n[E2E] 1. Checking System Health & SPA...")
    spa_res = e2e_client.get("/")
    assert spa_res.status_code == 200
    assert "<!doctype html>" in spa_res.text.lower()

    health_res = e2e_client.get("/api/system/health")
    assert health_res.status_code == 200
    health = health_res.json()
    assert health["status"] == "healthy"
    assert health["database"]["wal_mode"] is True

    print("\n[E2E] 2. Creating Project Workspace...")
    proj_payload = {
        "name": "Commons-Math Numerical Verification",
        "description": "Validation of bug fixes for matrix dimension checks and division by zero.",
        "tags": ["apache", "math", "e2e"]
    }
    proj_res = e2e_client.post("/api/projects", json=proj_payload)
    assert proj_res.status_code == 201
    project = proj_res.json()
    project_id = project["id"]
    assert project["name"] == proj_payload["name"]

    print("\n[E2E] 3. Testing Zip-Slip Traversal Security Defense...")
    malicious_buf = io.BytesIO()
    with zipfile.ZipFile(malicious_buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("../../etc/shadow_escape", "root:x:0:0:malicious")
    malicious_buf.seek(0)
    zip_slip_res = e2e_client.post(
        f"/api/repositories/{project_id}/upload-zip",
        files={"file": ("malicious.zip", malicious_buf.getvalue(), "application/zip")}
    )
    assert zip_slip_res.status_code == 400
    assert "path traversal" in zip_slip_res.json()["detail"].lower()

    print("\n[E2E] 4. Ingesting Valid Repository Archive...")
    repo_buf = io.BytesIO()
    with zipfile.ZipFile(repo_buf, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(
            "src/main/java/org/apache/commons/math/linear/MatrixUtils.java",
            """package org.apache.commons.math.linear;
public class MatrixUtils {
    public static void checkRowIndex(int rows, int index) {
        if (index < 0 || index >= rows) {
            throw new IndexOutOfBoundsException("Row index out of range: " + index);
        }
    }
    public static double divide(double a, double b) {
        if (b == 0.0) {
            throw new IllegalArgumentException("Denominator cannot be zero");
        }
        return a / b;
    }
}
"""
        )
        zf.writestr(
            "src/test/java/org/apache/commons/math/linear/MatrixUtilsTest.java",
            """package org.apache.commons.math.linear;
public class MatrixUtilsTest {
    public void testCheckRowIndex() {
        MatrixUtils.checkRowIndex(5, 2);
    }
}
"""
        )
    repo_buf.seek(0)
    upload_res = e2e_client.post(
        f"/api/repositories/{project_id}/upload-zip",
        files={"file": ("commons-math.zip", repo_buf.getvalue(), "application/zip")}
    )
    assert upload_res.status_code == 201
    repo = upload_res.json()
    repo_id = repo["id"]
    assert repo["file_count"] == 2
    assert "java" in repo["languages"]

    print("\n[E2E] 5. Inspecting Repository Tree & Preview...")
    tree_res = e2e_client.get(f"/api/repositories/{repo_id}/tree")
    assert tree_res.status_code == 200
    tree_items = tree_res.json()
    assert len(tree_items) >= 2

    preview_res = e2e_client.get(
        f"/api/repositories/{repo_id}/file?path=src/main/java/org/apache/commons/math/linear/MatrixUtils.java"
    )
    assert preview_res.status_code == 200
    file_content = preview_res.json()
    assert "MatrixUtils" in file_content["content"]
    assert file_content["language"] == "java"

    print("\n[E2E] 6. Creating and Executing Patch Assessment...")
    candidate_patch = """--- a/src/main/java/org/apache/commons/math/linear/MatrixUtils.java
+++ b/src/main/java/org/apache/commons/math/linear/MatrixUtils.java
@@ -7,3 +7,6 @@
+    public static void checkColumnIndex(int cols, int index) {
+        if (index < 0 || index >= cols) {
+            throw new IndexOutOfBoundsException("Column index out of range: " + index);
+        }
+    }
"""
    asm_payload = {
        "project_id": project_id,
        "repository_id": repo_id,
        "title": "Add Missing Column Index Bounds Check",
        "issue_text": "MatrixUtils checks row index bounds but omits checkColumnIndex causing subtle IndexOutOfBoundsExceptions during block multiplication.",
        "patch_diff": candidate_patch,
        "token_budget": 2000,
        "config_name": "C_semantic_knapsack_lossless"
    }
    create_asm_res = e2e_client.post("/api/assessments", json=asm_payload)
    assert create_asm_res.status_code == 201
    asm = create_asm_res.json()
    assessment_id = asm["id"]
    assert asm["status"].lower() == "pending"

    # Trigger execution synchronously
    exec_res = e2e_client.post(f"/api/assessments/{assessment_id}/execute")
    assert exec_res.status_code == 200
    completed_asm = exec_res.json()
    assert completed_asm["status"].lower() == "completed"
    # v4: this test runs with no model configured. The four reviewers then fall back to fixed
    # rules, and a verdict built on rules is not a judgement of the patch: ABSTAIN, no score.
    assert completed_asm["verdict"] == "ABSTAIN"
    assert completed_asm["confidence"] == 0.0
    assert "model was not used for 4 of 4 reviewers" in completed_asm["explanation"]
    assert "no model configured" in completed_asm["explanation"]

    print("\n[E2E] 7. Inspecting 8-Stage Execution Trace...")
    trace_res = e2e_client.get(f"/api/execution/{assessment_id}/trace")
    assert trace_res.status_code == 200
    trace = trace_res.json()
    assert len(trace["stages"]) == 8
    stage_names = [s["name"] for s in trace["stages"]]
    assert stage_names == [
        "Input Validation & Patch Normalization",
        "Repository Analysis & AST Parsing",
        "Semantic Dependency Retrieval",
        "Token Budget Optimization & Knapsack",
        "Syntax-Aware Compression",
        "Evidence Jury Deliberation",
        "Selective Policy Decision",
        "Audit Trace Persistence"
    ]
    for s in trace["stages"]:
        assert s["status"] == "COMPLETED"
        assert s["duration_ms"] >= 0

    print("\n[E2E] 8. Verifying Token Budget & Knapsack Metrics...")
    metrics_res = e2e_client.get(f"/api/execution/{assessment_id}/metrics")
    assert metrics_res.status_code == 200
    metrics = metrics_res.json()
    assert metrics["budget"] == 2000
    assert metrics["retained_tokens"] <= metrics["budget"]
    assert metrics["budget_exceeded"] is False

    print("\n[E2E] 9. Verifying Extracted AST Evidence Items...")
    evidence_res = e2e_client.get(f"/api/execution/{assessment_id}/evidence")
    assert evidence_res.status_code == 200
    evidence = evidence_res.json()
    assert len(evidence) > 0
    assert all(item["tokens"] > 0 for item in evidence)

    print("\n[E2E] 10. Verifying 5 Jury Opinions & Consensus...")
    jury_res = e2e_client.get(f"/api/execution/{assessment_id}/jury")
    assert jury_res.status_code == 200
    jury_opinions = jury_res.json()
    assert len(jury_opinions) == 5
    roles = [o["role"] for o in jury_opinions]
    expected_roles = [
        "PATCH_INTENT",
        "CORRECTNESS",
        "OVERFITTING",
        "EDGE_CASE",
        "EVIDENCE_GROUNDING"
    ]
    for er in expected_roles:
        assert er in roles

    print("\n[E2E] 11. Verifying Verdict Synthesizer...")
    verdict_res = e2e_client.get(f"/api/execution/{assessment_id}/verdict")
    assert verdict_res.status_code == 200
    verdict_detail = verdict_res.json()
    assert verdict_detail["verdict"] in ["ACCEPT", "REJECT", "ABSTAIN"]
    assert len(verdict_detail["opinions"]) == 5
    assert len(verdict_detail["patch_hash"]) == 64  # SHA-256

    print("\n[E2E] 12. Verifying Real Dashboard Aggregations...")
    dash_res = e2e_client.get("/api/dashboard")
    assert dash_res.status_code == 200
    dash = dash_res.json()
    assert dash["total_assessments"] >= 1
    assert dash["project_count"] >= 1
    assert dash["repository_count"] >= 1
    assert dash["avg_tokens"] > 0
    assert len(dash["recent_assessments"]) >= 1

    print("\n[E2E] 13. Verifying Evaluation Lab T8 Pilot Cohort...")
    cohort_res = e2e_client.get("/api/evaluation/cohort")
    assert cohort_res.status_code == 200
    cohort = cohort_res.json()
    assert cohort["total_instances"] > 0
    assert "T8" in cohort["manifest_id"]

    print("\n[E2E] === Full Stack End-to-End Test PASSED Successfully! ===")
