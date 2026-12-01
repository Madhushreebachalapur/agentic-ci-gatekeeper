"""Phase 6 MVP: Unit Test Generation, AST Scan, Isolated Execution, Validation & Commit Gate."""

from __future__ import annotations

import hashlib
import json
import os
from datetime import UTC, datetime
from pathlib import Path

import pytest
from fastapi import HTTPException

from app.agents.test_agent import TestGenerationError
from app.ai_boundary.llm_provider import MockLLMProvider, UnconfiguredLLMProvider
from app.api.analysis import submit_finding_decision
from app.api.dependencies import ServiceContainer, build_service_container
from app.api.patches import apply_approved_patch, approve_patch, generate_patch_for_finding
from app.api.tests_validation import (
    apply_test_proposal,
    approve_test_proposal,
    evaluate_commit_gate,
    generate_tests_for_finding,
    reject_test_proposal,
    run_post_patch_validation,
)
from app.config.settings import Settings
from app.models.finding_schemas import AnalysisRunResponse, Finding
from app.models.gate_schemas import GateEvaluateRequest
from app.models.patch_schemas import PatchApprovalRequest
from app.models.risk_schemas import SubmitDecisionRequest
from app.models.test_schemas import (
    PytestSuiteRunResult,
    TestApplyRequest,
    TestApprovalRequest,
    ValidationStartRequest,
)
from app.test_engine.executor import IsolatedPytestExecutor, build_scrubbed_env
from app.test_engine.validator import (
    TestValidationError,
    scan_test_ast_safety,
    validate_generated_tests,
)


def _tree_hashes(root: Path) -> dict[str, str]:
    return {
        str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }


def _make_container(tmp_path: Path, repo: Path) -> ServiceContainer:
    settings = Settings(
        app_env="test",
        sqlite_db_path=tmp_path / "p6_test.db",
        reviewer_identity="ci-tester",
        test_exec_timeout_seconds=10,
    )
    container = build_service_container(settings)
    container.project_service.open_project(str(repo))
    return container


def _seed_finding(container: ServiceContainer, repo: Path, finding: Finding, run_id: str) -> None:
    now = datetime.now(UTC)
    container.db.save_analysis_run(
        AnalysisRunResponse(
            run_id=run_id,
            project_root=str(repo),
            scope="entire_project",
            status="completed",
            started_at=now,
            completed_at=now,
            findings=[finding],
        )
    )
    container.approval_service.evaluate_findings_for_run(run_id=run_id, findings=[finding])


# ---------------------------------------------------------------------------
# 1. Deterministic Test Validation & AST Safety Scan
# ---------------------------------------------------------------------------


