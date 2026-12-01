"""Append-only Audit Trail service for Phase 4 Risk, Policy, and HITL Decisions."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, Literal

from app.models.risk_schemas import AuditEntry, AuditHistoryResponse
from app.services.database import DatabaseService

AuditEventType = Literal[
    "RISK_CLASSIFIED",
    "POLICY_EVALUATED",
    "DECISION_SUBMITTED",
    "DECISION_MARKED_STALE",
    "DECISION_BLOCKED_ATTEMPT",
    "PATCH_GENERATED",
    "PATCH_GENERATION_FAILED",
    "PATCH_APPROVED",
    "PATCH_REJECTED",
    "PATCH_APPLIED",
    "PATCH_APPLY_FAILED",
    "PATCH_MARKED_STALE",
    "TEST_GENERATED",
    "TEST_GENERATION_FAILED",
    "TEST_APPROVED",
    "TEST_REJECTED",
    "TEST_APPLIED",
    "TEST_APPLY_FAILED",
    "TEST_MARKED_STALE",
    "VALIDATION_STARTED",
    "VALIDATION_COMPLETED",
    "GATE_EVALUATED",
]


class AuditService:
    """Strictly append-only audit log writer and paginated reader."""

    def __init__(self, db: DatabaseService) -> None:
        self.db = db

    def record_event(
        self,
        *,
        event_type: AuditEventType,
        run_id: str,
        finding_id: str,
        actor: str,
        rules_version: str,
        payload: dict[str, Any],
    ) -> AuditEntry:
        entry = AuditEntry(
            event_type=event_type,
            run_id=run_id,
            finding_id=finding_id,
            actor=actor,
            rules_version=rules_version,
            payload=payload,
            created_at=datetime.now(UTC),
        )
        seq = self.db.append_audit_entry(entry)
        entry.sequence_no = seq
        return entry

    def get_history(
        self,
        *,
        run_id: str | None = None,
        finding_id: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> AuditHistoryResponse:
        safe_limit = max(1, min(200, limit))
        safe_offset = max(0, offset)
        total, rows = self.db.query_audit_entries(
            run_id=run_id,
            finding_id=finding_id,
            limit=safe_limit,
            offset=safe_offset,
        )
        entries = [AuditEntry(**row) for row in rows]
        return AuditHistoryResponse(
            total=total,
            limit=safe_limit,
            offset=safe_offset,
            entries=entries,
        )
