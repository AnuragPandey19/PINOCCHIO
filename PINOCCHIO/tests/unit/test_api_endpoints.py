"""Unit and Integration tests for PINOCCHIO Full-Stack API and Security Defenses."""

import io
import os
import zipfile
import pytest
from fastapi.testclient import TestClient

from pinocchio.api.app import create_app
from pinocchio.storage.database import StorageEngine

@pytest.fixture(scope="module")
def client(tmp_path_factory):
    # Setup test database in temporary directory
    temp_dir = tmp_path_factory.mktemp("pinocchio_test_data")
    db_path = str(temp_dir / "test_api.db")
    storage = StorageEngine(db_path=db_path)
    storage.initialize()
    StorageEngine._instance = storage
    
    app = create_app()
    with TestClient(app) as test_client:
        yield test_client

def test_health_endpoint(client: TestClient):
    response = client.get("/api/system/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "healthy"
    assert "version" in data
    assert "database" in data
    assert data["database"]["wal_mode"] is True

def test_settings_endpoints(client: TestClient):
    # Read default settings
    response = client.get("/api/settings")
    assert response.status_code == 200
    data = response.json()
    assert data["default_token_budget"] == 2000
    assert data["default_optimizer_config"] == "config_c"

    # Update settings
    update_payload = {
        "default_token_budget": 1500,
        "default_optimizer_config": "config_b",
        "theme": "dark"
    }
    update_res = client.post("/api/settings", json=update_payload)
    assert update_res.status_code == 200
    updated = update_res.json()
    assert updated["default_token_budget"] == 1500
    assert updated["default_optimizer_config"] == "config_b"

def test_project_lifecycle(client: TestClient):
    # 1. Create project
    payload = {
        "name": "Commons-Lang Patch Audit",
        "description": "Validation of bug fixes for Apache Commons Lang",
        "tags": ["apache", "commons-lang", "pilot"]
    }
    create_res = client.post("/api/projects", json=payload)
    assert create_res.status_code == 201
    proj = create_res.json()
    project_id = proj["id"]
    assert proj["name"] == payload["name"]
    assert proj["tags"] == payload["tags"]

    # 2. Get project by ID
    get_res = client.get(f"/api/projects/{project_id}")
    assert get_res.status_code == 200
    assert get_res.json()["id"] == project_id

    # 3. List projects
    list_res = client.get("/api/projects")
    assert list_res.status_code == 200
    projects_list = list_res.json()
    assert any(p["id"] == project_id for p in projects_list)

    # 4. Update project
    update_res = client.put(f"/api/projects/{project_id}", json={"name": "Commons-Lang Updated"})
    assert update_res.status_code == 200
    assert update_res.json()["name"] == "Commons-Lang Updated"

def test_zip_slip_security_prevention(client: TestClient):
    """Test that malicious ZIP files containing path traversal (../../) are rejected."""
    # Create project first
    proj_res = client.post("/api/projects", json={"name": "Zip Slip Security Test"})
    proj_id = proj_res.json()["id"]

    # Build malicious ZIP containing a path traversal filename
    zip_buffer = io.BytesIO()
    with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zip_file:
        zip_file.writestr("../../etc/malicious_passwd", "root:x:0:0:root")
    zip_buffer.seek(0)

    files = {"file": ("malicious.zip", zip_buffer.getvalue(), "application/zip")}
    response = client.post(f"/api/repositories/{proj_id}/upload-zip", files=files)
    
    # Must fail with 400 Bad Request due to Zip-Slip security check
    assert response.status_code == 400
    detail = response.json()["detail"].lower()
    assert "zip-slip" in detail or "path traversal" in detail

def test_valid_repository_upload_and_tree(client: TestClient):
    """Test legitimate repository archive upload, tree traversal, and content preview."""
    proj_res = client.post("/api/projects", json={"name": "Valid Repo Test"})
    proj_id = proj_res.json()["id"]

    # Build valid ZIP
    zip_buffer = io.BytesIO()
    with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zip_file:
        zip_file.writestr("src/Main.java", "public class Main { public static void main(String[] args) {} }")
        zip_file.writestr("src/utils/Helper.java", "public class Helper { public int add(int a, int b) { return a + b; } }")
        zip_file.writestr("README.md", "# Test Project")
    zip_buffer.seek(0)

    files = {"file": ("repo.zip", zip_buffer.getvalue(), "application/zip")}
    upload_res = client.post(f"/api/repositories/{proj_id}/upload-zip", files=files)
    assert upload_res.status_code == 201
    repo = upload_res.json()
    repo_id = repo["id"]
    assert repo["file_count"] == 3

    # Inspect tree
    tree_res = client.get(f"/api/repositories/{repo_id}/tree")
    assert tree_res.status_code == 200
    tree = tree_res.json()
    assert len(tree) > 0

    # Preview file
    preview_res = client.get(f"/api/repositories/{repo_id}/file?path=src/Main.java")
    assert preview_res.status_code == 200
    file_info = preview_res.json()
    assert "public class Main" in file_info["content"]
    assert file_info["language"] == "java"

def test_assessment_creation_and_execution_lifecycle(client: TestClient):
    """Test full assessment creation, execution service, trace recording, and verdict calculation."""
    # 1. Create project & repo
    proj_res = client.post("/api/projects", json={"name": "End-to-End Assessment Test"})
    proj_id = proj_res.json()["id"]

    zip_buffer = io.BytesIO()
    with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zip_file:
        zip_file.writestr("src/Calculator.java", """
package com.example;
public class Calculator {
    public int divide(int a, int b) {
        return a / b;
    }
}
""")
    zip_buffer.seek(0)
    upload_res = client.post(f"/api/repositories/{proj_id}/upload-zip", files={"file": ("calc.zip", zip_buffer.getvalue(), "application/zip")})
    repo_id = upload_res.json()["id"]

    # 2. Create assessment
    patch_diff = """--- a/src/Calculator.java
+++ b/src/Calculator.java
@@ -3,3 +3,6 @@
+        if (b == 0) {
+            throw new IllegalArgumentException("Division by zero");
+        }
         return a / b;
"""
    assessment_payload = {
        "project_id": proj_id,
        "repository_id": repo_id,
        "name": "Division by Zero Bug Fix",
        "bug_description": "Prevent ArithmeticException when denominator is 0 by validating input and throwing IllegalArgumentException.",
        "patch_diff": patch_diff,
        "target_file_path": "src/Calculator.java",
        "token_budget": 2000,
        "optimizer_config": "config_c"
    }

    create_res = client.post("/api/assessments", json=assessment_payload)
    assert create_res.status_code == 201
    assessment = create_res.json()
    assessment_id = assessment["id"]
    assert assessment["status"].lower() == "pending"

    # 3. Trigger execution synchronously via test client
    run_res = client.post(f"/api/assessments/{assessment_id}/execute")
    assert run_res.status_code == 200
    executed_assessment = run_res.json()
    assert executed_assessment["status"].lower() == "completed"
    assert executed_assessment["verdict"] in ["ACCEPT", "REJECT", "ABSTAIN"]
    assert executed_assessment["confidence"] is not None

    # 4. Verify Execution Trace
    trace_res = client.get(f"/api/execution/{assessment_id}/trace")
    assert trace_res.status_code == 200
    trace_data = trace_res.json()
    stages = trace_data["stages"]
    assert len(stages) >= 8  # 8 stages executed
    stage_names = [t["name"] for t in stages]
    assert "Repository Analysis & AST Parsing" in stage_names
    assert "Token Budget Optimization & Knapsack" in stage_names
    assert "Evidence Jury Deliberation" in stage_names
    assert "Selective Policy Decision" in stage_names

    # 5. Verify Token Metrics
    metrics_res = client.get(f"/api/execution/{assessment_id}/metrics")
    assert metrics_res.status_code == 200
    metrics = metrics_res.json()
    assert metrics["budget_allocated"] == 2000
    assert metrics["retained_tokens"] <= metrics["budget_allocated"]

    # 6. Verify Evidence Items
    evidence_res = client.get(f"/api/execution/{assessment_id}/evidence")
    assert evidence_res.status_code == 200
    evidence = evidence_res.json()
    assert len(evidence) > 0
    assert all("evidence_type" in item for item in evidence)

    # 7. Verify Jury Opinions
    jury_res = client.get(f"/api/execution/{assessment_id}/jury")
    assert jury_res.status_code == 200
    jury_opinions = jury_res.json()
    assert len(jury_opinions) == 5  # 5 jury roles
    roles = [j["role"] for j in jury_opinions]
    assert any("intent" in r.lower() for r in roles)
    assert any("overfitting" in r.lower() for r in roles)

    # 8. Verify Dashboard Aggregations
    dash_res = client.get("/api/dashboard")
    assert dash_res.status_code == 200
    dash_data = dash_res.json()
    assert dash_data["total_assessments"] >= 1

def test_evaluation_cohort_inspection(client: TestClient):
    """Test T8 Pilot Cohort inspection endpoint."""
    cohort_res = client.get("/api/evaluation/cohort")
    assert cohort_res.status_code == 200
    cohort = cohort_res.json()
    assert "manifest_id" in cohort
    assert cohort["total_instances"] > 0
    assert len(cohort["instances"]) > 0
    first_instance = cohort["instances"][0]
    assert "instance_id" in first_instance
    assert "dataset" in first_instance
