"""Phase 5 Patch Lifecycle Service: generation, validation, approval, staleness, & atomic apply."""

from __future__ import annotations

import ast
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

from app.agents.patch_agent import PatchGenerationAgent, PatchGenerationError
from app.config.settings import Settings
from app.models.finding_schemas import Finding
from app.models.patch_schemas import (
    VALID_PATCH_TRANSITIONS,
    PatchApplyRequest,
    PatchApprovalRequest,
    PatchGenerateRequest,
    PatchProposal,
    PatchStatus,
)
from app.models.risk_schemas import ApprovalRecord, PolicyDecision, RiskAssessment
from app.patch_engine.eligibility import PatchEligibilityService
from app.patch_engine.validator import (
    PatchValidationError,
    apply_edit_blocks_deterministically,
    compute_sha256,
    validate_patch_proposal,
    validate_target_file,
)
from app.risk_engine.policy_engine import PolicyEngine
from app.risk_engine.risk_scorer import RiskScoringEngine
from app.risk_engine.scoring_config import SCORING_RULES_VERSION
from app.services.audit_service import AuditService
from app.services.database import DatabaseService

logger = logging.getLogger(__name__)

WsBroadcastFn = Callable[[dict[str, Any]], Awaitable[None]]


def _norm_rel(path: str) -> str:
    return path.strip().replace("\\", "/").lstrip("./")


