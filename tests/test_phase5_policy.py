"""Phase 5: Server-side policy gating, hard-safety blocks, and safety re-check tests."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi import HTTPException

from app.agents.patch_agent import PatchGenerationAgent
from app.ai_boundary.llm_provider import MockLLMProvider
from app.config.settings import Settings
from app.models.finding_schemas import AnalysisRunResponse, Finding
from app.models.patch_schemas import PatchEditBlock
from app.patch_engine.eligibility import PatchEligibilityService
from app.patch_engine.validator import validate_patch_proposal
from app.risk_engine.policy_engine import PolicyEngine
from app.risk_engine.risk_scorer import RiskScoringEngine
from app.services.approval_service import ApprovalService
from app.services.audit_service import AuditService
from app.services.database import DatabaseService
from app.services.patch_service import PatchService


def _build_services(tmp_path: Path, mock_responses: list[str] | None = None):
    db = DatabaseService(tmp_path / "p5_policy.db")
    settings = Settings(app_env="test", reviewer_identity="tester")
    risk_scorer = RiskScoringEngine(settings=settings)
    policy_engine = PolicyEngine()
    audit = AuditService(db=db)
    approval = ApprovalService(
        settings=settings,
        db=db,
        risk_scorer=risk_scorer,
        policy_engine=policy_engine,
        audit_service=audit,
    )
    provider = MockLLMProvider(default_responses=mock_responses or [])
    agent = PatchGenerationAgent(provider=provider, settings=settings)
    patch_svc = PatchService(
        settings=settings,
        db=db,
        eligibility_service=PatchEligibilityService(),
        patch_agent=agent,
        risk_scorer=risk_scorer,
        policy_engine=policy_engine,
        audit_service=audit,
    )
    return db, approval, patch_svc


def _seed(
    db: DatabaseService,
    approval: ApprovalService,
    repo: Path,
    finding: Finding,
    run_id: str = "run_pol_1",
) -> None:
    now = datetime.now(UTC)
    run = AnalysisRunResponse(
        run_id=run_id,
        project_root=str(repo),
        scope="entire_project",
        status="completed",
        started_at=now,
        completed_at=now,
        findings=[finding],
    )
    db.save_analysis_run(run)
    approval.evaluate_findings_for_run(run_id=run_id, findings=[finding])


@pytest.mark.anyio
async def test_blocked_and_hard_safety_findings_refused(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "auth_db.py").write_text(
        "def wipe_users(cursor):\n    cursor.execute('DROP TABLE users')\n",
        encoding="utf-8",
    )
    db, approval, patch_svc = _build_services(tmp_path)
    finding = Finding(
        finding_id="f_block",
        title="Destructive SQL DDL",
        category="State/Side Effect",
        severity="Critical",
        confidence="High",
        status="accepted",
        file_path="auth_db.py",
        line_start=2,
        line_end=2,
        line_verified=True,
        affected_symbol="wipe_users",
        evidence="cursor.execute('DROP TABLE users')",
        description="Drops users table",
        why_it_is_a_bug="Destructive",
        expected_behavior="Safe query",
        actual_behavior="Drops table",
        review_status="confirmed",
    )
    _seed(db, approval, repo, finding)

    with pytest.raises(HTTPException) as exc:
        await patch_svc.generate_patch(finding_id="f_block", project_root=repo)
    assert exc.value.status_code == 403


@pytest.mark.anyio
async def test_unverified_finding_cannot_generate_patch(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "calc.py").write_text("def sub(a, b):\n    return a - b - 1\n", encoding="utf-8")
    db, approval, patch_svc = _build_services(tmp_path)
    finding = Finding(
        finding_id="f_spec",
        title="Speculative bug",
        category="Logic Error",
        severity="Low",
        confidence="Low",
        status="accepted",
        file_path="calc.py",
        line_start=2,
        line_end=2,
        line_verified=True,
        affected_symbol="sub",
        evidence="    return a - b - 1",
        description="desc",
        why_it_is_a_bug="why",
        expected_behavior="exp",
        actual_behavior="act",
        review_status="speculative",
    )
    _seed(db, approval, repo, finding)

    with pytest.raises(HTTPException) as exc:
        await patch_svc.generate_patch(finding_id="f_spec", project_root=repo)
    assert exc.value.status_code in (400, 403)


@pytest.mark.anyio
async def test_require_review_needs_finding_approval_first(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "calc.py").write_text("def sub(a, b):\n    return a - b - 1\n", encoding="utf-8")

    valid_resp = json.dumps({
        "edit_blocks": [
            {
                "target_start_line": 2,
                "target_end_line": 2,
                "original_text": "    return a - b - 1",
                "replacement_text": "    return a - b",
            }
        ],
        "explanation": "Fixes off-by-one",
        "fix_rationale": "Removes -1",
        "side_effects": "None",
        "signature_changed": False,
        "imports_changed": False,
    })
    db, approval, patch_svc = _build_services(tmp_path, [valid_resp])

    # High severity -> REQUIRE_REVIEW / REQUIRE_APPROVAL (not ALLOW_AUTO_FIX)
    finding = Finding(
        finding_id="f_req",
        title="High severity calc bug",
        category="Incorrect Calculation",
        severity="High",
        confidence="High",
        status="accepted",
        file_path="calc.py",
        line_start=2,
        line_end=2,
        line_verified=True,
        affected_symbol="sub",
        evidence="    return a - b - 1",
        description="desc",
        why_it_is_a_bug="why",
        expected_behavior="exp",
        actual_behavior="act",
        review_status="confirmed",
    )
    _seed(db, approval, repo, finding)

    # Blocked before finding approval
    with pytest.raises(HTTPException) as exc:
        await patch_svc.generate_patch(finding_id="f_req", project_root=repo)
    assert exc.value.status_code == 403

    # Approve finding, then patch generation succeeds
    from app.models.risk_schemas import SubmitDecisionRequest

    approval.submit_decision(
        finding_id="f_req",
        request=SubmitDecisionRequest(decision="APPROVE", comment="Verified"),
    )
    patch = await patch_svc.generate_patch(finding_id="f_req", project_root=repo)
    assert patch.status == "PENDING_REVIEW"


def test_proposed_code_with_new_destructive_pattern_rejected() -> None:
    orig = "def run_cmd(x):\n    return x + 1\n"
    blocks = [
        PatchEditBlock(
            target_start_line=2,
            target_end_line=2,
            original_text="    return x + 1",
            replacement_text="    return eval(x)",
        )
    ]
    finding = Finding(
        finding_id="f_safe",
        title="Bug",
        category="Logic Error",
        severity="Low",
        confidence="High",
        status="accepted",
        file_path="cmd.py",
        line_start=2,
        line_end=2,
        line_verified=True,
        affected_symbol="run_cmd",
        evidence="    return x + 1",
        description="desc",
        why_it_is_a_bug="why",
        expected_behavior="exp",
        actual_behavior="act",
        review_status="confirmed",
    )
    _, _, res = validate_patch_proposal(
        finding=finding,
        original_text=orig,
        edit_blocks=blocks,
        imports_changed=False,
        settings=Settings(app_env="test"),
    )
    assert not res.valid
    assert res.safety_rechecked is True
    assert any("dangerous_call" in e for e in res.errors)
