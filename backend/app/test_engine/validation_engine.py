"""Phase 6A Post-Patch Validation Engine (post-patch only; pre-patch comparison not in MVP)."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi import HTTPException, status

from app.config.settings import Settings
from app.models.finding_schemas import Finding
from app.models.patch_schemas import PatchProposal
from app.models.test_schemas import (
    FailureClassification,
    PytestSuiteRunResult,
    TestProposal,
    ValidationOutcome,
    ValidationRun,
    ValidationStartRequest,
)
from app.patch_engine.validator import compute_sha256
from app.risk_engine.scoring_config import SCORING_RULES_VERSION
from app.services.audit_service import AuditService
from app.services.database import DatabaseService
from app.test_engine.executor import IsolatedPytestExecutor

WsBroadcastFn = Callable[[dict[str, Any]], Awaitable[None]]


class ValidationEngine:
    """Runs isolated post-patch pytest validation and records evidence-backed outcomes.

    Note: Post-patch validation only in this MVP; pre-patch reproduction comparison
    is not implemented.
    """

    def __init__(
        self,
        *,
        settings: Settings,
        db: DatabaseService,
        executor: IsolatedPytestExecutor,
        audit_service: AuditService,
    ) -> None:
        self.settings = settings
        self.db = db
        self.executor = executor
        self.audit_service = audit_service

    def _discover_regression_paths(
        self, project_root: Path, exclude_rel: str
    ) -> list[str]:
        norm_excl = exclude_rel.replace("\\", "/")
        paths: list[str] = []
        for test_dir in (project_root / "tests", project_root / "test"):
            if not test_dir.is_dir():
                continue
            for py_file in sorted(test_dir.rglob("test_*.py")):
                rel = str(py_file.relative_to(project_root)).replace("\\", "/")
                if rel != norm_excl:
                    paths.append(rel)
        return paths

    async def run_validation(
        self,
        *,
        project_root: Path,
        request: ValidationStartRequest,
        broadcast: WsBroadcastFn | None = None,
    ) -> ValidationRun:
        finding_dict = self.db.get_finding_row(request.finding_id)
        if not finding_dict:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Finding '{request.finding_id}' not found.",
            )
        finding = Finding(**finding_dict)
        risk_row = self.db.get_risk_assessment_row(request.finding_id)
        run_id = risk_row["run_id"] if risk_row else ""

        patch: PatchProposal | None = None
        if request.patch_id:
            p_dict = self.db.get_patch(request.patch_id)
            if p_dict:
                patch = PatchProposal(**p_dict)
        else:
            for p_dict in self.db.get_patches_for_finding(request.finding_id):
                cand = PatchProposal(**p_dict)
                if cand.status == "APPLIED":
                    patch = cand
                    break

        test_prop: TestProposal | None = None
        if request.test_proposal_id:
            t_dict = self.db.get_test_proposal(request.test_proposal_id)
            if t_dict:
                test_prop = TestProposal(**t_dict)
        else:
            for t_dict in self.db.list_test_proposals(finding_id=request.finding_id, limit=20):
                cand_t = TestProposal(**t_dict)
                if cand_t.status == "APPLIED":
                    test_prop = cand_t
                    break

        if not test_prop or test_prop.status != "APPLIED":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="An APPLIED test proposal is required before running validation.",
            )

        now = datetime.now(UTC)
        validation = ValidationRun(
            run_id=run_id,
            finding_id=request.finding_id,
            patch_id=patch.patch_id if patch else None,
            test_proposal_id=test_prop.test_proposal_id,
            outcome="NOT_RUN",
            created_at=now,
            metadata={"mode": "post_patch_only", "pre_patch_implemented": False},
        )

        self.audit_service.record_event(
            event_type="VALIDATION_STARTED",
            run_id=run_id,
            finding_id=request.finding_id,
            actor=self.settings.reviewer_identity,
            rules_version=SCORING_RULES_VERSION,
            payload={
                "validation_id": validation.validation_id,
                "patch_id": validation.patch_id,
                "test_proposal_id": validation.test_proposal_id,
            },
        )
        if broadcast:
            await broadcast({
                "type": "validation_started",
                "run_id": run_id,
                "finding_id": request.finding_id,
                "validation_id": validation.validation_id,
            })

        # Record SHA-256 hashes of tested source & test files
        hashes: dict[str, str] = {}
        src_disk = project_root / finding.file_path
        if src_disk.is_file():
            hashes[finding.file_path.replace("\\", "/")] = compute_sha256(src_disk.read_bytes())
        test_disk = project_root / test_prop.target_test_file
        if test_disk.is_file():
            hashes[test_prop.target_test_file.replace("\\", "/")] = compute_sha256(
                test_disk.read_bytes()
            )
        validation.tested_file_hashes = hashes

        # Run targeted tests in isolated temp copy
        targeted_res = self.executor.run_in_temp_copy(
            project_root=project_root,
            target_paths=[test_prop.target_test_file],
        )
        validation.post_patch_targeted = targeted_res

        regression_res: PytestSuiteRunResult | None = None
        if request.include_regression_suite and targeted_res.status == "completed":
            reg_paths = self._discover_regression_paths(
                project_root, test_prop.target_test_file
            )
            if reg_paths:
                regression_res = self.executor.run_in_temp_copy(
                    project_root=project_root,
                    target_paths=reg_paths,
                )
                validation.post_patch_regression = regression_res

        outcome, classification, reasons, new_regs = self._evaluate_outcome(
            targeted_res, regression_res
        )
        validation.outcome = outcome
        validation.failure_classification = classification
        validation.reasons = reasons
        validation.new_regressions = new_regs
        validation.completed_at = datetime.now(UTC)
        self.db.save_validation_run(validation)

        self.audit_service.record_event(
            event_type="VALIDATION_COMPLETED",
            run_id=run_id,
            finding_id=request.finding_id,
            actor="system",
            rules_version=SCORING_RULES_VERSION,
            payload={
                "validation_id": validation.validation_id,
                "outcome": validation.outcome,
                "classification": validation.failure_classification,
            },
        )
        if broadcast:
            await broadcast({
                "type": "validation_completed",
                "run_id": run_id,
                "finding_id": request.finding_id,
                "validation_id": validation.validation_id,
                "outcome": validation.outcome,
            })

        return validation

    def _evaluate_outcome(
        self,
        targeted: PytestSuiteRunResult,
        regression: PytestSuiteRunResult | None,
    ) -> tuple[ValidationOutcome, FailureClassification, list[str], list[str]]:
        reasons: list[str] = []
        new_regs: list[str] = []

        if targeted.status == "not_run":
            reasons.append(targeted.error_message or "Targeted tests did not run.")
            return "NOT_RUN", "environment_error", reasons, new_regs

        if targeted.status == "timeout":
            reasons.append(targeted.error_message or "Targeted test execution timed out.")
            return "FAIL", "environment_error", reasons, new_regs

        if targeted.status in ("collection_error", "internal_error"):
            reasons.append(
                targeted.error_message or "Pytest collection or internal error occurred."
            )
            return "FAIL", "test_likely_wrong", reasons, new_regs

        if targeted.collected == 0:
            reasons.append("Zero tests collected; cannot pass with 0 collected tests.")
            return "INCONCLUSIVE", "test_likely_wrong", reasons, new_regs

        if targeted.failed > 0 or targeted.errors > 0 or targeted.status == "failed":
            reasons.append(
                f"Targeted tests failed ({targeted.failed} failed, {targeted.errors} errors "
                f"out of {targeted.collected})."
            )
            return "FAIL", "patch_likely_wrong", reasons, new_regs

        if regression is not None:
            if regression.status in ("failed", "collection_error", "timeout"):
                failed_names = [
                    t.nodeid for t in regression.tests if t.outcome in ("failed", "error")
                ]
                new_regs.extend(failed_names)
                reasons.append(
                    f"Existing related tests failed post-patch ({len(failed_names)} failures)."
                )
                return "FAIL", "patch_likely_wrong", reasons, new_regs

        reasons.append(
            f"Post-patch targeted tests passed ({targeted.passed}/{targeted.collected} passed). "
            "Note: post-patch validation only (pre-patch comparison not implemented)."
        )
        return "PASS", "none", reasons, new_regs
