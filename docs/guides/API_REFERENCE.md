# API Reference

All routes are served by FastAPI (`PINOCCHIO/src/pinocchio/api/app.py`) under `/api` (except SPA fallback `GET /{full_path:path}`). Interactive OpenAPI/Swagger documentation is available at `/docs`. No authentication is required in the local release.

## Projects (`/api/projects`)
- `POST /api/projects` (`201`): Create a project (`name`, `description`, `repository_id`).
- `GET /api/projects` (`200`): List all projects.
- `GET /api/projects/{project_id}` (`200` / `404`): Get project details.
- `PUT /api/projects/{project_id}` (`200` / `404`): Update project metadata.
- `DELETE /api/projects/{project_id}` (`204` / `404`): Delete project.

## Repositories (`/api/repositories`)
- `POST /api/repositories/upload` (`201`)
- `POST /api/repositories/upload-zip` (`201`)
- `POST /api/repositories/{project_id}/upload-zip` (`201`): Upload a `.zip` repository archive (`file` multipart form). Rejects unsafe path traversal; indexes files and language counts.
- `GET /api/repositories` (`200`): List uploaded repositories.
- `GET /api/repositories/{repo_id}` (`200` / `404`): Repository metadata.
- `GET /api/repositories/{repo_id}/tree` (`200` / `404`): File tree listing.
- `GET /api/repositories/{repo_id}/file?path=...` (`200` / `400` / `404`): Read file content (path-traversal protected).

## Assessments (`/api/assessments`)
- `POST /api/assessments` (`201`): Create an assessment (`title`, `patch_diff`, `token_budget`, `config_name`, `repository_id`, `project_id`, `issue_text`).
- `POST /api/assessments/{assessment_id}/execute` (`200` / `404`): Dispatch async background execution of Stages 1–8.
- `GET /api/assessments` (`200`): List assessments.
- `GET /api/assessments/{assessment_id}` (`200` / `404`): Detailed assessment status, verdict, confidence, and error message.
- `POST /api/assessments/{assessment_id}/cancel` (`200` / `404`): Cancel a running assessment.

## Execution & Evidence (`/api/assessments/{assessment_id}` and `/api/execution/{assessment_id}`)
- `GET .../trace` (`200` / `404`): Stage-by-stage execution trace and timestamped logs.
- `GET .../evidence` (`200`): Retained evidence chunks with file path, line span, protection flag, and token count.
- `GET .../token-metrics` and `GET .../metrics` (`200`): Raw candidate tokens, retained tokens, reduction percentage, budget, and protected count.
- `GET .../jury-opinions` and `GET .../jury` (`200`): Individual jury role opinions (`verdict_signal`, `confidence`, `reasoning_summary`).
- `GET .../verdict` (`200` / `404`): Final calibrated verdict (`ACCEPT`, `REJECT`, `ABSTAIN`), `p_correct`, and explanation.
- `GET .../events` (`200`, `text/event-stream`): Live SSE stream of `assessment_started`, `stage_update`, `pipeline_log`, `assessment_completed`, and `assessment_failed`.

## Evaluation Lab (`/api/evaluation`)
- `GET /api/evaluation/cohort` (`200`): Built-in benchmark cohort metadata.
- `POST /api/evaluation/run` (`200`): Execute cohort comparison (`CONFIG_C` vs `CONFIG_D`).

## Monitoring & Settings (`/api`)
- `GET /api/dashboard` (`200`): Aggregate counts and average reduction metrics.
- `GET /api/system/health` (`200`): System health, DB status, and runtime info.
- `GET /api/settings` (`200`): Read `system_settings`.
- `POST /api/settings` (`200`): Persist `system_settings`.

### Example Health Check
```bash
curl http://127.0.0.1:8000/api/system/health
```
