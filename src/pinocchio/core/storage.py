"""PINOCCHIO Local Storage Engine.

Provides structured, thread-safe SQLite persistence for:
- Projects & Repositories
- Patch Assessments & Status Tracking
- Granular Execution Traces & Real-Time Logs
- Extracted Evidence Items & Provenance
- Multi-Perspective Jury Opinions
- Token Optimization Metrics
"""

from __future__ import annotations

import json
import os
import sqlite3
import threading
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Dict, Generator, List, Optional

from pinocchio.core.paths import data_dir

RESTART_MESSAGE = ("Stopped: the PINOCCHIO server restarted while this run was in progress. "
                   "Nothing is wrong with the pull request. Press Verify again.")


def _this_process() -> tuple[int, float]:
    """(pid, start time). The start time tells a live owner from a new process that got the same
    pid after a reboot (Windows reuses pids)."""
    import psutil

    return os.getpid(), psutil.Process().create_time()


def _alive(pid: int, started: float) -> bool:
    try:
        import psutil

        return abs(psutil.Process(pid).create_time() - started) < 1.0
    except Exception:  # noqa: BLE001 - gone, no access, or psutil missing: not a live owner
        return False


class StorageEngine:
    """Manages SQLite persistence with thread-safe connections and schema migrations."""

    _lock = threading.RLock()
    _instance: Optional[StorageEngine] = None

    @classmethod
    def get_instance(cls, db_path: Optional[Path | str] = None) -> StorageEngine:
        with cls._lock:
            if cls._instance is None or db_path is not None:
                cls._instance = cls(db_path=db_path)
            return cls._instance

    def initialize(self) -> None:
        self._init_db()

    def __init__(self, db_path: Optional[Path | str] = None) -> None:
        if db_path is None:
            base_dir = data_dir()
            base_dir.mkdir(parents=True, exist_ok=True)
            self.db_path = base_dir / "pinocchio_app.db"
        else:
            self.db_path = Path(db_path)
            self.db_path.parent.mkdir(parents=True, exist_ok=True)

        self._init_db()

    @contextmanager
    def connection(self) -> Generator[sqlite3.Connection, None, None]:
        conn = sqlite3.connect(str(self.db_path), timeout=30.0, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA journal_mode = WAL")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_db(self) -> None:
        with self._lock, self.connection() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS projects (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    description TEXT DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    repository_id TEXT
                );

                CREATE TABLE IF NOT EXISTS repositories (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    source_type TEXT NOT NULL, -- 'upload', 'local', 'git'
                    storage_path TEXT NOT NULL,
                    file_count INTEGER NOT NULL DEFAULT 0,
                    total_bytes INTEGER NOT NULL DEFAULT 0,
                    languages_json TEXT NOT NULL DEFAULT '{}',
                    files_manifest_json TEXT NOT NULL DEFAULT '[]',
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS assessments (
                    id TEXT PRIMARY KEY,
                    project_id TEXT,
                    repository_id TEXT,
                    title TEXT NOT NULL,
                    issue_text TEXT NOT NULL DEFAULT '',
                    patch_diff TEXT NOT NULL,
                    patch_hash TEXT NOT NULL,
                    token_budget INTEGER NOT NULL DEFAULT 2000,
                    config_name TEXT NOT NULL DEFAULT 'C_semantic_knapsack_lossless',
                    status TEXT NOT NULL DEFAULT 'PENDING', -- PENDING, RUNNING, COMPLETED, FAILED, CANCELLED
                    verdict TEXT, -- ACCEPT, REJECT, ABSTAIN
                    confidence REAL DEFAULT 0.0,
                    p_correct REAL DEFAULT 0.0,
                    explanation TEXT DEFAULT '',
                    created_at TEXT NOT NULL,
                    started_at TEXT,
                    completed_at TEXT,
                    duration_ms REAL DEFAULT 0.0,
                    cost_usd REAL DEFAULT 0.0,
                    error_message TEXT,
                    FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE SET NULL,
                    FOREIGN KEY (repository_id) REFERENCES repositories(id) ON DELETE SET NULL
                );

                CREATE TABLE IF NOT EXISTS execution_traces (
                    assessment_id TEXT PRIMARY KEY,
                    stages_json TEXT NOT NULL DEFAULT '[]',
                    logs_json TEXT NOT NULL DEFAULT '[]',
                    current_stage TEXT DEFAULT '',
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY (assessment_id) REFERENCES assessments(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS evidence_items (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    assessment_id TEXT NOT NULL,
                    chunk_id TEXT NOT NULL,
                    file_path TEXT NOT NULL,
                    symbol_name TEXT NOT NULL,
                    start_line INTEGER NOT NULL,
                    end_line INTEGER NOT NULL,
                    content TEXT NOT NULL,
                    category TEXT NOT NULL,
                    score REAL NOT NULL DEFAULT 0.0,
                    is_protected INTEGER NOT NULL DEFAULT 0,
                    tokens INTEGER NOT NULL DEFAULT 0,
                    FOREIGN KEY (assessment_id) REFERENCES assessments(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS token_metrics (
                    assessment_id TEXT PRIMARY KEY,
                    raw_tokens INTEGER NOT NULL DEFAULT 0,
                    retained_tokens INTEGER NOT NULL DEFAULT 0,
                    reduction_pct REAL NOT NULL DEFAULT 0.0,
                    budget INTEGER NOT NULL DEFAULT 0,
                    budget_exceeded INTEGER NOT NULL DEFAULT 0,
                    protected_chunks INTEGER NOT NULL DEFAULT 0,
                    FOREIGN KEY (assessment_id) REFERENCES assessments(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS jury_opinions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    assessment_id TEXT NOT NULL,
                    role TEXT NOT NULL,
                    verdict_signal TEXT NOT NULL,
                    confidence REAL NOT NULL DEFAULT 0.0,
                    reasoning_summary TEXT NOT NULL DEFAULT '',
                    claims_json TEXT NOT NULL DEFAULT '[]',
                    evidence_refs_json TEXT NOT NULL DEFAULT '[]',
                    FOREIGN KEY (assessment_id) REFERENCES assessments(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS system_settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                -- v4.1: which program is running each unfinished run, so a server that starts after
                -- a crash or restart can tell its predecessor's stranded runs from live ones
                -- (a `pinocchio verify` in a terminal uses the same database).
                CREATE TABLE IF NOT EXISTS run_owners (
                    assessment_id TEXT PRIMARY KEY,
                    pid INTEGER NOT NULL,
                    started REAL NOT NULL
                );
                """
            )

            # v3 migration: CI status for the jury. Older databases lack the column;
            # adding it keeps them usable. "UNKNOWN" unless real CI results were fetched.
            cols = {row[1] for row in conn.execute("PRAGMA table_info(assessments)")}
            if "ci_status" not in cols:
                conn.execute("ALTER TABLE assessments ADD COLUMN ci_status TEXT NOT NULL DEFAULT 'UNKNOWN'")

            # v4 migration: who answered for each juror. Runs saved before v4 keep NULL in these
            # columns, which means "not recorded" - never guessed.
            jcols = {row[1] for row in conn.execute("PRAGMA table_info(jury_opinions)")}
            for name, sql_type in (("is_fallback", "INTEGER"), ("model_name", "TEXT"), ("fallback_reason", "TEXT")):
                if name not in jcols:
                    conn.execute(f"ALTER TABLE jury_opinions ADD COLUMN {name} {sql_type}")

            # v4 migration: which decision rule gave the verdict, and the number it looked at.
            # NULL for runs saved before v4 (they all used the 0.40/0.70 support-share thresholds).
            acols = {row[1] for row in conn.execute("PRAGMA table_info(assessments)")}
            for name, sql_type in (("decision_rule", "TEXT"), ("rule_score", "REAL")):
                if name not in acols:
                    conn.execute(f"ALTER TABLE assessments ADD COLUMN {name} {sql_type}")

    # -------------------------------------------------------------------------
    # Project Operations
    # -------------------------------------------------------------------------
    def create_project(self, project_id: str, name: str, description: str = "", repo_id: Optional[str] = None) -> Dict[str, Any]:
        now = datetime.now(UTC).isoformat()
        with self.connection() as conn:
            conn.execute(
                """
                INSERT INTO projects (id, name, description, created_at, updated_at, repository_id)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (project_id, name, description, now, now, repo_id),
            )
        return self.get_project(project_id)  # type: ignore

    def get_project(self, project_id: str) -> Optional[Dict[str, Any]]:
        with self.connection() as conn:
            row = conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
            if not row:
                return None
            return dict(row)

    def list_projects(self) -> List[Dict[str, Any]]:
        with self.connection() as conn:
            rows = conn.execute("SELECT * FROM projects ORDER BY created_at DESC").fetchall()
            return [dict(r) for r in rows]

    def update_project(
        self,
        project_id: str,
        name: Optional[str] = None,
        description: Optional[str] = None,
        repo_id: Optional[str] = None,
    ) -> Optional[Dict[str, Any]]:
        now = datetime.now(UTC).isoformat()
        with self.connection() as conn:
            proj = self.get_project(project_id)
            if not proj:
                return None
            new_name = name if name is not None else proj["name"]
            new_desc = description if description is not None else proj["description"]
            new_repo = repo_id if repo_id is not None else proj.get("repository_id")
            conn.execute(
                """
                UPDATE projects
                SET name = ?, description = ?, repository_id = ?, updated_at = ?
                WHERE id = ?
                """,
                (new_name, new_desc, new_repo, now, project_id),
            )
        return self.get_project(project_id)

    def delete_project(self, project_id: str) -> bool:
        with self.connection() as conn:
            cur = conn.execute("DELETE FROM projects WHERE id = ?", (project_id,))
            return cur.rowcount > 0

    # -------------------------------------------------------------------------
    # Repository Operations
    # -------------------------------------------------------------------------
    def create_repository(
        self,
        repo_id: str,
        name: str,
        source_type: str,
        storage_path: str,
        file_count: int,
        total_bytes: int,
        languages: Dict[str, int],
        files_manifest: List[str],
    ) -> Dict[str, Any]:
        now = datetime.now(UTC).isoformat()
        with self.connection() as conn:
            conn.execute(
                """
                INSERT INTO repositories (
                    id, name, source_type, storage_path, file_count, total_bytes,
                    languages_json, files_manifest_json, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    repo_id,
                    name,
                    source_type,
                    storage_path,
                    file_count,
                    total_bytes,
                    json.dumps(languages),
                    json.dumps(files_manifest),
                    now,
                ),
            )
        return self.get_repository(repo_id)  # type: ignore

    def get_repository(self, repo_id: str) -> Optional[Dict[str, Any]]:
        with self.connection() as conn:
            row = conn.execute("SELECT * FROM repositories WHERE id = ?", (repo_id,)).fetchone()
            if not row:
                return None
            d = dict(row)
            d["languages"] = json.loads(d.pop("languages_json", "{}"))
            d["files_manifest"] = json.loads(d.pop("files_manifest_json", "[]"))
            return d

    def list_repositories(self) -> List[Dict[str, Any]]:
        with self.connection() as conn:
            rows = conn.execute("SELECT * FROM repositories ORDER BY created_at DESC").fetchall()
            res = []
            for r in rows:
                d = dict(r)
                d["languages"] = json.loads(d.pop("languages_json", "{}"))
                d["files_manifest"] = json.loads(d.pop("files_manifest_json", "[]"))
                res.append(d)
            return res

    # -------------------------------------------------------------------------
    # Assessment Operations
    # -------------------------------------------------------------------------
    def create_assessment(
        self,
        assessment_id: str,
        title: str,
        patch_diff: str,
        patch_hash: str,
        project_id: Optional[str] = None,
        repository_id: Optional[str] = None,
        issue_text: str = "",
        token_budget: int = 2000,
        config_name: str = "C_semantic_knapsack_lossless",
        ci_status: str = "UNKNOWN",
    ) -> Dict[str, Any]:
        now = datetime.now(UTC).isoformat()
        with self.connection() as conn:
            conn.execute(
                """
                INSERT INTO assessments (
                    id, project_id, repository_id, title, issue_text, patch_diff,
                    patch_hash, token_budget, config_name, status, created_at, ci_status
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'PENDING', ?, ?)
                """,
                (
                    assessment_id,
                    project_id,
                    repository_id,
                    title,
                    issue_text,
                    patch_diff,
                    patch_hash,
                    token_budget,
                    config_name,
                    now,
                    ci_status,
                ),
            )
            # Initialize empty execution trace
            conn.execute(
                """
                INSERT INTO execution_traces (assessment_id, stages_json, logs_json, current_stage, updated_at)
                VALUES (?, '[]', '[]', 'INITIALIZED', ?)
                """,
                (assessment_id, now),
            )
            self._claim(conn, assessment_id)
        return self.get_assessment(assessment_id)  # type: ignore

    @staticmethod
    def _claim(conn: sqlite3.Connection, assessment_id: str) -> None:
        pid, started = _this_process()
        conn.execute("INSERT OR REPLACE INTO run_owners VALUES (?, ?, ?)", (assessment_id, pid, started))

    def fail_orphaned_runs(self) -> int:
        """Marks FAILED every PENDING or RUNNING run whose program is gone. Returns how many.

        Called when the server starts: a run left unfinished by a crash, a restart or a closed
        window would otherwise show \"Running\" forever and count against its owner's run limit.
        A run owned by a live program (another server, or `pinocchio verify` in a terminal) stays.
        Runs saved before v4.1 have no owner recorded and are treated as stranded.
        """
        now = datetime.now(UTC).isoformat()
        with self.connection() as conn:
            rows = conn.execute(
                "SELECT a.id, o.pid, o.started FROM assessments a LEFT JOIN run_owners o ON o.assessment_id = a.id "
                "WHERE a.status IN ('PENDING', 'RUNNING')").fetchall()
            stranded = [r["id"] for r in rows if r["pid"] is None or not _alive(r["pid"], r["started"])]
            for run_id in stranded:
                conn.execute("UPDATE assessments SET status = 'FAILED', completed_at = ?, error_message = ? WHERE id = ?",
                             (now, RESTART_MESSAGE, run_id))
                conn.execute("DELETE FROM run_owners WHERE assessment_id = ?", (run_id,))
        return len(stranded)

    def update_assessment_status(
        self,
        assessment_id: str,
        status: str,
        verdict: Optional[str] = None,
        confidence: Optional[float] = None,
        p_correct: Optional[float] = None,
        explanation: Optional[str] = None,
        duration_ms: Optional[float] = None,
        cost_usd: Optional[float] = None,
        error_message: Optional[str] = None,
        decision_rule: Optional[str] = None,
        rule_score: Optional[float] = None,
    ) -> None:
        now = datetime.now(UTC).isoformat()
        with self.connection() as conn:
            updates = ["status = ?", "updated_at = ?"] if False else ["status = ?"]
            params: List[Any] = [status]

            if status == "RUNNING":
                updates.append("started_at = ?")
                params.append(now)
            elif status in ("COMPLETED", "FAILED", "CANCELLED"):
                updates.append("completed_at = ?")
                params.append(now)

            if verdict is not None:
                updates.append("verdict = ?")
                params.append(verdict)
            if confidence is not None:
                updates.append("confidence = ?")
                params.append(confidence)
            if p_correct is not None:
                updates.append("p_correct = ?")
                params.append(p_correct)
            if explanation is not None:
                updates.append("explanation = ?")
                params.append(explanation)
            if decision_rule is not None:
                updates.append("decision_rule = ?")
                params.append(decision_rule)
            if rule_score is not None:
                updates.append("rule_score = ?")
                params.append(rule_score)
            if duration_ms is not None:
                updates.append("duration_ms = ?")
                params.append(duration_ms)
            if cost_usd is not None:
                updates.append("cost_usd = ?")
                params.append(cost_usd)
            if error_message is not None:
                updates.append("error_message = ?")
                params.append(error_message)

            params.append(assessment_id)
            query = f"UPDATE assessments SET {', '.join(updates)} WHERE id = ?"
            conn.execute(query, params)
            if status == "RUNNING":  # this program is the one running it now
                self._claim(conn, assessment_id)
            elif status in ("COMPLETED", "FAILED", "CANCELLED"):
                conn.execute("DELETE FROM run_owners WHERE assessment_id = ?", (assessment_id,))

    def get_assessment(self, assessment_id: str) -> Optional[Dict[str, Any]]:
        with self.connection() as conn:
            row = conn.execute("SELECT * FROM assessments WHERE id = ?", (assessment_id,)).fetchone()
            if not row:
                return None
            return dict(row)

    def list_assessments(self, limit: int = 50, offset: int = 0) -> List[Dict[str, Any]]:
        with self.connection() as conn:
            rows = conn.execute(
                "SELECT * FROM assessments ORDER BY created_at DESC LIMIT ? OFFSET ?",
                (limit, offset),
            ).fetchall()
            return [dict(r) for r in rows]

    # -------------------------------------------------------------------------
    # Execution Trace & Logs Operations
    # -------------------------------------------------------------------------
    def update_execution_trace(
        self,
        assessment_id: str,
        stages: List[Dict[str, Any]],
        logs: List[str],
        current_stage: str = "",
    ) -> None:
        now = datetime.now(UTC).isoformat()
        with self.connection() as conn:
            conn.execute(
                """
                INSERT INTO execution_traces (assessment_id, stages_json, logs_json, current_stage, updated_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(assessment_id) DO UPDATE SET
                    stages_json = excluded.stages_json,
                    logs_json = excluded.logs_json,
                    current_stage = excluded.current_stage,
                    updated_at = excluded.updated_at
                """,
                (assessment_id, json.dumps(stages), json.dumps(logs), current_stage, now),
            )

    def get_execution_trace(self, assessment_id: str) -> Optional[Dict[str, Any]]:
        with self.connection() as conn:
            row = conn.execute("SELECT * FROM execution_traces WHERE assessment_id = ?", (assessment_id,)).fetchone()
            if not row:
                return None
            d = dict(row)
            d["stages"] = json.loads(d.pop("stages_json", "[]"))
            d["logs"] = json.loads(d.pop("logs_json", "[]"))
            return d

    # -------------------------------------------------------------------------
    # Evidence & Metrics Operations
    # -------------------------------------------------------------------------
    def store_evidence_items(self, assessment_id: str, items: List[Dict[str, Any]]) -> None:
        with self.connection() as conn:
            conn.execute("DELETE FROM evidence_items WHERE assessment_id = ?", (assessment_id,))
            for item in items:
                conn.execute(
                    """
                    INSERT INTO evidence_items (
                        assessment_id, chunk_id, file_path, symbol_name, start_line,
                        end_line, content, category, score, is_protected, tokens
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        assessment_id,
                        item.get("chunk_id", ""),
                        item.get("file_path", ""),
                        item.get("symbol_name", ""),
                        item.get("start_line", 1),
                        item.get("end_line", 1),
                        item.get("content", ""),
                        item.get("category", "auxiliary"),
                        item.get("score", 0.0),
                        1 if item.get("is_protected", False) else 0,
                        item.get("tokens", 0),
                    ),
                )

    def get_evidence_items(self, assessment_id: str) -> List[Dict[str, Any]]:
        with self.connection() as conn:
            rows = conn.execute(
                "SELECT * FROM evidence_items WHERE assessment_id = ? ORDER BY score DESC",
                (assessment_id,),
            ).fetchall()
            items = []
            for r in rows:
                d = dict(r)
                d["is_protected"] = bool(d["is_protected"])
                items.append(d)
            return items

    def store_token_metrics(
        self,
        assessment_id: str,
        raw_tokens: int,
        retained_tokens: int,
        reduction_pct: float,
        budget: int,
        budget_exceeded: bool,
        protected_chunks: int,
    ) -> None:
        with self.connection() as conn:
            conn.execute(
                """
                INSERT INTO token_metrics (
                    assessment_id, raw_tokens, retained_tokens, reduction_pct,
                    budget, budget_exceeded, protected_chunks
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(assessment_id) DO UPDATE SET
                    raw_tokens = excluded.raw_tokens,
                    retained_tokens = excluded.retained_tokens,
                    reduction_pct = excluded.reduction_pct,
                    budget = excluded.budget,
                    budget_exceeded = excluded.budget_exceeded,
                    protected_chunks = excluded.protected_chunks
                """,
                (
                    assessment_id,
                    raw_tokens,
                    retained_tokens,
                    reduction_pct,
                    budget,
                    1 if budget_exceeded else 0,
                    protected_chunks,
                ),
            )

    def get_token_metrics(self, assessment_id: str) -> Optional[Dict[str, Any]]:
        with self.connection() as conn:
            row = conn.execute("SELECT * FROM token_metrics WHERE assessment_id = ?", (assessment_id,)).fetchone()
            if not row:
                return None
            d = dict(row)
            d["budget_exceeded"] = bool(d["budget_exceeded"])
            return d

    def store_jury_opinions(self, assessment_id: str, opinions: List[Dict[str, Any]]) -> None:
        with self.connection() as conn:
            conn.execute("DELETE FROM jury_opinions WHERE assessment_id = ?", (assessment_id,))
            for op in opinions:
                conn.execute(
                    """
                    INSERT INTO jury_opinions (
                        assessment_id, role, verdict_signal, confidence,
                        reasoning_summary, claims_json, evidence_refs_json,
                        is_fallback, model_name, fallback_reason
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        assessment_id,
                        op.get("role", "UNKNOWN"),
                        op.get("verdict_signal", "UNCERTAIN"),
                        op.get("confidence", 0.5),
                        op.get("reasoning_summary", ""),
                        json.dumps(op.get("claims", [])),
                        json.dumps(op.get("evidence_refs", [])),
                        int(bool(op.get("is_fallback", False))),
                        op.get("model_name", ""),
                        op.get("fallback_reason", ""),
                    ),
                )

    def get_jury_opinions(self, assessment_id: str) -> List[Dict[str, Any]]:
        with self.connection() as conn:
            rows = conn.execute("SELECT * FROM jury_opinions WHERE assessment_id = ?", (assessment_id,)).fetchall()
            ops = []
            for r in rows:
                d = dict(r)
                d["claims"] = json.loads(d.pop("claims_json", "[]"))
                d["evidence_refs"] = json.loads(d.pop("evidence_refs_json", "[]"))
                ops.append(d)
            return ops

    # -------------------------------------------------------------------------
    # Dashboard Aggregations (Computed strictly from real stored data)
    # -------------------------------------------------------------------------
    def get_dashboard_summary(self) -> Dict[str, Any]:
        with self.connection() as conn:
            # Counts
            total = conn.execute("SELECT COUNT(*) FROM assessments").fetchone()[0]
            accepts = conn.execute("SELECT COUNT(*) FROM assessments WHERE verdict = 'ACCEPT'").fetchone()[0]
            rejects = conn.execute("SELECT COUNT(*) FROM assessments WHERE verdict = 'REJECT'").fetchone()[0]
            abstains = conn.execute("SELECT COUNT(*) FROM assessments WHERE verdict = 'ABSTAIN'").fetchone()[0]
            projects_count = conn.execute("SELECT COUNT(*) FROM projects").fetchone()[0]
            repos_count = conn.execute("SELECT COUNT(*) FROM repositories").fetchone()[0]

            # Averages
            avg_conf = conn.execute("SELECT AVG(confidence) FROM assessments WHERE status = 'COMPLETED'").fetchone()[0] or 0.0
            avg_dur = conn.execute("SELECT AVG(duration_ms) FROM assessments WHERE status = 'COMPLETED'").fetchone()[0] or 0.0
            avg_tokens = conn.execute("SELECT AVG(retained_tokens) FROM token_metrics").fetchone()[0] or 0.0

            # Recent assessments
            recent_rows = conn.execute(
                "SELECT id, title, status, verdict, confidence, created_at, duration_ms FROM assessments ORDER BY created_at DESC LIMIT 5"
            ).fetchall()
            recent = [dict(r) for r in recent_rows]

            return {
                "total_assessments": total,
                "accept_count": accepts,
                "reject_count": rejects,
                "abstain_count": abstains,
                "project_count": projects_count,
                "repository_count": repos_count,
                "avg_confidence": round(float(avg_conf), 3),
                "avg_duration_ms": round(float(avg_dur), 1),
                "avg_tokens": round(float(avg_tokens), 1),
                "recent_assessments": recent,
            }

    # -------------------------------------------------------------------------
    # System Settings
    # -------------------------------------------------------------------------
    def get_setting(self, key: str, default: Optional[str] = None) -> Optional[str]:
        with self.connection() as conn:
            row = conn.execute("SELECT value FROM system_settings WHERE key = ?", (key,)).fetchone()
            return row[0] if row else default

    def set_setting(self, key: str, value: str) -> None:
        now = datetime.now(UTC).isoformat()
        with self.connection() as conn:
            conn.execute(
                """
                INSERT INTO system_settings (key, value, updated_at)
                VALUES (?, ?, ?)
                ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at
                """,
                (key, value, now)
            )

    def get_all_settings(self) -> Dict[str, str]:
        with self.connection() as conn:
            rows = conn.execute("SELECT key, value FROM system_settings").fetchall()
            return {r[0]: r[1] for r in rows}

