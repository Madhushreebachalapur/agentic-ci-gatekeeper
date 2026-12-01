"""Phase 4: Approval state machine and append-only audit trail tests.

Verifies:
- State transitions (PENDING -> APPROVED, REJECTED, CHANGES_REQUESTED)
- Invalid transitions (409 Conflict)
- Prohibited decisions on BLOCKED findings (403 Forbidden with POLICY_BLOCKED_DECISION)
- Decisions on NOT_APPLICABLE findings (409 Conflict)
- Duplicate terminal decisions (idempotent handling)
- Comment validation (min 3 chars on REQUEST_CHANGES, max 1000 chars)
- Staleness handling (superseded findings marked STALE, cannot be modified)
- Append-only audit log (records events, paginates, filters by run/finding)
- Read-only safety (approval never modifies any project source file)
"""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi import HTTPException

from app.config.settings import Settings
from app.models.finding_schemas import AnalysisRunResponse, Finding
from app.models.risk_schemas import (
    ApprovalRecord,
    ImpactFlags,
    PolicyDecision,
    RiskAssessment,
    SubmitDecisionRequest,
)
from app.risk_engine.policy_engine import PolicyEngine
from app.risk_engine.risk_scorer import RiskScoringEngine
from app.services.approval_service import ApprovalService, compute_finding_fingerprint
from app.services.audit_service import AuditService
from app.services.database import DatabaseService

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture()
def db_service(tmp_path: Path) -> DatabaseService:
    db = DatabaseService(tmp_path / "test_hitl.db")
    return db


@pytest.fixture()
def settings() -> Settings:
    return Settings(
        app_env="test",
        reviewer_identity="test-reviewer",
        hitl_max_comment_length=1000,
    )


@pytest.fixture()
def approval_service(db_service: DatabaseService, settings: Settings) -> ApprovalService:
    risk_scorer = RiskScoringEngine(settings)
    policy_engine = PolicyEngine()
    audit_service = AuditService(db_service)
    return ApprovalService(
        settings=settings,
        db=db_service,
        risk_scorer=risk_scorer,
        policy_engine=policy_engine,
        audit_service=audit_service,
    )


def _seed_run(db: DatabaseService, run_id: str) -> None:
    now = datetime.now(UTC)
    run_obj = AnalysisRunResponse(
        run_id=run_id,
        project_root=str(db.db_path.parent),
        scope="entire_project",
        status="completed",
        started_at=now,
        completed_at=now,
    )
    db.save_analysis_run(run_obj)


def _seed_finding_with_record(
    db: DatabaseService,
    *,
    finding_id: str = "f1",
    run_id: str = "run1",
    state: str = "PENDING",
    policy_outcome: str = "REQUIRE_APPROVAL",
    risk_score: int = 50,
    risk_level: str = "HIGH",
    is_stale: bool = False,
    decision: str | None = None,
) -> ApprovalRecord:
    _seed_run(db, run_id)
    now = datetime.now(UTC)
    assessment = RiskAssessment(
        finding_id=finding_id,
        run_id=run_id,
        risk_score=risk_score,
        risk_level=risk_level,
        rules_version="risk_rules_v1.0",
        factors=[],
        impact_flags=ImpactFlags(),
        reasons=[],
        created_at=now,
    )
    policy = PolicyDecision(
        finding_id=finding_id,
        outcome=policy_outcome,
        reason="test policy",
        hard_block=(policy_outcome == "BLOCK"),
    )
    db.save_risk_and_policy(assessment, policy)

    record = ApprovalRecord(
        finding_id=finding_id,
        run_id=run_id,
        fingerprint=f"fp_{finding_id}",
        state=state,
        decision=decision,
        comment="initial",
        reviewer_identity="test-reviewer",
        risk_score=risk_score,
        risk_level=risk_level,
        policy_outcome=policy_outcome,
        rules_version="risk_rules_v1.0",
        is_stale=is_stale,
        updated_at=now,
    )
    db.upsert_approval_record(record)
    return record


# ---------------------------------------------------------------------------
# State transition tests
# ---------------------------------------------------------------------------


