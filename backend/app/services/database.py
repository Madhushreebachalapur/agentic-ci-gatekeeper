"""SQLite persistence layer for projects, app state, and future workflow history."""

import logging
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


class DatabaseService:
    """Manages SQLite schema initialization and queries."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    @contextmanager
    def connection(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self.connection() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS projects (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    name TEXT NOT NULL,
                    root_path TEXT NOT NULL UNIQUE,
                    last_opened_at TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS app_state (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                -- Scaffolded for Phase 2+ multi-agent workflow persistence
                CREATE TABLE IF NOT EXISTS workflow_runs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    project_id INTEGER NOT NULL,
                    status TEXT NOT NULL,
                    decision TEXT,
                    summary_json TEXT,
                    created_at TEXT NOT NULL,
                    completed_at TEXT,
                    FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE
                );

                -- Phase 3 multi-agent analysis runs and findings
                CREATE TABLE IF NOT EXISTS analysis_runs (
                    run_id TEXT PRIMARY KEY,
                    project_root TEXT NOT NULL,
                    scope TEXT NOT NULL,
                    status TEXT NOT NULL,
                    started_at TEXT,
                    completed_at TEXT,
                    provider TEXT,
                    model TEXT,
                    summary_json TEXT,
                    agent_records_json TEXT,
                    errors_json TEXT
                );

                CREATE TABLE IF NOT EXISTS analysis_findings (
                    finding_id TEXT PRIMARY KEY,
                    run_id TEXT NOT NULL,
                    title TEXT NOT NULL,
                    category TEXT NOT NULL,
                    severity TEXT NOT NULL,
                    confidence TEXT NOT NULL,
                    status TEXT NOT NULL,
                    file_path TEXT NOT NULL,
                    line_start INTEGER,
                    line_end INTEGER,
                    line_verified INTEGER DEFAULT 0,
                    evidence TEXT,
                    description TEXT,
                    why_it_is_a_bug TEXT,
                    review_status TEXT,
                    reviewer_notes TEXT,
                    data_json TEXT NOT NULL,
                    FOREIGN KEY (run_id) REFERENCES analysis_runs(run_id) ON DELETE CASCADE
                );
                """
            )
        logger.info("SQLite database initialized at %s", self.db_path)

    def save_analysis_run(self, run: Any) -> None:
        import json
        with self.connection() as conn:
            conn.execute(
                """
                INSERT INTO analysis_runs (
                    run_id, project_root, scope, status, started_at, completed_at,
                    provider, model, summary_json, agent_records_json, errors_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(run_id) DO UPDATE SET
                    status = excluded.status,
                    completed_at = excluded.completed_at,
                    summary_json = excluded.summary_json,
                    agent_records_json = excluded.agent_records_json,
                    errors_json = excluded.errors_json
                """,
                (
                    run.run_id,
                    run.project_root,
                    run.scope,
                    run.status,
                    run.started_at.isoformat() if run.started_at else None,
                    run.completed_at.isoformat() if run.completed_at else None,
                    run.summary.provider,
                    run.summary.model,
                    json.dumps(run.summary.model_dump(), default=str),
                    json.dumps([r.model_dump() for r in run.agent_records], default=str),
                    json.dumps(run.errors),
                ),
            )
            # Insert findings
            acc = [(f, "accepted") for f in run.findings]
            rej = [(f, "rejected") for f in run.rejected_findings]
            all_findings = acc + rej
            for finding, status_tag in all_findings:
                conn.execute(
                    """
                    INSERT OR REPLACE INTO analysis_findings (
                        finding_id, run_id, title, category, severity, confidence,
                        status, file_path, line_start, line_end, line_verified,
                        evidence, description, why_it_is_a_bug, review_status, reviewer_notes,
                        data_json
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        finding.finding_id,
                        run.run_id,
                        finding.title,
                        finding.category,
                        finding.severity,
                        finding.confidence,
                        status_tag,
                        finding.file_path,
                        finding.line_start,
                        finding.line_end,
                        1 if finding.line_verified else 0,
                        finding.evidence,
                        finding.description,
                        finding.why_it_is_a_bug,
                        finding.review_status,
                        finding.reviewer_notes,
                        json.dumps(finding.model_dump(), default=str),
                    ),
                )

    def update_analysis_run(self, run_id: str, status: str, started_at: str | None = None) -> None:
        with self.connection() as conn:
            conn.execute(
                """
                UPDATE analysis_runs
                SET status = ?, started_at = COALESCE(?, started_at)
                WHERE run_id = ?
                """,
                (status, started_at, run_id),
            )

    def get_analysis_run(self, run_id: str) -> dict | None:
        import json
        with self.connection() as conn:
            row = conn.execute(
                "SELECT * FROM analysis_runs WHERE run_id = ?",
                (run_id,),
            ).fetchone()
            if not row:
                return None
            run_dict = dict(row)
            findings_rows = conn.execute(
                "SELECT * FROM analysis_findings WHERE run_id = ?",
                (run_id,),
            ).fetchall()
            findings = []
            rejected = []
            for fr in findings_rows:
                fdata = json.loads(fr["data_json"])
                if fr["status"] == "accepted":
                    findings.append(fdata)
                else:
                    rejected.append(fdata)
            run_dict["findings"] = findings
            run_dict["rejected_findings"] = rejected
            summary_raw = run_dict.get("summary_json")
            run_dict["summary"] = json.loads(summary_raw) if summary_raw else {}
            records_raw = run_dict.get("agent_records_json")
            run_dict["agent_records"] = json.loads(records_raw) if records_raw else []
            errors_raw = run_dict.get("errors_json")
            run_dict["errors"] = json.loads(errors_raw) if errors_raw else []
            return run_dict

    def list_analysis_runs(self, project_root: str, limit: int = 10) -> list[dict]:
        import json
        with self.connection() as conn:
            rows = conn.execute(
                """
                SELECT run_id, project_root, scope, status, started_at, completed_at,
                       provider, model, summary_json
                FROM analysis_runs
                WHERE project_root = ?
                ORDER BY started_at DESC
                LIMIT ?
                """,
                (project_root, limit),
            ).fetchall()
            results = []
            for r in rows:
                item = dict(r)
                if item.get("summary_json"):
                    item["summary"] = json.loads(item["summary_json"])
                results.append(item)
            return results

    def ping(self) -> bool:
        try:
            with self.connection() as conn:
                row = conn.execute("SELECT 1 AS ok").fetchone()
                return bool(row and row["ok"] == 1)
        except sqlite3.Error as exc:
            logger.error("SQLite ping failed: %s", exc)
            return False

    def upsert_project(self, name: str, root_path: str) -> dict:
        now = datetime.now(UTC).isoformat()
        with self.connection() as conn:
            existing = conn.execute(
                "SELECT id, name, root_path, last_opened_at, created_at "
                "FROM projects WHERE root_path = ?",
                (root_path,),
            ).fetchone()
            if existing:
                conn.execute(
                    "UPDATE projects SET name = ?, last_opened_at = ? WHERE id = ?",
                    (name, now, existing["id"]),
                )
                project_id = existing["id"]
            else:
                cursor = conn.execute(
                    "INSERT INTO projects (name, root_path, last_opened_at, created_at) "
                    "VALUES (?, ?, ?, ?)",
                    (name, root_path, now, now),
                )
                project_id = cursor.lastrowid

            conn.execute(
                """
                INSERT INTO app_state (key, value, updated_at)
                VALUES ('active_project_id', ?, ?)
                ON CONFLICT(key) DO UPDATE SET
                    value = excluded.value,
                    updated_at = excluded.updated_at
                """,
                (str(project_id), now),
            )
            row = conn.execute(
                "SELECT id, name, root_path, last_opened_at, created_at "
                "FROM projects WHERE id = ?",
                (project_id,),
            ).fetchone()
            assert row is not None
            return dict(row)

    def get_active_project_record(self) -> dict | None:
        with self.connection() as conn:
            state = conn.execute(
                "SELECT value FROM app_state WHERE key = 'active_project_id'"
            ).fetchone()
            if not state:
                return None
            row = conn.execute(
                "SELECT id, name, root_path, last_opened_at, created_at "
                "FROM projects WHERE id = ?",
                (int(state["value"]),),
            ).fetchone()
            return dict(row) if row else None

    def clear_active_project(self) -> None:
        with self.connection() as conn:
            conn.execute("DELETE FROM app_state WHERE key = 'active_project_id'")

    def list_recent_projects(self, limit: int = 10) -> list[dict]:
        with self.connection() as conn:
            rows = conn.execute(
                "SELECT id, name, root_path, last_opened_at, created_at "
                "FROM projects ORDER BY last_opened_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
            return [dict(row) for row in rows]

