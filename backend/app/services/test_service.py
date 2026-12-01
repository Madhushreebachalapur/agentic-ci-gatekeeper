"""Phase 6A Test Proposal Lifecycle Service: generation, validation, approval, & atomic apply."""

from __future__ import annotations

import logging
import os
import shutil
import tempfile
import threading
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi import HTTPException, status

from app.agents.test_agent import TestGenerationAgent, TestGenerationError
from app.config.settings import Settings
from app.models.finding_schemas import Finding
from app.models.patch_schemas import PatchProposal
from app.models.risk_schemas import ApprovalRecord, PolicyDecision, RiskAssessment
from app.models.test_schemas import (
    VALID_TEST_TRANSITIONS,
    TestApplyRequest,
    TestApprovalRequest,
    TestGenerateRequest,
    TestProposal,
    TestProposalStatus,
)
from app.patch_engine.diff_service import compute_unified_diff
from app.patch_engine.validator import compute_sha256, validate_target_file
from app.risk_engine.scoring_config import SCORING_RULES_VERSION
from app.services.audit_service import AuditService
from app.services.database import DatabaseService
from app.test_engine.validator import (
    TestValidationError,
    resolve_safe_test_path,
    validate_generated_tests,
)

logger = logging.getLogger(__name__)

WsBroadcastFn = Callable[[dict[str, Any]], Awaitable[None]]


def _norm_rel(path: str) -> str:
    return path.strip().replace("\\", "/").lstrip("./")


