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

                -- Phase 4 Risk Assessments, HITL Approvals, and Append-Only Audit Trail
                CREATE TABLE IF NOT EXISTS risk_assessments (
                    finding_id TEXT PRIMARY KEY,
                    run_id TEXT NOT NULL,
                    risk_score INTEGER NOT NULL,
                    risk_level TEXT NOT NULL,
                    rules_version TEXT NOT NULL,
                    policy_outcome TEXT NOT NULL,
                    policy_reason TEXT NOT NULL,
                    hard_block INTEGER NOT NULL DEFAULT 0,
                    assessment_json TEXT NOT NULL,
                    policy_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (run_id) REFERENCES analysis_runs(run_id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS approval_decisions (
                    decision_id TEXT PRIMARY KEY,
                    finding_id TEXT NOT NULL UNIQUE,
                    run_id TEXT NOT NULL,
                    fingerprint TEXT NOT NULL,
                    state TEXT NOT NULL,
                    decision TEXT,
                    comment TEXT NOT NULL DEFAULT '',
                    reviewer_identity TEXT NOT NULL,
                    risk_score INTEGER NOT NULL,
                    risk_level TEXT NOT NULL,
                    policy_outcome TEXT NOT NULL,
                    rules_version TEXT NOT NULL,
                    is_stale INTEGER NOT NULL DEFAULT 0,
                    stale_reason TEXT,
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY (run_id) REFERENCES analysis_runs(run_id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS audit_trail (
                    audit_id TEXT PRIMARY KEY,
                    sequence_no INTEGER NOT NULL,
                    event_type TEXT NOT NULL,
                    run_id TEXT NOT NULL,
                    finding_id TEXT NOT NULL,
                    actor TEXT NOT NULL,
                    rules_version TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                -- Phase 5 Patch Proposals & Safe Application
                CREATE TABLE IF NOT EXISTS patches (
                    patch_id TEXT PRIMARY KEY,
                    finding_id TEXT NOT NULL,
                    run_id TEXT NOT NULL,
                    file_path TEXT NOT NULL,
                    status TEXT NOT NULL,
                    original_file_hash TEXT NOT NULL,
                    proposed_file_hash TEXT NOT NULL,
                    resulting_file_hash TEXT,
                    data_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY (run_id) REFERENCES analysis_runs(run_id) ON DELETE CASCADE
                );

                -- Phase 6A Test Proposals & Pre/Post Validation Runs
                CREATE TABLE IF NOT EXISTS test_proposals (
                    test_proposal_id TEXT PRIMARY KEY,
                    finding_id TEXT NOT NULL,
                    patch_id TEXT,
                    run_id TEXT NOT NULL,
                    target_test_file TEXT NOT NULL,
                    status TEXT NOT NULL,
                    data_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY (run_id) REFERENCES analysis_runs(run_id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS validation_runs (
                    validation_id TEXT PRIMARY KEY,
                    run_id TEXT NOT NULL,
                    finding_id TEXT NOT NULL,
                    patch_id TEXT,
                    test_proposal_id TEXT,
                    outcome TEXT NOT NULL,
                    data_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    completed_at TEXT,
                    FOREIGN KEY (run_id) REFERENCES analysis_runs(run_id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS commit_gates (
                    gate_id TEXT PRIMARY KEY,
                    run_id TEXT NOT NULL,
                    outcome TEXT NOT NULL,
                    data_json TEXT NOT NULL,
                    evaluated_at TEXT NOT NULL,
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

    # ------------------------------------------------------------------
    # Phase 4: Risk Assessments, HITL Approvals, & Append-Only Audit
    # ------------------------------------------------------------------

    def save_risk_and_policy(
        self,
        assessment: Any,
        policy_decision: Any,
    ) -> None:
        import json

        with self.connection() as conn:
            conn.execute(
                """
                INSERT INTO risk_assessments (
                    finding_id, run_id, risk_score, risk_level, rules_version,
                    policy_outcome, policy_reason, hard_block,
                    assessment_json, policy_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(finding_id) DO UPDATE SET
                    risk_score = excluded.risk_score,
                    risk_level = excluded.risk_level,
                    policy_outcome = excluded.policy_outcome,
                    policy_reason = excluded.policy_reason,
                    hard_block = excluded.hard_block,
                    assessment_json = excluded.assessment_json,
                    policy_json = excluded.policy_json
                """,
                (
                    assessment.finding_id,
                    assessment.run_id,
                    assessment.risk_score,
                    assessment.risk_level,
                    assessment.rules_version,
                    policy_decision.outcome,
                    policy_decision.reason,
                    1 if policy_decision.hard_block else 0,
                    json.dumps(assessment.model_dump(), default=str),
                    json.dumps(policy_decision.model_dump(), default=str),
                    assessment.created_at.isoformat(),
                ),
            )

    def upsert_approval_record(self, record: Any) -> None:
        with self.connection() as conn:
            conn.execute(
                """
                INSERT INTO approval_decisions (
                    decision_id, finding_id, run_id, fingerprint, state, decision,
                    comment, reviewer_identity, risk_score, risk_level,
                    policy_outcome, rules_version, is_stale, stale_reason, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(finding_id) DO UPDATE SET
                    state = excluded.state,
                    decision = excluded.decision,
                    comment = excluded.comment,
                    reviewer_identity = excluded.reviewer_identity,
                    is_stale = excluded.is_stale,
                    stale_reason = excluded.stale_reason,
                    updated_at = excluded.updated_at
                """,
                (
                    record.decision_id,
                    record.finding_id,
                    record.run_id,
                    record.fingerprint,
                    record.state,
                    record.decision,
                    record.comment,
                    record.reviewer_identity,
                    record.risk_score,
                    record.risk_level,
                    record.policy_outcome,
                    record.rules_version,
                    1 if record.is_stale else 0,
                    record.stale_reason,
                    record.updated_at.isoformat(),
                ),
            )

    def get_approval_record(self, finding_id: str) -> dict | None:
        with self.connection() as conn:
            row = conn.execute(
                "SELECT * FROM approval_decisions WHERE finding_id = ?",
                (finding_id,),
            ).fetchone()
            return dict(row) if row else None

    def get_risk_assessment_row(self, finding_id: str) -> dict | None:
        import json

        with self.connection() as conn:
            row = conn.execute(
                "SELECT * FROM risk_assessments WHERE finding_id = ?",
                (finding_id,),
            ).fetchone()
            if not row:
                return None
            out = dict(row)
            out["assessment"] = json.loads(out["assessment_json"])
            out["policy"] = json.loads(out["policy_json"])
            return out

    def get_run_risk_rows(self, run_id: str) -> list[dict]:
        import json

        with self.connection() as conn:
            rows = conn.execute(
                "SELECT * FROM risk_assessments WHERE run_id = ?",
                (run_id,),
            ).fetchall()
            out = []
            for r in rows:
                item = dict(r)
                item["assessment"] = json.loads(item["assessment_json"])
                item["policy"] = json.loads(item["policy_json"])
                out.append(item)
            return out

    def get_run_approval_rows(self, run_id: str) -> list[dict]:
        with self.connection() as conn:
            rows = conn.execute(
                "SELECT * FROM approval_decisions WHERE run_id = ?",
                (run_id,),
            ).fetchall()
            return [dict(r) for r in rows]

    def mark_stale_prior_decisions(
        self,
        fingerprint: str,
        current_run_id: str,
        reason: str,
        updated_at: str,
    ) -> list[dict]:
        with self.connection() as conn:
            rows = conn.execute(
                """
                SELECT * FROM approval_decisions
                WHERE fingerprint = ? AND run_id != ? AND is_stale = 0
                  AND state IN ('APPROVED', 'REJECTED', 'CHANGES_REQUESTED', 'PENDING')
                """,
                (fingerprint, current_run_id),
            ).fetchall()
            stale_items = [dict(r) for r in rows]
            if stale_items:
                conn.execute(
                    """
                    UPDATE approval_decisions
                    SET is_stale = 1, state = 'STALE', stale_reason = ?, updated_at = ?
                    WHERE fingerprint = ? AND run_id != ? AND is_stale = 0
                      AND state IN ('APPROVED', 'REJECTED', 'CHANGES_REQUESTED', 'PENDING')
                    """,
                    (reason, updated_at, fingerprint, current_run_id),
                )
            return stale_items

    def append_audit_entry(self, entry: Any) -> int:
        """Strictly append-only insert into audit_trail."""
        import json

        with self.connection() as conn:
            seq_row = conn.execute(
                "SELECT COALESCE(MAX(sequence_no), 0) AS max_seq FROM audit_trail"
            ).fetchone()
            next_seq = int(seq_row["max_seq"]) + 1 if seq_row else 1
            conn.execute(
                """
                INSERT INTO audit_trail (
                    audit_id, sequence_no, event_type, run_id, finding_id,
                    actor, rules_version, payload_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    entry.audit_id,
                    next_seq,
                    entry.event_type,
                    entry.run_id,
                    entry.finding_id,
                    entry.actor,
                    entry.rules_version,
                    json.dumps(entry.payload, default=str),
                    entry.created_at.isoformat(),
                ),
            )
            return next_seq

    def query_audit_entries(
        self,
        run_id: str | None = None,
        finding_id: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[int, list[dict]]:
        import json

        with self.connection() as conn:
            count_row = conn.execute(
                """
                SELECT COUNT(*) AS cnt FROM audit_trail
                WHERE (? IS NULL OR run_id = ?) AND (? IS NULL OR finding_id = ?)
                """,
                (run_id, run_id, finding_id, finding_id),
            ).fetchone()
            total = int(count_row["cnt"]) if count_row else 0
            rows = conn.execute(
                """
                SELECT * FROM audit_trail
                WHERE (? IS NULL OR run_id = ?) AND (? IS NULL OR finding_id = ?)
                ORDER BY sequence_no DESC
                LIMIT ? OFFSET ?
                """,
                (run_id, run_id, finding_id, finding_id, limit, offset),
            ).fetchall()
            items = []
            for r in rows:
                d = dict(r)
                d["payload"] = json.loads(d.pop("payload_json", "{}"))
                items.append(d)
            return total, items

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

    # ------------------------------------------------------------------
    # Phase 5: Patch Proposals & Safe Application
    # ------------------------------------------------------------------

    def get_finding_row(self, finding_id: str) -> dict | None:
        import json

        with self.connection() as conn:
            row = conn.execute(
                "SELECT finding_id, run_id, data_json FROM analysis_findings WHERE finding_id = ?",
                (finding_id,),
            ).fetchone()
            if not row:
                return None
            return json.loads(row["data_json"])

    def save_patch(self, patch: Any) -> None:
        with self.connection() as conn:
            conn.execute(
                """
                INSERT INTO patches (
                    patch_id, finding_id, run_id, file_path, status,
                    original_file_hash, proposed_file_hash, resulting_file_hash,
                    data_json, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(patch_id) DO UPDATE SET
                    status = excluded.status,
                    original_file_hash = excluded.original_file_hash,
                    proposed_file_hash = excluded.proposed_file_hash,
                    resulting_file_hash = excluded.resulting_file_hash,
                    data_json = excluded.data_json,
                    updated_at = excluded.updated_at
                """,
                (
                    patch.patch_id,
                    patch.finding_id,
                    patch.run_id,
                    patch.file_path,
                    patch.status,
                    patch.original_file_hash,
                    patch.proposed_file_hash,
                    patch.resulting_file_hash,
                    patch.model_dump_json(),
                    patch.created_at.isoformat(),
                    patch.updated_at.isoformat(),
                ),
            )

    def get_patch(self, patch_id: str) -> dict | None:
        import json

        with self.connection() as conn:
            row = conn.execute(
                "SELECT data_json FROM patches WHERE patch_id = ?",
                (patch_id,),
            ).fetchone()
            if not row:
                return None
            return json.loads(row["data_json"])

    def list_patches(
        self,
        *,
        run_id: str | None = None,
        finding_id: str | None = None,
        status: str | None = None,
        limit: int = 100,
    ) -> list[dict]:
        import json

        sql = (
            "SELECT data_json FROM patches "
            "WHERE (? IS NULL OR run_id = ?) "
            "AND (? IS NULL OR finding_id = ?) "
            "AND (? IS NULL OR status = ?) "
            "ORDER BY created_at DESC LIMIT ?"
        )
        with self.connection() as conn:
            rows = conn.execute(
                sql,
                (run_id, run_id, finding_id, finding_id, status, status, limit),
            ).fetchall()
            return [json.loads(r["data_json"]) for r in rows]

    def get_patches_for_finding(self, finding_id: str) -> list[dict]:
        return self.list_patches(finding_id=finding_id, limit=50)

    def get_patches_for_run(self, run_id: str) -> list[dict]:
        return self.list_patches(run_id=run_id, limit=200)

    # ------------------------------------------------------------------
    # Phase 6A: Test Proposals & Validation Runs
    # ------------------------------------------------------------------

    def save_test_proposal(self, proposal: Any) -> None:
        with self.connection() as conn:
            conn.execute(
                """
                INSERT INTO test_proposals (
                    test_proposal_id, finding_id, patch_id, run_id,
                    target_test_file, status, data_json, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(test_proposal_id) DO UPDATE SET
                    patch_id = excluded.patch_id,
                    status = excluded.status,
                    data_json = excluded.data_json,
                    updated_at = excluded.updated_at
                """,
                (
                    proposal.test_proposal_id,
                    proposal.finding_id,
                    proposal.patch_id,
                    proposal.run_id,
                    proposal.target_test_file,
                    proposal.status,
                    proposal.model_dump_json(),
                    proposal.created_at.isoformat(),
                    proposal.updated_at.isoformat(),
                ),
            )

    def get_test_proposal(self, test_proposal_id: str) -> dict | None:
        import json

        with self.connection() as conn:
            row = conn.execute(
                "SELECT data_json FROM test_proposals WHERE test_proposal_id = ?",
                (test_proposal_id,),
            ).fetchone()
            return json.loads(row["data_json"]) if row else None

    def list_test_proposals(
        self,
        *,
        run_id: str | None = None,
        finding_id: str | None = None,
        patch_id: str | None = None,
        status: str | None = None,
        limit: int = 100,
    ) -> list[dict]:
        import json

        sql = (
            "SELECT data_json FROM test_proposals "
            "WHERE (? IS NULL OR run_id = ?) "
            "AND (? IS NULL OR finding_id = ?) "
            "AND (? IS NULL OR patch_id = ?) "
            "AND (? IS NULL OR status = ?) "
            "ORDER BY created_at DESC LIMIT ?"
        )
        with self.connection() as conn:
            rows = conn.execute(
                sql,
                (
                    run_id,
                    run_id,
                    finding_id,
                    finding_id,
                    patch_id,
                    patch_id,
                    status,
                    status,
                    limit,
                ),
            ).fetchall()
            return [json.loads(r["data_json"]) for r in rows]

    def save_validation_run(self, validation: Any) -> None:
        with self.connection() as conn:
            conn.execute(
                """
                INSERT INTO validation_runs (
                    validation_id, run_id, finding_id, patch_id, test_proposal_id,
                    outcome, data_json, created_at, completed_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(validation_id) DO UPDATE SET
                    outcome = excluded.outcome,
                    data_json = excluded.data_json,
                    completed_at = excluded.completed_at
                """,
                (
                    validation.validation_id,
                    validation.run_id,
                    validation.finding_id,
                    validation.patch_id,
                    validation.test_proposal_id,
                    validation.outcome,
                    validation.model_dump_json(),
                    validation.created_at.isoformat(),
                    validation.completed_at.isoformat() if validation.completed_at else None,
                ),
            )

    def get_validation_run(self, validation_id: str) -> dict | None:
        import json

        with self.connection() as conn:
            row = conn.execute(
                "SELECT data_json FROM validation_runs WHERE validation_id = ?",
                (validation_id,),
            ).fetchone()
            return json.loads(row["data_json"]) if row else None

    def list_validation_runs(
        self,
        *,
        run_id: str | None = None,
        finding_id: str | None = None,
        patch_id: str | None = None,
        limit: int = 100,
    ) -> list[dict]:
        import json

        sql = (
            "SELECT data_json FROM validation_runs "
            "WHERE (? IS NULL OR run_id = ?) "
            "AND (? IS NULL OR finding_id = ?) "
            "AND (? IS NULL OR patch_id = ?) "
            "ORDER BY created_at DESC LIMIT ?"
        )
        with self.connection() as conn:
            rows = conn.execute(
                sql,
                (run_id, run_id, finding_id, finding_id, patch_id, patch_id, limit),
            ).fetchall()
            return [json.loads(r["data_json"]) for r in rows]

    def save_commit_gate(self, report: Any) -> None:
        with self.connection() as conn:
            conn.execute(
                """
                INSERT INTO commit_gates (gate_id, run_id, outcome, data_json, evaluated_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(gate_id) DO UPDATE SET
                    outcome = excluded.outcome,
                    data_json = excluded.data_json,
                    evaluated_at = excluded.evaluated_at
                """,
                (
                    report.gate_id,
                    report.run_id,
                    report.outcome,
                    report.model_dump_json(),
                    report.evaluated_at.isoformat(),
                ),
            )

    def get_latest_commit_gate(self, run_id: str) -> dict | None:
        import json

        with self.connection() as conn:
            row = conn.execute(
                "SELECT data_json FROM commit_gates WHERE run_id = ? "
                "ORDER BY evaluated_at DESC LIMIT 1",
                (run_id,),
            ).fetchone()
            return json.loads(row["data_json"]) if row else None




