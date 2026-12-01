"""Phase 5: Patch lifecycle state machine, invalid transitions, concurrency, & regeneration."""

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
from app.models.patch_schemas import PatchApprovalRequest, PatchGenerateRequest
from app.patch_engine.eligibility import PatchEligibilityService
from app.risk_engine.policy_engine import PolicyEngine
from app.risk_engine.risk_scorer import RiskScoringEngine
from app.services.approval_service import ApprovalService
from app.services.audit_service import AuditService
from app.services.database import DatabaseService
from app.services.patch_service import PatchService


def _setup(tmp_path: Path):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "calc.py").write_text(
        "def subtract(a, b):\n    return a - b - 1\n",
        encoding="utf-8",
    )
    db = DatabaseService(tmp_path / "p5_life.db")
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
    resp = json.dumps({
        "edit_blocks": [
            {
                "target_start_line": 2,
                "target_end_line": 2,
                "original_text": "    return a - b - 1",
                "replacement_text": "    return a - b",
            }
        ],
        "explanation": "Off-by-one",
        "fix_rationale": "Remove - 1",
        "side_effects": "None",
        "signature_changed": False,
        "imports_changed": False,
    })
    provider = MockLLMProvider(default_responses=[resp, resp])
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
    finding = Finding(
        finding_id="f_life_1",
        title="Subtract off-by-one",
        category="Incorrect Calculation",
        severity="Low",
        confidence="High",
        status="accepted",
        file_path="calc.py",
        line_start=2,
        line_end=2,
        line_verified=True,
        affected_symbol="subtract",
        evidence="    return a - b - 1",
        description="desc",
        why_it_is_a_bug="why",
        expected_behavior="return a - b",
        actual_behavior="return a - b - 1",
        review_status="confirmed",
    )
    now = datetime.now(UTC)
    db.save_analysis_run(
        AnalysisRunResponse(
            run_id="run_life_1",
            project_root=str(repo),
            scope="entire_project",
            status="completed",
            started_at=now,
            completed_at=now,
            findings=[finding],
        )
    )
    approval.evaluate_findings_for_run(run_id="run_life_1", findings=[finding])
    return repo, patch_svc


@pytest.mark.anyio
async def test_apply_without_approval_and_rejected_blocked(tmp_path: Path) -> None:
    repo, patch_svc = _setup(tmp_path)

    # ALLOW_AUTO_FIX allows generation, but apply MUST still require explicit patch approval
    patch = await patch_svc.generate_patch(finding_id="f_life_1", project_root=repo)
    assert patch.status == "PENDING_REVIEW"

    with pytest.raises(HTTPException) as exc1:
        patch_svc.apply_patch(patch_id=patch.patch_id, project_root=repo)
    assert exc1.value.status_code == 409

    # Reject patch
    rejected = patch_svc.reject_patch(
        patch.patch_id, PatchApprovalRequest(comment="Not needed")
    )
    assert rejected.status == "REJECTED"

    # Cannot apply rejected patch
    with pytest.raises(HTTPException) as exc2:
        patch_svc.apply_patch(patch_id=patch.patch_id, project_root=repo)
    assert exc2.value.status_code == 409

    # Invalid transition REJECTED -> APPROVED blocked
    with pytest.raises(HTTPException) as exc3:
        patch_svc.approve_patch(patch.patch_id, PatchApprovalRequest())
    assert exc3.value.status_code == 409


@pytest.mark.anyio
async def test_duplicate_generate_idempotent_and_stale_regenerate_links_supersedes(
    tmp_path: Path,
) -> None:
    repo, patch_svc = _setup(tmp_path)

    p1 = await patch_svc.generate_patch(finding_id="f_life_1", project_root=repo)
    p1_dup = await patch_svc.generate_patch(finding_id="f_life_1", project_root=repo)
    assert p1.patch_id == p1_dup.patch_id

    # Approve p1, then edit file on disk -> apply marks STALE
    patch_svc.approve_patch(p1.patch_id, PatchApprovalRequest())
    (repo / "calc.py").write_text(
        "# developer edit\ndef subtract(a, b):\n    return a - b - 1\n",
        encoding="utf-8",
    )
    with pytest.raises(HTTPException) as exc_stale:
        patch_svc.apply_patch(patch_id=p1.patch_id, project_root=repo)
    assert exc_stale.value.status_code == 409
    assert patch_svc.get_patch(p1.patch_id).status == "STALE"

    # Update mock response for line 3 and regenerate
    patch_svc.patch_agent.provider._responses = [
        json.dumps({
            "edit_blocks": [
                {
                    "target_start_line": 3,
                    "target_end_line": 3,
                    "original_text": "    return a - b - 1",
                    "replacement_text": "    return a - b",
                }
            ],
            "explanation": "Off-by-one on updated line 3",
            "fix_rationale": "Remove - 1",
            "side_effects": "None",
            "signature_changed": False,
            "imports_changed": False,
        })
    ]
    p2 = await patch_svc.generate_patch(
        finding_id="f_life_1",
        project_root=repo,
        request=PatchGenerateRequest(regenerate=True),
    )
    assert p2.patch_id != p1.patch_id
    assert p2.supersedes == p1.patch_id
    assert patch_svc.get_patch(p1.patch_id).superseded_by == p2.patch_id