class TestProposalService:
    """Manages Phase 6A unit test generation, AST validation, HITL approval, and atomic apply."""

    def __init__(
        self,
        *,
        settings: Settings,
        db: DatabaseService,
        test_agent: TestGenerationAgent,
        audit_service: AuditService,
    ) -> None:
        self.settings = settings
        self.db = db
        self.test_agent = test_agent
        self.audit_service = audit_service
        self._lock = threading.RLock()
        self._in_flight_findings: set[str] = set()
        self._in_flight_applies: set[str] = set()

    def _load_context(
        self, finding_id: str, patch_id: str | None = None
    ) -> tuple[
        Finding,
        str,
        RiskAssessment | None,
        PolicyDecision | None,
        ApprovalRecord | None,
        PatchProposal | None,
    ]:
        finding_dict = self.db.get_finding_row(finding_id)
        if not finding_dict:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Finding '{finding_id}' not found.",
            )
        finding = Finding(**finding_dict)
        risk_row = self.db.get_risk_assessment_row(finding_id)
        approval_row = self.db.get_approval_record(finding_id)
        run_id = ""
        if risk_row:
            run_id = risk_row["run_id"]
        elif approval_row:
            run_id = approval_row["run_id"]

        assessment = RiskAssessment(**risk_row["assessment"]) if risk_row else None
        policy = PolicyDecision(**risk_row["policy"]) if risk_row else None
        approval = ApprovalRecord(**approval_row) if approval_row else None

        patch: PatchProposal | None = None
        if patch_id:
            p_dict = self.db.get_patch(patch_id)
            if not p_dict:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Patch '{patch_id}' not found.",
                )
            patch = PatchProposal(**p_dict)
        else:
            patches = self.db.get_patches_for_finding(finding_id)
            for p_dict in patches:
                cand = PatchProposal(**p_dict)
                if cand.status in {"APPLIED", "APPROVED", "PENDING_REVIEW"}:
                    patch = cand
                    break

        return finding, run_id, assessment, policy, approval, patch

    def _suggest_non_colliding_test_path(self, project_root: Path, source_file_path: str) -> str:
        stem = Path(source_file_path).stem
        candidate = f"tests/test_{stem}_fix.py"
        idx = 2
        while (project_root / candidate).exists():
            candidate = f"tests/test_{stem}_fix_{idx}.py"
            idx += 1
        return candidate

    def _collect_existing_tests_snippet(self, project_root: Path) -> str:
        snippets: list[str] = []
        for test_dir in (project_root / "tests", project_root / "test"):
            if not test_dir.is_dir():
                continue
            for py_file in sorted(test_dir.glob("test_*.py"))[:3]:
                try:
                    content = py_file.read_text(encoding="utf-8", errors="ignore")[:1500]
                    snippets.append(f"# {py_file.name}\n{content}")
                except OSError:
                    continue
        return "\n\n".join(snippets)

    def _transition_status(self, proposal: TestProposal, target_status: TestProposalStatus) -> None:
        allowed = VALID_TEST_TRANSITIONS.get(proposal.status, set())
        if target_status not in allowed:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    f"Invalid test proposal transition from '{proposal.status}' "
                    f"to '{target_status}'."
                ),
            )
        proposal.status = target_status
        proposal.updated_at = datetime.now(UTC)

    async def generate_tests(
        self,
        *,
        finding_id: str,
        project_root: Path,
        request: TestGenerateRequest | None = None,
        broadcast: WsBroadcastFn | None = None,
    ) -> TestProposal:
        req = request or TestGenerateRequest()

        with self._lock:
            if finding_id in self._in_flight_findings:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"Test generation already in progress for finding '{finding_id}'.",
                )

            finding, run_id, assessment, policy, _, patch = self._load_context(
                finding_id, req.patch_id
            )
            if finding.status != "accepted" or finding.review_status not in (
                "confirmed",
                "plausible",
            ):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Only accepted, reviewer-verified findings can generate tests.",
                )
            if policy and (policy.outcome == "BLOCK" or policy.hard_block):
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Blocked findings cannot generate automated tests.",
                )

            if not req.regenerate:
                existing = self.db.list_test_proposals(finding_id=finding_id, limit=20)
                for row in existing:
                    prop = TestProposal(**row)
                    if prop.status in {"GENERATED", "PENDING_REVIEW", "APPROVED", "APPLIED"}:
                        return prop

            if not self.test_agent.provider.is_configured:
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail=(
                        f"LLM provider '{self.test_agent.provider.provider_name}' is not "
                        "configured. Configure an API key in .env to generate tests."
                    ),
                )

            if patch and patch.original_code:
                original_code = patch.original_code
                patched_code = patch.proposed_code or None
            else:
                try:
                    _, _, original_code = validate_target_file(
                        project_root, finding.file_path, self.settings
                    )
                except Exception as exc:
                    raise HTTPException(
                        status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
                    ) from exc
                patched_code = None

            self._in_flight_findings.add(finding_id)

        suggested_path = self._suggest_non_colliding_test_path(project_root, finding.file_path)
        existing_ctx = self._collect_existing_tests_snippet(project_root)

        if broadcast:
            await broadcast({
                "type": "test_generation_started",
                "run_id": run_id,
                "finding_id": finding_id,
                "patch_id": patch.patch_id if patch else None,
            })

        try:
            agent_res = await self.test_agent.generate(
                finding=finding,
                original_code=original_code,
                patched_code=patched_code,
                existing_tests_context=existing_ctx,
                suggested_test_path=suggested_path,
            )

            try:
                norm_path, file_exists, val_res = validate_generated_tests(
                    project_root=project_root,
                    target_test_file=agent_res.output.target_test_file,
                    test_code=agent_res.output.test_code,
                    affected_symbol=finding.affected_symbol,
                    settings=self.settings,
                )
            except TestValidationError as exc:
                raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

            existing_hash: str | None = None
            existing_text = ""
            if file_exists:
                target_disk = project_root / norm_path
                existing_bytes = target_disk.read_bytes()
                existing_hash = compute_sha256(existing_bytes)
                existing_text = existing_bytes.decode("utf-8", errors="replace")

            unified_diff, _, _ = compute_unified_diff(
                norm_path, existing_text, agent_res.output.test_code
            )
            now = datetime.now(UTC)
            initial_status: TestProposalStatus = "PENDING_REVIEW" if val_res.valid else "FAILED"
            proposed_hash = compute_sha256(agent_res.output.test_code.encode("utf-8"))

            proposal = TestProposal(
                finding_id=finding_id,
                patch_id=patch.patch_id if patch else None,
                run_id=run_id,
                source_file_path=finding.file_path,
                affected_symbol=finding.affected_symbol,
                target_test_file=norm_path,
                test_cases=agent_res.output.test_cases,
                test_code=agent_res.output.test_code,
                unified_diff=unified_diff,
                coverage_notes=agent_res.output.coverage_notes,
                existing_file_hash=existing_hash,
                proposed_file_hash=proposed_hash,
                status=initial_status,
                model=agent_res.model,
                provider=agent_res.provider,
                prompt_version=agent_res.prompt_version,
                validation_results=val_res,
                failure_reason="; ".join(val_res.errors) if not val_res.valid else None,
                created_at=now,
                updated_at=now,
            )

            with self._lock:
                self.db.save_test_proposal(proposal)

            if not val_res.valid:
                self.audit_service.record_event(
                    event_type="TEST_GENERATION_FAILED",
                    run_id=run_id,
                    finding_id=finding_id,
                    actor=self.settings.reviewer_identity,
                    rules_version=SCORING_RULES_VERSION,
                    payload={
                        "test_proposal_id": proposal.test_proposal_id,
                        "errors": val_res.errors,
                    },
                )
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=f"Generated tests failed safety/validation: {proposal.failure_reason}",
                )

            self.audit_service.record_event(
                event_type="TEST_GENERATED",
                run_id=run_id,
                finding_id=finding_id,
                actor=self.settings.reviewer_identity,
                rules_version=SCORING_RULES_VERSION,
                payload={
                    "test_proposal_id": proposal.test_proposal_id,
                    "target_test_file": norm_path,
                    "test_count": len(proposal.test_cases),
                },
            )
            if broadcast:
                await broadcast({
                    "type": "test_generated",
                    "run_id": run_id,
                    "finding_id": finding_id,
                    "test_proposal_id": proposal.test_proposal_id,
                    "status": proposal.status,
                })
            return proposal

        except TestGenerationError as exc:
            self.audit_service.record_event(
                event_type="TEST_GENERATION_FAILED",
                run_id=run_id,
                finding_id=finding_id,
                actor=self.settings.reviewer_identity,
                rules_version=SCORING_RULES_VERSION,
                payload={"error": str(exc)},
            )
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)
            ) from exc
        finally:
            with self._lock:
                self._in_flight_findings.discard(finding_id)

    def get_proposal(self, test_proposal_id: str) -> TestProposal:
        row = self.db.get_test_proposal(test_proposal_id)
        if not row:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Test proposal '{test_proposal_id}' not found.",
            )
        return TestProposal(**row)

    def list_proposals(
        self,
        *,
        run_id: str | None = None,
        finding_id: str | None = None,
        patch_id: str | None = None,
    ) -> list[TestProposal]:
        rows = self.db.list_test_proposals(
            run_id=run_id, finding_id=finding_id, patch_id=patch_id
        )
        return [TestProposal(**r) for r in rows]

    def approve_proposal(
        self, test_proposal_id: str, request: TestApprovalRequest
    ) -> TestProposal:
        with self._lock:
            prop = self.get_proposal(test_proposal_id)
            if prop.status == "APPROVED":
                return prop
            self._transition_status(prop, "APPROVED")
            prop.reviewer_identity = self.settings.reviewer_identity
            prop.approval_comment = request.comment
            self.db.save_test_proposal(prop)
            self.audit_service.record_event(
                event_type="TEST_APPROVED",
                run_id=prop.run_id,
                finding_id=prop.finding_id,
                actor=self.settings.reviewer_identity,
                rules_version=SCORING_RULES_VERSION,
                payload={"test_proposal_id": prop.test_proposal_id, "comment": request.comment},
            )
            return prop

    def reject_proposal(
        self, test_proposal_id: str, request: TestApprovalRequest
    ) -> TestProposal:
        with self._lock:
            prop = self.get_proposal(test_proposal_id)
            if prop.status == "REJECTED":
                return prop
            self._transition_status(prop, "REJECTED")
            prop.reviewer_identity = self.settings.reviewer_identity
            prop.approval_comment = request.comment
            self.db.save_test_proposal(prop)
            self.audit_service.record_event(
                event_type="TEST_REJECTED",
                run_id=prop.run_id,
                finding_id=prop.finding_id,
                actor=self.settings.reviewer_identity,
                rules_version=SCORING_RULES_VERSION,
                payload={"test_proposal_id": prop.test_proposal_id, "comment": request.comment},
            )
            return prop

    def apply_proposal(
        self,
        *,
        test_proposal_id: str,
        project_root: Path,
        request: TestApplyRequest | None = None,
    ) -> TestProposal:
        req = request or TestApplyRequest()
        with self._lock:
            if test_proposal_id in self._in_flight_applies:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"Test proposal '{test_proposal_id}' is already being applied.",
                )
            self._in_flight_applies.add(test_proposal_id)

        try:
            with self._lock:
                prop = self.get_proposal(test_proposal_id)
                if prop.status != "APPROVED":
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail=(
                            f"Test proposal cannot be applied in status '{prop.status}'. "
                            "Explicit test approval is required first."
                        ),
                    )

                norm_target = _norm_rel(prop.target_test_file)
                if norm_target in {_norm_rel(p) for p in req.unsaved_paths}:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail=(
                            f"Target test file '{prop.target_test_file}' has unsaved changes "
                            "in the IDE editor. Save or discard edits first."
                        ),
                    )

                try:
                    _, target_path = resolve_safe_test_path(
                        project_root, prop.target_test_file, self.settings
                    )
                except TestValidationError as exc:
                    raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

                # No-overwrite & stale-hash protection
                if target_path.exists():
                    current_hash = compute_sha256(target_path.read_bytes())
                    if prop.existing_file_hash is None:
                        self._transition_status(prop, "STALE")
                        prop.stale_reason = (
                            "Target test file now exists on disk; refusing silent overwrite."
                        )
                        self.db.save_test_proposal(prop)
                        self.audit_service.record_event(
                            event_type="TEST_MARKED_STALE",
                            run_id=prop.run_id,
                            finding_id=prop.finding_id,
                            actor="system",
                            rules_version=SCORING_RULES_VERSION,
                            payload={"test_proposal_id": prop.test_proposal_id},
                        )
                        raise HTTPException(
                            status_code=status.HTTP_409_CONFLICT, detail=prop.stale_reason
                        )
                    if current_hash != prop.existing_file_hash:
                        self._transition_status(prop, "STALE")
                        prop.stale_reason = (
                            "Target test file changed on disk since generation (STALE)."
                        )
                        self.db.save_test_proposal(prop)
                        self.audit_service.record_event(
                            event_type="TEST_MARKED_STALE",
                            run_id=prop.run_id,
                            finding_id=prop.finding_id,
                            actor="system",
                            rules_version=SCORING_RULES_VERSION,
                            payload={"test_proposal_id": prop.test_proposal_id},
                        )
                        raise HTTPException(
                            status_code=status.HTTP_409_CONFLICT, detail=prop.stale_reason
                        )

                target_path.parent.mkdir(parents=True, exist_ok=True)
                data = prop.test_code.encode("utf-8")
                self._atomic_write(target_path, data, prop)

                resulting_hash = compute_sha256(target_path.read_bytes())
                self._transition_status(prop, "APPLIED")
                prop.resulting_file_hash = resulting_hash
                prop.applied_at = datetime.now(UTC)
                self.db.save_test_proposal(prop)
                self.audit_service.record_event(
                    event_type="TEST_APPLIED",
                    run_id=prop.run_id,
                    finding_id=prop.finding_id,
                    actor=self.settings.reviewer_identity,
                    rules_version=SCORING_RULES_VERSION,
                    payload={
                        "test_proposal_id": prop.test_proposal_id,
                        "target_test_file": prop.target_test_file,
                        "resulting_file_hash": resulting_hash,
                    },
                )
                return prop
        finally:
            with self._lock:
                self._in_flight_applies.discard(test_proposal_id)

    def _atomic_write(self, target_path: Path, data: bytes, prop: TestProposal) -> None:
        tmp_path: str | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="wb",
                dir=str(target_path.parent),
                prefix=".gatekeeper_test_",
                suffix=".tmp",
                delete=False,
            ) as tmp:
                tmp_path = tmp.name
                tmp.write(data)
                tmp.flush()
                os.fsync(tmp.fileno())
            if target_path.exists():
                shutil.copymode(str(target_path), tmp_path)
            os.replace(tmp_path, str(target_path))
        except Exception as exc:
            if tmp_path and os.path.exists(tmp_path):
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass
            self.audit_service.record_event(
                event_type="TEST_APPLY_FAILED",
                run_id=prop.run_id,
                finding_id=prop.finding_id,
                actor="system",
                rules_version=SCORING_RULES_VERSION,
                payload={"test_proposal_id": prop.test_proposal_id, "error": str(exc)},
            )
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Atomic test write failed: {exc}",
            ) from exc
