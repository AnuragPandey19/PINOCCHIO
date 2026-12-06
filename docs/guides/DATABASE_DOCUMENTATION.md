# Database Documentation

## 1. Engine & Initialization
- **Engine:** SQLite via Python standard library `sqlite3` (`PINOCCHIO/src/pinocchio/storage/database.py`, `StorageEngine`).
- **Default Path:** `PINOCCHIO/data/pinocchio_app.db` (resolved relative to `StorageEngine` module root).
- **Concurrency & Safety:** Thread-safe `threading.RLock()`, `PRAGMA foreign_keys = ON`, and `PRAGMA journal_mode = WAL` enabled per connection.
- **Automatic Initialization:** `StorageEngine.get_instance().initialize()` runs in FastAPI `lifespan` (`app.py`) and creates all 8 tables if they do not exist.

## 2. Schema (8 Tables)
1. `projects`: `id (PK)`, `name`, `description`, `created_at`, `updated_at`, `repository_id`.
2. `repositories`: `id (PK)`, `name`, `source_type` (`upload`/`local`/`git`), `storage_path`, `file_count`, `total_bytes`, `languages_json`, `files_manifest_json`, `created_at`.
3. `assessments`: `id (PK)`, `project_id (FK -> projects ON DELETE SET NULL)`, `repository_id (FK -> repositories ON DELETE SET NULL)`, `title`, `issue_text`, `patch_diff`, `patch_hash`, `token_budget`, `config_name`, `status`, `verdict`, `confidence`, `p_correct`, `explanation`, `created_at`, `started_at`, `completed_at`, `duration_ms`, `cost_usd`, `error_message`.
4. `execution_traces`: `assessment_id (PK, FK -> assessments ON DELETE CASCADE)`, `stages_json`, `logs_json`, `current_stage`, `updated_at`.
5. `evidence_items`: `id (INTEGER PK AUTOINCREMENT)`, `assessment_id (FK -> assessments ON DELETE CASCADE)`, `chunk_id`, `file_path`, `symbol_name`, `start_line`, `end_line`, `content`, `category`, `score`, `is_protected`, `tokens`.
6. `token_metrics`: `assessment_id (PK, FK -> assessments ON DELETE CASCADE)`, `raw_tokens`, `retained_tokens`, `reduction_pct`, `budget`, `budget_exceeded`, `protected_chunks`.
7. `jury_opinions`: `id (INTEGER PK AUTOINCREMENT)`, `assessment_id (FK -> assessments ON DELETE CASCADE)`, `role`, `verdict_signal`, `confidence`, `reasoning_summary`, `claims_json`, `evidence_refs_json`.
8. `system_settings`: `key (PK)`, `value`, `updated_at`.

## 3. Backup & Reset
- **Backup:** Stop the backend (or checkpoint WAL) and copy `PINOCCHIO/data/pinocchio_app.db` (plus `-wal`/`-shm` if active).
- **Reset:** Stop the backend and delete `PINOCCHIO/data/pinocchio_app.db*`; the next startup or `setup_windows.ps1` / `setup_unix.sh` recreates an empty schema.