class TestApprovalStateTransitions:
    def test_pending_to_approved(self, approval_service, db_service):
        _seed_finding_with_record(db_service, finding_id="f1", state="PENDING")
        req = SubmitDecisionRequest(decision="APPROVE", comment="Looks good to me")
        rec = approval_service.submit_decision(finding_id="f1", request=req)
        assert rec.state == "APPROVED"
        assert rec.decision == "APPROVE"
        assert rec.comment == "Looks good to me"

    def test_pending_to_rejected(self, approval_service, db_service):
        _seed_finding_with_record(db_service, finding_id="f2", state="PENDING")
        req = SubmitDecisionRequest(decision="REJECT", comment="Not a real issue")
        rec = approval_service.submit_decision(finding_id="f2", request=req)
        assert rec.state == "REJECTED"
        assert rec.decision == "REJECT"

    def test_pending_to_changes_requested(self, approval_service, db_service):
        _seed_finding_with_record(db_service, finding_id="f3", state="PENDING")
        req = SubmitDecisionRequest(decision="REQUEST_CHANGES", comment="Please add null check")
        rec = approval_service.submit_decision(finding_id="f3", request=req)
        assert rec.state == "CHANGES_REQUESTED"
        assert rec.decision == "REQUEST_CHANGES"

    def test_changes_requested_to_approved(self, approval_service, db_service):
        _seed_finding_with_record(db_service, finding_id="f4", state="CHANGES_REQUESTED")
        req = SubmitDecisionRequest(decision="APPROVE", comment="Now resolved")
        rec = approval_service.submit_decision(finding_id="f4", request=req)
        assert rec.state == "APPROVED"

    def test_changes_requested_to_rejected(self, approval_service, db_service):
        _seed_finding_with_record(db_service, finding_id="f5", state="CHANGES_REQUESTED")
        req = SubmitDecisionRequest(decision="REJECT", comment="Wont fix")
        rec = approval_service.submit_decision(finding_id="f5", request=req)
        assert rec.state == "REJECTED"

    def test_approved_cannot_transition_to_rejected(self, approval_service, db_service):
        _seed_finding_with_record(db_service, finding_id="f6", state="APPROVED", decision="APPROVE")
        req = SubmitDecisionRequest(decision="REJECT", comment="Changed my mind")
        with pytest.raises(HTTPException) as exc:
            approval_service.submit_decision(finding_id="f6", request=req)
        assert exc.value.status_code == 409
        assert "INVALID_APPROVAL_TRANSITION" in exc.value.detail

    def test_rejected_cannot_transition_to_approved(self, approval_service, db_service):
        _seed_finding_with_record(db_service, finding_id="f7", state="REJECTED", decision="REJECT")
        req = SubmitDecisionRequest(decision="APPROVE", comment="Revived")
        with pytest.raises(HTTPException) as exc:
            approval_service.submit_decision(finding_id="f7", request=req)
        assert exc.value.status_code == 409


# ---------------------------------------------------------------------------
# Policy BLOCK & safety enforcement tests
# ---------------------------------------------------------------------------


class TestSafetyPolicyEnforcement:
    def test_blocked_finding_rejects_decision_with_403(self, approval_service, db_service):
        _seed_finding_with_record(
            db_service,
            finding_id="f_blocked",
            state="BLOCKED",
            policy_outcome="BLOCK",
            risk_score=90,
            risk_level="CRITICAL",
        )
        req = SubmitDecisionRequest(decision="APPROVE", comment="Bypass block attempt")
        with pytest.raises(HTTPException) as exc:
            approval_service.submit_decision(finding_id="f_blocked", request=req)
        assert exc.value.status_code == 403
        assert "POLICY_BLOCKED_DECISION" in exc.value.detail

    def test_blocked_attempt_is_logged_in_audit_trail(self, approval_service, db_service):
        _seed_finding_with_record(
            db_service,
            finding_id="f_blocked_log",
            state="BLOCKED",
            policy_outcome="BLOCK",
        )
        req = SubmitDecisionRequest(decision="APPROVE", comment="Unauthorized bypass")
        with pytest.raises(HTTPException):
            approval_service.submit_decision(finding_id="f_blocked_log", request=req)

        audit = AuditService(db_service).get_history(finding_id="f_blocked_log")
        events = [e.event_type for e in audit.entries]
        assert "DECISION_BLOCKED_ATTEMPT" in events

    def test_not_applicable_finding_rejects_decision_with_409(self, approval_service, db_service):
        _seed_finding_with_record(
            db_service,
            finding_id="f_na",
            state="NOT_APPLICABLE",
            policy_outcome="ALLOW_AUTO_FIX",
        )
        req = SubmitDecisionRequest(decision="APPROVE", comment="Manual approve")
        with pytest.raises(HTTPException) as exc:
            approval_service.submit_decision(finding_id="f_na", request=req)
        assert exc.value.status_code == 409
        assert "NOT_APPLICABLE" in exc.value.detail


