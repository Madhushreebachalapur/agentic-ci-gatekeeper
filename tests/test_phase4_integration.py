"""Phase 4: Full integration tests for endpoints, risk classification, and audit history.

Uses direct service container and endpoint function testing to avoid TestClient
lifespan hangs on Windows Python 3.14 while testing the full business logic.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi import HTTPException

from app.api.analysis import (
    get_analysis_run_status,
    get_audit_history,
    get_finding_risk_detail,
    get_run_risk_summary,
    submit_finding_decision,
)
from app.api.dependencies import ServiceContainer, build_service_container
from app.config.settings import Settings
from app.models.finding_schemas import AnalysisRunResponse, Finding
from app.models.risk_schemas import (
    ApprovalRecord,
    ImpactFlags,
    PolicyDecision,
    RiskAssessment,
    SubmitDecisionRequest,
)


@pytest.fixture()
def container(tmp_path: Path) -> ServiceContainer:
    db_path = tmp_path / "int_test.db"
    settings = Settings(
        app_env="test",
        sqlite_db_path=db_path,
        reviewer_identity="ci-evaluator",
        hitl_max_comment_length=1000,
    )
    return build_service_container(settings)


def _seed_test_run(
    container: ServiceContainer, run_id: str = "run_int_1", finding_id: str = "find_int_1"
):
    finding_obj = Finding(
        finding_id=finding_id,
        title="Unchecked division",
        category="Logic Error",
        severity="High",
        confidence="High",
        file_path="src/calc.py",
        affected_symbol="divide",
        evidence="return a / b",
        description="Division without zero check",
        why_it_is_a_bug="Raises ZeroDivisionError on b=0",
        expected_behavior="Handles zero gracefully",
        actual_behavior="Throws exception",
        line_verified=True,
        review_status="confirmed",
    )
    now = datetime.now(UTC)
    run_obj = AnalysisRunResponse(
        run_id=run_id,
        project_root=str(container.settings.sqlite_db_path.parent),
        scope="entire_project",
        status="completed",
        started_at=now,
        completed_at=now,
        findings=[finding_obj],
    )
    container.db.save_analysis_run(run_obj)
    container.approval_service.evaluate_findings_for_run(
        run_id=run_id,
        findings=[finding_obj],
    )


class TestPhase4ApiEndpoints:
    def test_get_run_enriched_with_risk_and_approval(self, container: ServiceContainer):
        _seed_test_run(container, run_id="run_test_1", finding_id="find_test_1")

        data = get_analysis_run_status(run_id="run_test_1", container=container)
        assert data["run_id"] == "run_test_1"
        assert "run_approval_summary" in data
        assert data["run_approval_summary"]["total_findings"] == 1

        finding = data["findings"][0]
        assert "risk_assessment" in finding
        assert finding["risk_assessment"]["risk_level"] in ("LOW", "MEDIUM", "HIGH", "CRITICAL")
        assert "policy_decision" in finding
        assert "approval_record" in finding
        valid_states = ("PENDING", "REQUIRE_APPROVAL", "NOT_APPLICABLE", "BLOCKED")
        assert finding["approval_record"]["state"] in valid_states

    def test_get_run_risk_summary_endpoint(self, container: ServiceContainer):
        _seed_test_run(container, run_id="run_sum_1", finding_id="find_sum_1")

        summary = get_run_risk_summary(run_id="run_sum_1", container=container)
        assert summary.run_id == "run_sum_1"
        assert summary.total_findings == 1
        assert "LOW" in summary.by_risk_level
        assert "BLOCK" in summary.by_policy_outcome

    def test_get_finding_risk_endpoint(self, container: ServiceContainer):
        _seed_test_run(container, run_id="run_fr_1", finding_id="find_fr_1")

        data = get_finding_risk_detail(finding_id="find_fr_1", container=container)
        assert "risk_assessment" in data
        assert "policy_decision" in data
        assert data["finding_id"] == "find_fr_1"

    @pytest.mark.anyio
    async def test_submit_decision_approve(self, container: ServiceContainer):
        _seed_test_run(container, run_id="run_dec_1", finding_id="find_dec_1")

        req = SubmitDecisionRequest(decision="APPROVE", comment="Verified and approved by QA")
        record = await submit_finding_decision(
            finding_id="find_dec_1", payload=req, container=container
        )
        assert record.state == "APPROVED"
        assert record.decision == "APPROVE"
        assert record.reviewer_identity == "ci-evaluator"

    @pytest.mark.anyio
    async def test_submit_decision_reject(self, container: ServiceContainer):
        _seed_test_run(container, run_id="run_dec_2", finding_id="find_dec_2")

        req = SubmitDecisionRequest(
            decision="REJECT", comment="False positive in this environment"
        )
        record = await submit_finding_decision(
            finding_id="find_dec_2", payload=req, container=container
        )
        assert record.state == "REJECTED"

    @pytest.mark.anyio
    async def test_submit_decision_request_changes(self, container: ServiceContainer):
        _seed_test_run(container, run_id="run_dec_3", finding_id="find_dec_3")

        req = SubmitDecisionRequest(
            decision="REQUEST_CHANGES", comment="Please verify caller constraints"
        )
        record = await submit_finding_decision(
            finding_id="find_dec_3", payload=req, container=container
        )
        assert record.state == "CHANGES_REQUESTED"

    @pytest.mark.anyio
    async def test_submit_decision_on_blocked_finding_returns_403(
        self, container: ServiceContainer
    ):
        now = datetime.now(UTC)
        container.db.save_analysis_run(
            AnalysisRunResponse(
                run_id="run_blk",
                project_root=str(container.settings.sqlite_db_path.parent),
                scope="entire_project",
                status="completed",
                started_at=now,
                completed_at=now,
            )
        )
        container.db.save_risk_and_policy(
            RiskAssessment(
                finding_id="find_blocked",
                run_id="run_blk",
                risk_score=95,
                risk_level="CRITICAL",
                rules_version="risk_rules_v1.0",
                factors=[],
                impact_flags=ImpactFlags(destructive_operation=True),
                reasons=["Destructive command detected"],
                created_at=now,
            ),
            PolicyDecision(
                finding_id="find_blocked",
                outcome="BLOCK",
                reason="Hard safety block",
                hard_block=True,
                hard_block_rules=["HARD_BLOCK_CRITICAL_RISK"],
            ),
        )
        container.db.upsert_approval_record(
            ApprovalRecord(
                finding_id="find_blocked",
                run_id="run_blk",
                fingerprint="fp_blk",
                state="BLOCKED",
                reviewer_identity="ci-evaluator",
                risk_score=95,
                risk_level="CRITICAL",
                policy_outcome="BLOCK",
                rules_version="risk_rules_v1.0",
                updated_at=now,
            )
        )

        req = SubmitDecisionRequest(decision="APPROVE", comment="Attempting override")
        with pytest.raises(HTTPException) as exc_info:
            await submit_finding_decision(
                finding_id="find_blocked", payload=req, container=container
            )
        assert exc_info.value.status_code == 403
        assert "POLICY_BLOCKED_DECISION" in exc_info.value.detail

    @pytest.mark.anyio
    async def test_audit_history_endpoint(self, container: ServiceContainer):
        _seed_test_run(container, run_id="run_aud_1", finding_id="find_aud_1")

        req = SubmitDecisionRequest(decision="APPROVE", comment="Audited approval")
        await submit_finding_decision(finding_id="find_aud_1", payload=req, container=container)

        data = get_audit_history(run_id="run_aud_1", container=container)
        assert data.total >= 2
        event_types = [e.event_type for e in data.entries]
        assert "DECISION_SUBMITTED" in event_types
