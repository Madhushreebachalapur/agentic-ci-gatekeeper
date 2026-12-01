"""Phase 5: End-to-end Phase 3 -> 4 -> 5 API integration, audit trail, & DB migration tests."""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

import pytest

from app.api.analysis import get_audit_history, submit_finding_decision
from app.api.dependencies import ServiceContainer, build_service_container
from app.api.patches import (
    apply_approved_patch,
    approve_patch,
    generate_patch_for_finding,
    get_patch_detail,
    get_patch_diff,
    list_patches,
)
from app.config.settings import Settings
from app.models.finding_schemas import AnalysisRunResponse, Finding
from app.models.patch_schemas import PatchApprovalRequest
from app.models.risk_schemas import SubmitDecisionRequest
from app.services.database import DatabaseService


@pytest.fixture()
def p5_container(tmp_path: Path) -> tuple[ServiceContainer, Path]:
    repo = tmp_path / "demo_repo"
    repo.mkdir()
    (repo / "calculator.py").write_text(
        "def add(a, b):\n    return a + b\n\ndef subtract(a, b):\n    return a - b - 1\n",
        encoding="utf-8",
    )
    settings = Settings(
        app_env="test",
        sqlite_db_path=tmp_path / "p5_int.db",
        reviewer_identity="ci-lead",
    )
    container = build_service_container(settings)
    container.project_service.open_project(str(repo))

    # Inject MockLLMProvider into patch_agent
    from app.ai_boundary.llm_provider import MockLLMProvider

    mock_resp = json.dumps({
        "edit_blocks": [
            {
                "target_start_line": 5,
                "target_end_line": 5,
                "original_text": "    return a - b - 1",
                "replacement_text": "    return a - b",
            }
        ],
        "explanation": "subtract has an extra - 1",
        "fix_rationale": "Removes - 1",
        "side_effects": "None",
        "signature_changed": False,
        "imports_changed": False,
    })
    container.patch_agent.provider = MockLLMProvider(default_responses=[mock_resp])
    return container, repo


@pytest.mark.anyio
async def test_phase3_to_4_to_5_end_to_end_with_audit_trail(
    p5_container: tuple[ServiceContainer, Path],
) -> None:
    container, repo = p5_container
    finding = Finding(
        finding_id="f_e2e_1",
        title="Incorrect subtract",
        category="Incorrect Calculation",
        severity="High",
        confidence="High",
        status="accepted",
        file_path="calculator.py",
        line_start=5,
        line_end=5,
        line_verified=True,
        affected_symbol="subtract",
        evidence="    return a - b - 1",
        description="Extra - 1",
        why_it_is_a_bug="Wrong arithmetic",
        expected_behavior="a - b",
        actual_behavior="a - b - 1",
        review_status="confirmed",
    )
    now = datetime.now(UTC)
    container.db.save_analysis_run(
        AnalysisRunResponse(
            run_id="run_e2e_1",
            project_root=str(repo),
            scope="entire_project",
            status="completed",
            started_at=now,
            completed_at=now,
            findings=[finding],
        )
    )
    container.approval_service.evaluate_findings_for_run(
        run_id="run_e2e_1", findings=[finding]
    )

    # Approve finding (Phase 4)
    await submit_finding_decision(
        finding_id="f_e2e_1",
        payload=SubmitDecisionRequest(decision="APPROVE", comment="Confirmed"),
        container=container,
    )

    # Generate patch (Phase 5)
    patch = await generate_patch_for_finding(finding_id="f_e2e_1", container=container)
    assert patch.status == "PENDING_REVIEW"

    # Retrieve & diff
    fetched = get_patch_detail(patch_id=patch.patch_id, container=container)
    assert fetched.patch_id == patch.patch_id
    diff = get_patch_diff(patch_id=patch.patch_id, container=container)
    assert "-    return a - b - 1" in diff.unified_diff
    assert "+    return a - b" in diff.unified_diff

    listed = list_patches(run_id="run_e2e_1", container=container)
    assert listed.total == 1

    # Approve patch (separate from finding approval)
    approved = await approve_patch(
        patch_id=patch.patch_id,
        payload=PatchApprovalRequest(comment="Looks clean"),
        container=container,
    )
    assert approved.status == "APPROVED"

    # Apply approved patch
    applied = await apply_approved_patch(patch_id=patch.patch_id, container=container)
    assert applied.status == "APPLIED"
    assert "return a - b\n" in (repo / "calculator.py").read_text(encoding="utf-8")

    # Verify complete audit trail
    audit = get_audit_history(run_id="run_e2e_1", limit=100, container=container)
    event_types = [e.event_type for e in audit.entries]
    assert "DECISION_SUBMITTED" in event_types
    assert "PATCH_GENERATED" in event_types
    assert "PATCH_APPROVED" in event_types
    assert "PATCH_APPLIED" in event_types


def test_sqlite_migration_safe_on_existing_db(tmp_path: Path) -> None:
    db_path = tmp_path / "legacy_p4.db"
    conn = sqlite3.connect(db_path)
    conn.execute(
        "CREATE TABLE analysis_runs (run_id TEXT PRIMARY KEY, project_root TEXT NOT NULL, "
        "scope TEXT NOT NULL, status TEXT NOT NULL)"
    )
    conn.execute(
        "INSERT INTO analysis_runs VALUES ('r1', '/tmp', 'entire_project', 'completed')"
    )
    conn.commit()
    conn.close()

    db = DatabaseService(db_path)
    assert db.get_patches_for_run("r1") == []