def test_validator_blocks_traversal_and_dangerous_constructs(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    repo.mkdir()
    settings = Settings(app_env="test")

    with pytest.raises(TestValidationError) as exc:
        validate_generated_tests(
            project_root=repo,
            target_test_file="../escape_test.py",
            test_code="def test_x():\n    assert subtract(3, 1) == 2\n",
            affected_symbol="subtract",
            settings=settings,
        )
    assert exc.value.status_code == 403

    bad_samples = [
        "import subprocess\ndef test_a():\n    subtract(1, 1)\n",
        "import os\ndef test_a():\n    os.system('echo hi')\n    subtract(1, 1)\n",
        "import socket\ndef test_a():\n    subtract(1, 1)\n",
        "def test_a():\n    eval('1+1')\n    subtract(1, 1)\n",
        "import shutil\ndef test_a():\n    shutil.rmtree('x')\n    subtract(1, 1)\n",
        "def test_a():\n    open('.env')\n    subtract(1, 1)\n",
    ]
    for code in bad_samples:
        ok, findings, _ = scan_test_ast_safety(code)
        assert ok is True
        assert len(findings) >= 1

    # Target symbol missing
    _, _, res = validate_generated_tests(
        project_root=repo,
        target_test_file="tests/test_calc_fix.py",
        test_code="def test_unrelated():\n    assert 1 + 1 == 2\n",
        affected_symbol="subtract",
        settings=settings,
    )
    assert not res.valid
    assert not res.exercises_target_symbol


@pytest.mark.anyio
async def test_test_agent_unconfigured_fails_honestly() -> None:
    from app.agents.test_agent import TestGenerationAgent

    settings = Settings(app_env="test", llm_provider="unconfigured")
    agent = TestGenerationAgent(provider=UnconfiguredLLMProvider(settings), settings=settings)
    f = Finding(
        finding_id="f_unconf",
        title="Bug",
        category="Logic Error",
        severity="Low",
        confidence="High",
        file_path="calc.py",
        evidence="return a - b - 1",
        description="d",
        why_it_is_a_bug="w",
        expected_behavior="e",
        actual_behavior="a",
    )
    with pytest.raises(TestGenerationError, match="not configured"):
        await agent.generate(
            finding=f,
            original_code="def subtract(a, b): return a - b - 1",
            patched_code=None,
            existing_tests_context="",
            suggested_test_path="tests/test_calc_fix.py",
        )


# ---------------------------------------------------------------------------
# 2. Isolated Pytest Execution Security & Outcomes
# ---------------------------------------------------------------------------


def test_scrubbed_env_excludes_secrets_and_real_tree_unchanged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("OPENAI_API_KEY", "sk-secret-value-should-not-leak")
    monkeypatch.setenv("GEMINI_API_KEY", "AIza-secret-should-not-leak")

    env = build_scrubbed_env(tmp_path)
    assert "OPENAI_API_KEY" not in env
    assert "GEMINI_API_KEY" not in env
    assert env["PYTHONDONTWRITEBYTECODE"] == "1"

    repo = tmp_path / "repo"
    (repo / "tests").mkdir(parents=True)
    (repo / ".env").write_text("OPENAI_API_KEY=sk-top-secret\n", encoding="utf-8")
    (repo / "calc.py").write_text("def subtract(a, b):\n    return a - b\n", encoding="utf-8")
    (repo / "tests" / "test_calc.py").write_text(
        "import os\nfrom pathlib import Path\nfrom calc import subtract\n\n"
        "def test_ok():\n"
        "    assert 'OPENAI_API_KEY' not in os.environ\n"
        "    assert not Path('.env').exists()\n"
        "    assert subtract(5, 2) == 3\n",
        encoding="utf-8",
    )

    before = _tree_hashes(repo)
    executor = IsolatedPytestExecutor(Settings(app_env="test", test_exec_timeout_seconds=15))
    res = executor.run_in_temp_copy(project_root=repo, target_paths=["tests/test_calc.py"])
    after = _tree_hashes(repo)

    assert res.status == "completed"
    assert res.collected == 1
    assert res.passed == 1
    assert before == after


def test_executor_zero_collected_is_not_pass_and_timeout_kills(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    (repo / "tests").mkdir(parents=True)
    (repo / "tests" / "test_empty.py").write_text("x = 1\n", encoding="utf-8")

    executor = IsolatedPytestExecutor(Settings(app_env="test", test_exec_timeout_seconds=2))
    empty_res = executor.run_in_temp_copy(project_root=repo, target_paths=["tests/test_empty.py"])
    assert empty_res.status != "completed"
    assert empty_res.collected == 0

    (repo / "tests" / "test_slow.py").write_text(
        "import time\ndef test_hang():\n    time.sleep(10)\n",
        encoding="utf-8",
    )
    timeout_res = executor.run_in_temp_copy(
        project_root=repo, target_paths=["tests/test_slow.py"], timeout_seconds=1
    )
    assert timeout_res.status == "timeout"


# ---------------------------------------------------------------------------
# 3. Lifecycle, Validation Outcomes, Commit Gate & Full End-to-End Pipeline
# ---------------------------------------------------------------------------


@pytest.mark.anyio
async def test_end_to_end_pipeline_and_commit_gate_stale_block(tmp_path: Path) -> None:
    repo = tmp_path / "demo_calc"
    repo.mkdir()
    (repo / "calculator.py").write_text(
        "def add(a, b):\n    return a + b\n\ndef subtract(a, b):\n    return a - b - 1\n",
        encoding="utf-8",
    )

    container = _make_container(tmp_path, repo)

    patch_json = json.dumps({
        "edit_blocks": [
            {
                "target_start_line": 5,
                "target_end_line": 5,
                "original_text": "    return a - b - 1",
                "replacement_text": "    return a - b",
            }
        ],
        "explanation": "subtract had an extra - 1",
        "fix_rationale": "Removes - 1",
        "side_effects": "None",
        "signature_changed": False,
        "imports_changed": False,
    })
    test_json = json.dumps({
        "target_test_file": "tests/test_calculator_fix.py",
        "test_cases": [
            {
                "name": "test_subtract_reproduction",
                "intent": "bug_reproduction",
                "description": "Verifies subtract(5, 2) == 3",
            },
            {
                "name": "test_subtract_zero",
                "intent": "boundary",
                "description": "Verifies subtract(0, 0) == 0",
            },
        ],
        "test_code": (
            "from calculator import subtract\n\n"
            "def test_subtract_reproduction():\n"
            "    assert subtract(5, 2) == 3\n\n"
            "def test_subtract_zero():\n"
            "    assert subtract(0, 0) == 0\n"
        ),
        "coverage_notes": "Covers bug reproduction and boundary case.",
    })
    container.patch_agent.provider = MockLLMProvider(default_responses=[patch_json])
    container.test_agent.provider = MockLLMProvider(default_responses=[test_json])

    finding = Finding(
        finding_id="f_e2e_p6",
        title="Incorrect subtraction",
        category="Incorrect Calculation",
        severity="Low",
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
        expected_behavior="return a - b",
        actual_behavior="return a - b - 1",
        review_status="confirmed",
    )
    _seed_finding(container, repo, finding, run_id="run_p6_e2e")

    # Patch generate -> approve -> apply
    patch = await generate_patch_for_finding(finding_id="f_e2e_p6", container=container)
    await approve_patch(
        patch_id=patch.patch_id,
        payload=PatchApprovalRequest(comment="OK"),
        container=container,
    )
    await apply_approved_patch(patch_id=patch.patch_id, container=container)

    # Test generate -> approve -> apply (with unsaved buffer & invalid transition checks)
    tprop = await generate_tests_for_finding(finding_id="f_e2e_p6", container=container)
    assert tprop.status == "PENDING_REVIEW"

    # Cannot apply before approval
    with pytest.raises(HTTPException) as exc_unapproved:
        await apply_test_proposal(test_proposal_id=tprop.test_proposal_id, container=container)
    assert exc_unapproved.value.status_code == 409

    await approve_test_proposal(
        test_proposal_id=tprop.test_proposal_id,
        payload=TestApprovalRequest(comment="Tests look good"),
        container=container,
    )

    # Unsaved editor buffer blocks apply
    with pytest.raises(HTTPException) as exc_unsaved:
        await apply_test_proposal(
            test_proposal_id=tprop.test_proposal_id,
            payload=TestApplyRequest(unsaved_paths=[tprop.target_test_file]),
            container=container,
        )
    assert exc_unsaved.value.status_code == 409

    applied_t = await apply_test_proposal(
        test_proposal_id=tprop.test_proposal_id, container=container
    )
    assert applied_t.status == "APPLIED"
    assert (repo / "tests" / "test_calculator_fix.py").is_file()

    # Invalid transition APPLIED -> REJECTED blocked
    with pytest.raises(HTTPException) as exc_inv:
        await reject_test_proposal(test_proposal_id=tprop.test_proposal_id, container=container)
    assert exc_inv.value.status_code == 409

    # Run post-patch validation -> PASS
    val_run = await run_post_patch_validation(
        payload=ValidationStartRequest(finding_id="f_e2e_p6"),
        container=container,
    )
    assert val_run.outcome == "PASS"
    assert val_run.post_patch_targeted is not None
    assert val_run.post_patch_targeted.passed == 2

    # Evaluate Commit Gate -> READY
    gate_ready = await evaluate_commit_gate(
        payload=GateEvaluateRequest(run_id="run_p6_e2e"),
        container=container,
    )
    assert gate_ready.outcome == "READY"

    # Modify validated file -> Gate MUST flip to BLOCKED (stale validation hash)
    (repo / "calculator.py").write_text(
        "def add(a, b):\n    return a + b\n\ndef subtract(a, b):\n    return a - b  # edited\n",
        encoding="utf-8",
    )
    gate_stale = await evaluate_commit_gate(
        payload=GateEvaluateRequest(run_id="run_p6_e2e"),
        container=container,
    )
    assert gate_stale.outcome == "BLOCKED"
    assert any("out of date" in r.lower() for r in gate_stale.blocking_reasons)


@pytest.mark.anyio
async def test_commit_gate_blocks_secrets_and_escalates_sensitive(tmp_path: Path) -> None:
    repo = tmp_path / "sec_repo"
    repo.mkdir()
    (repo / "auth_service.py").write_text(
        "API_KEY = 'sk-1234567890abcdef1234567890abcdef'\n"
        "def login(user):\n    return True\n",
        encoding="utf-8",
    )
    container = _make_container(tmp_path, repo)
    finding = Finding(
        finding_id="f_sec_1",
        title="Auth bypass",
        category="Logic Error",
        severity="High",
        confidence="High",
        status="accepted",
        file_path="auth_service.py",
        line_start=2,
        line_end=3,
        line_verified=True,
        affected_symbol="login",
        evidence="return True",
        description="Always returns True",
        why_it_is_a_bug="Bypasses auth",
        expected_behavior="Verify credentials",
        actual_behavior="Always True",
        review_status="confirmed",
    )
    _seed_finding(container, repo, finding, run_id="run_sec_1")
    await submit_finding_decision(
        finding_id="f_sec_1",
        payload=SubmitDecisionRequest(decision="APPROVE", comment="Reviewing"),
        container=container,
    )

    gate = await evaluate_commit_gate(
        payload=GateEvaluateRequest(run_id="run_sec_1"),
        container=container,
    )
    assert gate.outcome == "BLOCKED"
    # Secret value itself must never be printed in evidence
    joined = " ".join(c.evidence for c in gate.checks)
    assert "sk-1234567890" not in joined


def test_validation_engine_eval_inconclusive_on_zero_collected(tmp_path: Path) -> None:
    container = _make_container(tmp_path, tmp_path)
    outcome, cls, _, _ = container.validation_engine._evaluate_outcome(
        PytestSuiteRunResult(status="completed", collected=0, passed=0),
        None,
    )
    assert outcome == "INCONCLUSIVE"
    assert cls == "test_likely_wrong"
    assert os.path.exists(container.settings.sqlite_db_path)