# ---------------------------------------------------------------------------
# Idempotency and validation tests
# ---------------------------------------------------------------------------


class TestIdempotencyAndValidation:
    def test_duplicate_terminal_decision_is_idempotent(self, approval_service, db_service):
        _seed_finding_with_record(
            db_service,
            finding_id="f_idem",
            state="APPROVED",
            decision="APPROVE",
        )
        req = SubmitDecisionRequest(decision="APPROVE", comment="Same approval again")
        rec = approval_service.submit_decision(finding_id="f_idem", request=req)
        assert rec.state == "APPROVED"
        assert rec.decision == "APPROVE"

    def test_request_changes_without_comment_fails_422(self, approval_service, db_service):
        _seed_finding_with_record(db_service, finding_id="f_val1", state="PENDING")
        req = SubmitDecisionRequest(decision="REQUEST_CHANGES", comment="")
        with pytest.raises(HTTPException) as exc:
            approval_service.submit_decision(finding_id="f_val1", request=req)
        assert exc.value.status_code == 422

    def test_request_changes_short_comment_fails_422(self, approval_service, db_service):
        _seed_finding_with_record(db_service, finding_id="f_val2", state="PENDING")
        req = SubmitDecisionRequest(decision="REQUEST_CHANGES", comment="no")
        with pytest.raises(HTTPException) as exc:
            approval_service.submit_decision(finding_id="f_val2", request=req)
        assert exc.value.status_code == 422


# ---------------------------------------------------------------------------
# Staleness tests
# ---------------------------------------------------------------------------


class TestStalenessHandling:
    def test_stale_finding_rejects_decision_with_409(self, approval_service, db_service):
        _seed_finding_with_record(
            db_service,
            finding_id="f_stale",
            state="STALE",
            is_stale=True,
        )
        req = SubmitDecisionRequest(decision="APPROVE", comment="Belated approve")
        with pytest.raises(HTTPException) as exc:
            approval_service.submit_decision(finding_id="f_stale", request=req)
        assert exc.value.status_code == 409
        assert "STALE_DECISION" in exc.value.detail

    def test_subsequent_run_with_same_fingerprint_marks_prior_stale(
        self, approval_service, db_service
    ):
        finding1 = Finding(
            finding_id="find_r1",
            title="Division by zero",
            category="Logic Error",
            severity="Medium",
            confidence="High",
            file_path="src/calc.py",
            affected_symbol="divide",
            evidence="return a / b",
            description="Division by zero if b=0",
            why_it_is_a_bug="Unchecked denominator",
            expected_behavior="Check b != 0",
            actual_behavior="ZeroDivisionError",
            line_verified=True,
            review_status="confirmed",
        )
        # Seed runs first
        _seed_run(db_service, "run_alpha")
        _seed_run(db_service, "run_beta")

        # Run 1 evaluation
        approval_service.evaluate_findings_for_run(run_id="run_alpha", findings=[finding1])

        # Submit an approval on run 1
        approval_service.submit_decision(
            finding_id="find_r1",
            request=SubmitDecisionRequest(decision="APPROVE", comment="Approved for now"),
        )
        rec_r1 = db_service.get_approval_record("find_r1")
        assert rec_r1["state"] == "APPROVED"
        assert not rec_r1["is_stale"]

        # Run 2 with the identical code issue (same fingerprint)
        finding2 = Finding(
            finding_id="find_r2",
            title="Division by zero",
            category="Logic Error",
            severity="Medium",
            confidence="High",
            file_path="src/calc.py",
            affected_symbol="divide",
            evidence="return a / b",
            description="Division by zero if b=0",
            why_it_is_a_bug="Unchecked denominator",
            expected_behavior="Check b != 0",
            actual_behavior="ZeroDivisionError",
            line_verified=True,
            review_status="confirmed",
        )
        approval_service.evaluate_findings_for_run(run_id="run_beta", findings=[finding2])

        # Run 1 finding should now be marked STALE
        rec_r1_after = db_service.get_approval_record("find_r1")
        assert rec_r1_after["is_stale"] == 1
        assert rec_r1_after["state"] == "STALE"

        # New finding on run 2 is fresh and PENDING/applicable
        rec_r2 = db_service.get_approval_record("find_r2")
        assert not rec_r2["is_stale"]


