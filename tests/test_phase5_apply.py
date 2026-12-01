"""Phase 5: Atomic patch application, failure rollback, tree integrity, & unsaved buffers."""

from __future__ import annotations

import hashlib
import json
import os
from datetime import UTC, datetime
from pathlib import Path
from unittest.mock import patch as mock_patch

import pytest
from fastapi import HTTPException

from app.agents.patch_agent import PatchGenerationAgent
from app.ai_boundary.llm_provider import MockLLMProvider
from app.config.settings import Settings
from app.models.finding_schemas import AnalysisRunResponse, Finding
from app.models.patch_schemas import PatchApplyRequest, PatchApprovalRequest
from app.patch_engine.eligibility import PatchEligibilityService
from app.risk_engine.policy_engine import PolicyEngine
from app.risk_engine.risk_scorer import RiskScoringEngine
from app.services.approval_service import ApprovalService
from app.services.audit_service import AuditService
from app.services.database import DatabaseService
from app.services.patch_service import PatchService


def _tree_hashes(root: Path) -> dict[str, str]:
    result: dict[str, str] = {}
    for p in sorted(root.rglob("*")):
        if p.is_file():
            result[str(p.relative_to(root))] = hashlib.sha256(p.read_bytes()).hexdigest()
    return result


def _setup_apply(tmp_path: Path):
    repo = tmp_path / "repo"
    repo.mkdir()
    (repo / "calc.py").write_text(
        "def subtract(a, b):\n    return a - b - 1\n",
        encoding="utf-8",
    )
    (repo / "other.py").write_text("VALUE = 42\n", encoding="utf-8")

    db = DatabaseService(tmp_path / "p5_apply.db")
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
    provider = MockLLMProvider(default_responses=[resp])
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
        finding_id="f_app_1",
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
            run_id="run_app_1",
            project_root=str(repo),
            scope="entire_project",
            status="completed",
            started_at=now,
            completed_at=now,
            findings=[finding],
        )
    )
    approval.evaluate_findings_for_run(run_id="run_app_1", findings=[finding])
    return repo, patch_svc


@pytest.mark.anyio
async def test_approved_patch_applies_atomically_and_touches_only_target(tmp_path: Path) -> None:
    repo, patch_svc = _setup_apply(tmp_path)
    before_hashes = _tree_hashes(repo)

    p = await patch_svc.generate_patch(finding_id="f_app_1", project_root=repo)
    patch_svc.approve_patch(p.patch_id, PatchApprovalRequest(comment="LGTM"))

    # Unsaved editor buffer blocks apply
    with pytest.raises(HTTPException) as exc_unsaved:
        patch_svc.apply_patch(
            patch_id=p.patch_id,
            project_root=repo,
            request=PatchApplyRequest(unsaved_paths=["calc.py"]),
        )
    assert exc_unsaved.value.status_code == 409

    applied = patch_svc.apply_patch(patch_id=p.patch_id, project_root=repo)
    assert applied.status == "APPLIED"
    assert applied.applied_at is not None
    assert (repo / "calc.py").read_bytes().decode("utf-8") == p.proposed_code

    after_hashes = _tree_hashes(repo)
    assert after_hashes["other.py"] == before_hashes["other.py"]
    assert after_hashes["calc.py"] != before_hashes["calc.py"]
    assert set(after_hashes.keys()) == set(before_hashes.keys())


@pytest.mark.anyio
async def test_atomic_write_failure_leaves_original_intact(tmp_path: Path) -> None:
    repo, patch_svc = _setup_apply(tmp_path)
    original_content = (repo / "calc.py").read_text(encoding="utf-8")

    p = await patch_svc.generate_patch(finding_id="f_app_1", project_root=repo)
    patch_svc.approve_patch(p.patch_id, PatchApprovalRequest())

    with mock_patch.object(os, "replace", side_effect=OSError("Simulated disk error")):
        with pytest.raises(HTTPException) as exc:
            patch_svc.apply_patch(patch_id=p.patch_id, project_root=repo)
        assert exc.value.status_code == 500

    assert (repo / "calc.py").read_text(encoding="utf-8") == original_content
    # No leftover temp files in repo
    assert not list(repo.glob(".gatekeeper_patch_*"))