class PatchService:
    """Orchestrates Phase 5 patch generation, validation, HITL approval, and atomic apply."""

    def __init__(
        self,
        *,
        settings: Settings,
        db: DatabaseService,
        eligibility_service: PatchEligibilityService,
        patch_agent: PatchGenerationAgent,
        risk_scorer: RiskScoringEngine,
        policy_engine: PolicyEngine,
        audit_service: AuditService,
    ) -> None:
        self.settings = settings
        self.db = db
        self.eligibility_service = eligibility_service
        self.patch_agent = patch_agent
        self.risk_scorer = risk_scorer
        self.policy_engine = policy_engine
        self.audit_service = audit_service
        self._lock = threading.RLock()
        self._in_flight_findings: set[str] = set()
        self._in_flight_applies: set[str] = set()

    def _load_finding_context(
        self,
        finding_id: str,
        *,
        re_evaluate_policy: bool = False,
    ) -> tuple[Finding, str, RiskAssessment | None, PolicyDecision | None, ApprovalRecord | None]:
        finding_dict = self.db.get_finding_row(finding_id)
        if not finding_dict:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Finding '{finding_id}' not found.",
            )
        finding = Finding(**finding_dict)
        run_row = self.db.get_analysis_run(finding_dict.get("run_id") or "")
        # Fallback: find run_id from risk row or approval row if not in data_json
        risk_row = self.db.get_risk_assessment_row(finding_id)
        approval_row = self.db.get_approval_record(finding_id)
        run_id = ""
        if risk_row:
            run_id = risk_row["run_id"]
        elif approval_row:
            run_id = approval_row["run_id"]
        elif run_row:
            run_id = run_row["run_id"]

        assessment: RiskAssessment | None = (
            RiskAssessment(**risk_row["assessment"]) if risk_row else None
        )
        policy: PolicyDecision | None = (
            PolicyDecision(**risk_row["policy"]) if risk_row else None
        )
        approval: ApprovalRecord | None = (
            ApprovalRecord(**approval_row) if approval_row else None
        )

        if re_evaluate_policy and run_id:
            assessment = self.risk_scorer.assess(finding=finding, run_id=run_id)
            policy = self.policy_engine.evaluate(finding=finding, assessment=assessment)

        return finding, run_id, assessment, policy, approval

    def _transition_status(self, patch: PatchProposal, target_status: PatchStatus) -> None:
        allowed = VALID_PATCH_TRANSITIONS.get(patch.status, set())
        if target_status not in allowed:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=(
                    f"Invalid patch status transition from '{patch.status}' "
                    f"to '{target_status}'."
                ),
            )
        patch.status = target_status
        patch.updated_at = datetime.now(UTC)

    def _build_context_summary(self, finding: Finding) -> str:
        parts: list[str] = []
        if finding.related_files:
            parts.append("Related files: " + ", ".join(finding.related_files))
        if finding.related_symbols:
            parts.append("Related symbols: " + ", ".join(finding.related_symbols))
        if finding.reviewer_notes:
            parts.append(f"Reviewer notes: {finding.reviewer_notes}")
        return "\n".join(parts)

    async def generate_patch(
        self,
        *,
        finding_id: str,
        project_root: Path,
        request: PatchGenerateRequest | None = None,
        broadcast: WsBroadcastFn | None = None,
    ) -> PatchProposal:
        req = request or PatchGenerateRequest()

        with self._lock:
            if finding_id in self._in_flight_findings:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"Patch generation already in progress for finding '{finding_id}'.",
                )

            finding, run_id, assessment, policy, approval = self._load_finding_context(
                finding_id, re_evaluate_policy=True
            )
            elig = self.eligibility_service.check_eligibility(
                finding=finding,
                assessment=assessment,
                policy=policy,
                approval=approval,
            )
            if not elig.eligible:
                code = (
                    status.HTTP_403_FORBIDDEN
                    if elig.hard_blocked or elig.requires_finding_approval
                    else status.HTTP_400_BAD_REQUEST
                )
                raise HTTPException(status_code=code, detail="; ".join(elig.reasons))

            existing_patches = self.db.get_patches_for_finding(finding_id)
            superseded_patch: PatchProposal | None = None
            for p_dict in existing_patches:
                p = PatchProposal(**p_dict)
                if p.status in {"GENERATED", "PENDING_REVIEW", "APPROVED"} and not req.regenerate:
                    return p
                if p.status == "STALE" and superseded_patch is None:
                    superseded_patch = p

            if not self.patch_agent.provider.is_configured:
                raise HTTPException(
                    status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                    detail=(
                        f"LLM provider '{self.patch_agent.provider.provider_name}' is not "
                        "configured. Configure an API key in .env to generate patches."
                    ),
                )

            try:
                _, raw_bytes, original_text = validate_target_file(
                    project_root, finding.file_path, self.settings
                )
            except PatchValidationError as exc:
                raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

            self._in_flight_findings.add(finding_id)

        assert assessment is not None and policy is not None
        original_hash = compute_sha256(raw_bytes)
        context_summary = self._build_context_summary(finding)

        if broadcast:
            await broadcast({
                "type": "patch_generation_started",
                "run_id": run_id,
                "finding_id": finding_id,
                "file_path": finding.file_path,
            })

        try:
            agent_result = await self.patch_agent.generate(
                finding=finding,
                assessment=assessment,
                policy=policy,
                source_text=original_text,
                context_summary=context_summary,
            )

            proposed_text, unified_diff, val_result = validate_patch_proposal(
                finding=finding,
                original_text=original_text,
                edit_blocks=agent_result.output.edit_blocks,
                imports_changed=agent_result.output.imports_changed,
                settings=self.settings,
            )

            now = datetime.now(UTC)
            proposed_hash = compute_sha256(proposed_text.encode("utf-8"))
            initial_status: PatchStatus = "PENDING_REVIEW" if val_result.valid else "FAILED"

            proposal = PatchProposal(
                finding_id=finding_id,
                finding_fingerprint=finding.fingerprint or "",
                run_id=run_id,
                file_path=finding.file_path,
                affected_symbol=finding.affected_symbol,
                original_code=original_text,
                proposed_code=proposed_text if val_result.valid else "",
                unified_diff=unified_diff if val_result.valid else "",
                lines_added=val_result.lines_added,
                lines_removed=val_result.lines_removed,
                edit_blocks=agent_result.output.edit_blocks,
                explanation=agent_result.output.explanation,
                fix_rationale=agent_result.output.fix_rationale,
                side_effects=agent_result.output.side_effects,
                signature_changed=agent_result.output.signature_changed,
                imports_changed=agent_result.output.imports_changed,
                risk_level=assessment.risk_level,
                risk_score=assessment.risk_score,
                policy_outcome=policy.outcome,
                status=initial_status,
                original_file_hash=original_hash,
                proposed_file_hash=proposed_hash if val_result.valid else "",
                model=agent_result.model,
                provider=agent_result.provider,
                prompt_version=agent_result.prompt_version,
                validation_results=val_result,
                flags=assessment.impact_flags.model_dump(),
                failure_reason="; ".join(val_result.errors) if not val_result.valid else None,
                supersedes=superseded_patch.patch_id if superseded_patch else None,
                created_at=now,
                updated_at=now,
            )

            with self._lock:
                self.db.save_patch(proposal)
                if superseded_patch and val_result.valid:
                    superseded_patch.superseded_by = proposal.patch_id
                    superseded_patch.updated_at = now
                    self.db.save_patch(superseded_patch)

            if not val_result.valid:
                self.audit_service.record_event(
                    event_type="PATCH_GENERATION_FAILED",
                    run_id=run_id,
                    finding_id=finding_id,
                    actor=self.settings.reviewer_identity,
                    rules_version=SCORING_RULES_VERSION,
                    payload={
                        "patch_id": proposal.patch_id,
                        "errors": val_result.errors,
                    },
                )
                if broadcast:
                    await broadcast({
                        "type": "patch_generation_failed",
                        "run_id": run_id,
                        "finding_id": finding_id,
                        "patch_id": proposal.patch_id,
                        "error": proposal.failure_reason,
                    })
                raise HTTPException(
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                    detail=(
                        "Generated patch failed deterministic validation: "
                        f"{proposal.failure_reason}"
                    ),
                )

            self.audit_service.record_event(
                event_type="PATCH_GENERATED",
                run_id=run_id,
                finding_id=finding_id,
                actor=self.settings.reviewer_identity,
                rules_version=SCORING_RULES_VERSION,
                payload={
                    "patch_id": proposal.patch_id,
                    "file_path": proposal.file_path,
                    "lines_added": proposal.lines_added,
                    "lines_removed": proposal.lines_removed,
                    "model": proposal.model,
                    "prompt_version": proposal.prompt_version,
                },
            )
            if broadcast:
                await broadcast({
                    "type": "patch_generated",
                    "run_id": run_id,
                    "finding_id": finding_id,
                    "patch_id": proposal.patch_id,
                    "status": proposal.status,
                })
            return proposal

        except PatchGenerationError as exc:
            self.audit_service.record_event(
                event_type="PATCH_GENERATION_FAILED",
                run_id=run_id,
                finding_id=finding_id,
                actor=self.settings.reviewer_identity,
                rules_version=SCORING_RULES_VERSION,
                payload={"error": str(exc)},
            )
            if broadcast:
                await broadcast({
                    "type": "patch_generation_failed",
                    "run_id": run_id,
                    "finding_id": finding_id,
                    "error": str(exc),
                })
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=str(exc),
            ) from exc
        finally:
            with self._lock:
                self._in_flight_findings.discard(finding_id)

    def get_patch(self, patch_id: str) -> PatchProposal:
        data = self.db.get_patch(patch_id)
        if not data:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Patch '{patch_id}' not found.",
            )
        return PatchProposal(**data)

    def list_patches(
        self,
        *,
        run_id: str | None = None,
        finding_id: str | None = None,
        patch_status: str | None = None,
    ) -> list[PatchProposal]:
        rows = self.db.list_patches(run_id=run_id, finding_id=finding_id, status=patch_status)
        return [PatchProposal(**r) for r in rows]

    def approve_patch(self, patch_id: str, request: PatchApprovalRequest) -> PatchProposal:
        with self._lock:
            patch = self.get_patch(patch_id)
            if patch.status == "APPROVED":
                return patch

            # Re-evaluate eligibility at approval time
            finding, _, assessment, policy, approval = self._load_finding_context(
                patch.finding_id, re_evaluate_policy=True
            )
            elig = self.eligibility_service.check_eligibility(
                finding=finding,
                assessment=assessment,
                policy=policy,
                approval=approval,
            )
            if not elig.eligible:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Patch is no longer eligible for approval: " + "; ".join(elig.reasons),
                )

            self._transition_status(patch, "APPROVED")
            patch.reviewer_identity = self.settings.reviewer_identity
            patch.approval_comment = request.comment
            self.db.save_patch(patch)

            self.audit_service.record_event(
                event_type="PATCH_APPROVED",
                run_id=patch.run_id,
                finding_id=patch.finding_id,
                actor=self.settings.reviewer_identity,
                rules_version=SCORING_RULES_VERSION,
                payload={"patch_id": patch.patch_id, "comment": request.comment},
            )
            return patch

    def reject_patch(self, patch_id: str, request: PatchApprovalRequest) -> PatchProposal:
        with self._lock:
            patch = self.get_patch(patch_id)
            if patch.status == "REJECTED":
                return patch

            self._transition_status(patch, "REJECTED")
            patch.reviewer_identity = self.settings.reviewer_identity
            patch.approval_comment = request.comment
            self.db.save_patch(patch)

            self.audit_service.record_event(
                event_type="PATCH_REJECTED",
                run_id=patch.run_id,
                finding_id=patch.finding_id,
                actor=self.settings.reviewer_identity,
                rules_version=SCORING_RULES_VERSION,
                payload={"patch_id": patch.patch_id, "comment": request.comment},
            )
            return patch

    def apply_patch(
        self,
        *,
        patch_id: str,
        project_root: Path,
        request: PatchApplyRequest | None = None,
    ) -> PatchProposal:
        req = request or PatchApplyRequest()

        with self._lock:
            if patch_id in self._in_flight_applies:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"Patch '{patch_id}' is already being applied.",
                )
            self._in_flight_applies.add(patch_id)

        try:
            with self._lock:
                patch = self.get_patch(patch_id)

                if patch.status != "APPROVED":
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail=(
                            f"Patch cannot be applied in status '{patch.status}'. "
                            "Explicit patch approval is required before applying."
                        ),
                    )

                # Unsaved editor buffer protection
                norm_target = _norm_rel(patch.file_path)
                unsaved_set = {_norm_rel(p) for p in req.unsaved_paths}
                if norm_target in unsaved_set:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail=(
                            f"Target file '{patch.file_path}' has unsaved changes in the IDE "
                            "editor. Save or discard editor edits before applying a patch."
                        ),
                    )

                # Re-evaluate eligibility at apply time
                finding, _, assessment, policy, approval = self._load_finding_context(
                    patch.finding_id, re_evaluate_policy=True
                )
                elig = self.eligibility_service.check_eligibility(
                    finding=finding,
                    assessment=assessment,
                    policy=policy,
                    approval=approval,
                )
                if not elig.eligible:
                    raise HTTPException(
                        status_code=status.HTTP_403_FORBIDDEN,
                        detail="Patch is no longer eligible to apply: " + "; ".join(elig.reasons),
                    )

                # Re-validate target file path security and existence
                try:
                    target_path, current_bytes, current_text = validate_target_file(
                        project_root, patch.file_path, self.settings
                    )
                except PatchValidationError as exc:
                    raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc

                # Staleness check via SHA-256
                current_hash = compute_sha256(current_bytes)
                if current_hash != patch.original_file_hash or (
                    req.expected_original_hash and req.expected_original_hash != current_hash
                ):
                    self._transition_status(patch, "STALE")
                    patch.stale_reason = (
                        "Target file content changed on disk after patch generation."
                    )
                    self.db.save_patch(patch)
                    self.audit_service.record_event(
                        event_type="PATCH_MARKED_STALE",
                        run_id=patch.run_id,
                        finding_id=patch.finding_id,
                        actor="system",
                        rules_version=SCORING_RULES_VERSION,
                        payload={
                            "patch_id": patch.patch_id,
                            "expected_hash": patch.original_file_hash,
                            "actual_hash": current_hash,
                        },
                    )
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail=(
                            f"Target file '{patch.file_path}' changed since patch generation; "
                            "patch marked STALE. Regenerate against the latest file."
                        ),
                    )

                # Re-verify edit blocks & syntax before atomic write
                proposed_text, edit_errors = apply_edit_blocks_deterministically(
                    current_text, patch.edit_blocks
                )
                if edit_errors:
                    self._transition_status(patch, "FAILED")
                    patch.failure_reason = "; ".join(edit_errors)
                    self.db.save_patch(patch)
                    raise HTTPException(
                        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                        detail=patch.failure_reason,
                    )

                if patch.file_path.lower().endswith(".py"):
                    try:
                        ast.parse(proposed_text)
                    except SyntaxError as exc:
                        self._transition_status(patch, "FAILED")
                        patch.failure_reason = f"Syntax error on apply: {exc.msg}"
                        self.db.save_patch(patch)
                        raise HTTPException(
                            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                            detail=patch.failure_reason,
                        ) from exc

                proposed_bytes = proposed_text.encode("utf-8")
                self._atomic_write(target_path, proposed_bytes, patch)

                resulting_hash = compute_sha256(target_path.read_bytes())
                self._transition_status(patch, "APPLIED")
                patch.resulting_file_hash = resulting_hash
                patch.applied_at = datetime.now(UTC)
                self.db.save_patch(patch)

                self.audit_service.record_event(
                    event_type="PATCH_APPLIED",
                    run_id=patch.run_id,
                    finding_id=patch.finding_id,
                    actor=self.settings.reviewer_identity,
                    rules_version=SCORING_RULES_VERSION,
                    payload={
                        "patch_id": patch.patch_id,
                        "file_path": patch.file_path,
                        "original_file_hash": patch.original_file_hash,
                        "resulting_file_hash": resulting_hash,
                    },
                )
                return patch
        finally:
            with self._lock:
                self._in_flight_applies.discard(patch_id)

    def _atomic_write(
        self,
        target_path: Path,
        data: bytes,
        patch: PatchProposal,
    ) -> None:
        """Write to a temp file in the same directory, fsync, and os.replace atomically."""
        tmp_path: str | None = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="wb",
                dir=str(target_path.parent),
                prefix=".gatekeeper_patch_",
                suffix=".tmp",
                delete=False,
            ) as tmp:
                tmp_path = tmp.name
                tmp.write(data)
                tmp.flush()
                os.fsync(tmp.fileno())

            shutil.copymode(str(target_path), tmp_path)
            os.replace(tmp_path, str(target_path))
        except Exception as exc:
            if tmp_path and os.path.exists(tmp_path):
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass
            self.audit_service.record_event(
                event_type="PATCH_APPLY_FAILED",
                run_id=patch.run_id,
                finding_id=patch.finding_id,
                actor="system",
                rules_version=SCORING_RULES_VERSION,
                payload={"patch_id": patch.patch_id, "error": str(exc)},
            )
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail=f"Atomic file write failed; original file left intact: {exc}",
            ) from exc