# ---------------------------------------------------------------------------
# Audit trail tests
# ---------------------------------------------------------------------------


class TestAuditTrail:
    def test_audit_records_are_append_only(self, db_service):
        audit = AuditService(db_service)
        e1 = audit.record_event(
            event_type="RISK_CLASSIFIED",
            run_id="r1",
            finding_id="f1",
            actor="risk_engine",
            rules_version="v1",
            payload={"score": 30},
        )
        e2 = audit.record_event(
            event_type="POLICY_EVALUATED",
            run_id="r1",
            finding_id="f1",
            actor="policy_engine",
            rules_version="v1",
            payload={"outcome": "REQUIRE_REVIEW"},
        )
        assert e1.sequence_no is not None
        assert e2.sequence_no is not None
        assert e2.sequence_no > e1.sequence_no

    def test_audit_pagination(self, db_service):
        audit = AuditService(db_service)
        for i in range(12):
            audit.record_event(
                event_type="RISK_CLASSIFIED",
                run_id=f"r_{i}",
                finding_id=f"f_{i}",
                actor="risk_engine",
                rules_version="v1",
                payload={"index": i},
            )

        page1 = audit.get_history(limit=5, offset=0)
        assert page1.total == 12
        assert len(page1.entries) == 5

        page2 = audit.get_history(limit=5, offset=5)
        assert len(page2.entries) == 5

        # No overlapping sequence numbers between page 1 and page 2
        p1_seqs = {e.sequence_no for e in page1.entries}
        p2_seqs = {e.sequence_no for e in page2.entries}
        assert not (p1_seqs & p2_seqs)

    def test_audit_filter_by_run_and_finding(self, db_service):
        audit = AuditService(db_service)
        audit.record_event(
            event_type="RISK_CLASSIFIED",
            run_id="run_target",
            finding_id="find_a",
            actor="sys",
            rules_version="v1",
            payload={},
        )
        audit.record_event(
            event_type="RISK_CLASSIFIED",
            run_id="run_other",
            finding_id="find_b",
            actor="sys",
            rules_version="v1",
            payload={},
        )
        res = audit.get_history(run_id="run_target")
        assert res.total == 1
        assert res.entries[0].run_id == "run_target"


# ---------------------------------------------------------------------------
# Read-Only Safety: Approvals never modify project source files
# ---------------------------------------------------------------------------


class TestReadOnlySafety:
    def test_approval_does_not_modify_source_file(
        self, approval_service, db_service, tmp_path: Path
    ):
        """Verify submitting an approval modifies zero workspace source files."""
        # Create a sample workspace file
        source_file = tmp_path / "app.py"
        source_content = "def add(a, b):\n    return a + b\n"
        source_file.write_text(source_content, encoding="utf-8")
        hash_before = hashlib.sha256(source_file.read_bytes()).hexdigest()

        # Seed and submit approval
        _seed_finding_with_record(db_service, finding_id="f_ro", state="PENDING")
        approval_service.submit_decision(
            finding_id="f_ro",
            request=SubmitDecisionRequest(decision="APPROVE", comment="Approved"),
        )

        # Re-check source file hash
        hash_after = hashlib.sha256(source_file.read_bytes()).hexdigest()
        assert hash_before == hash_after, "Approval must NOT alter any project file!"


# ---------------------------------------------------------------------------
# Fingerprint determinism
# ---------------------------------------------------------------------------


class TestFindingFingerprint:
    def test_same_finding_same_fingerprint(self):
        f1 = Finding(
            title="Bug",
            category="Logic Error",
            severity="Medium",
            confidence="High",
            file_path="src/main.py",
            affected_symbol="calc",
            evidence="x = y / 0",
            description="desc",
            why_it_is_a_bug="why",
            expected_behavior="exp",
            actual_behavior="act",
        )
        f2 = Finding(
            title="Bug (Renamed)",
            category="Logic Error",
            severity="High",  # severity doesn't change fingerprint
            confidence="Low",
            file_path="src/main.py",
            affected_symbol="calc",
            evidence="  x  =  y  /  0  ",  # whitespace normalized
            description="another desc",
            why_it_is_a_bug="different text",
            expected_behavior="exp",
            actual_behavior="act",
        )
        assert compute_finding_fingerprint(f1) == compute_finding_fingerprint(f2)
