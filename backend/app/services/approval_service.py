"""HITL Approval Workflow Service with explicit state machine, staleness, and locking."""

from __future__ import annotations

import hashlib
import threading
from datetime import UTC, datetime

from fastapi import HTTPException, status

from app.config.settings import Settings
from app.context_engine.scanner import ScanArtifact
from app.models.finding_schemas import Finding
from app.models.risk_schemas import (
    ApprovalDecisionType,
    ApprovalRecord,
    ApprovalState,
    RunApprovalSummary,
    SubmitDecisionRequest,
)
from app.risk_engine.policy_engine import PolicyEngine
from app.risk_engine.risk_scorer import RiskScoringEngine
from app.risk_engine.scoring_config import SCORING_RULES_VERSION
from app.services.audit_service import AuditService
from app.services.database import DatabaseService


def compute_finding_fingerprint(finding: Finding) -> str:
    """Compute a deterministic fingerprint to correlate findings across runs.

    Uses file_path + affected_symbol + category + whitespace-normalized evidence.
    """
    norm_evidence = " ".join((finding.evidence or "").split())
    sym = finding.affected_symbol or ""
    raw = f"{finding.file_path}::{sym}::{finding.category}::{norm_evidence}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


_DECISION_TO_STATE: dict[ApprovalDecisionType, ApprovalState] = {
    "APPROVE": "APPROVED",
    "REJECT": "REJECTED",
    "REQUEST_CHANGES": "CHANGES_REQUESTED",
}

_VALID_TRANSITIONS: dict[ApprovalState, set[ApprovalState]] = {
    "PENDING": {"APPROVED", "REJECTED", "CHANGES_REQUESTED"},
    "CHANGES_REQUESTED": {"APPROVED", "REJECTED", "CHANGES_REQUESTED"},
    "APPROVED": set(),
    "REJECTED": set(),
    "BLOCKED": set(),
    "NOT_APPLICABLE": set(),
    "STALE": set(),
}


class ApprovalService:
    """Manages deterministic risk/policy post-processing and HITL approval decisions."""

    def __init__(
        self,
        settings: Settings,
        db: DatabaseService,
        risk_scorer: RiskScoringEngine,
        policy_engine: PolicyEngine,
        audit_service: AuditService,
    ) -> None:
        self.settings = settings
        self.db = db
        self.risk_scorer = risk_scorer
        self.policy_engine = policy_engine
        self.audit_service = audit_service
        self._lock = threading.RLock()

    def evaluate_findings_for_run(
        self,
        *,
        run_id: str,
        findings: list[Finding],
        artifact: ScanArtifact | None = None,
    ) -> RunApprovalSummary:
        """Run deterministic risk scoring + policy evaluation + HITL state init."""
        now = datetime.now(UTC)
        with self._lock:
            for finding in findings:
                fp = compute_finding_fingerprint(finding)
                finding.fingerprint = fp

                # Mark prior non-stale decisions with same fingerprint as STALE
                stale_rows = self.db.mark_stale_prior_decisions(
                    fingerprint=fp,
                    current_run_id=run_id,
                    reason=f"Superseded by newer analysis run {run_id}",
                    updated_at=now.isoformat(),
                )
                for sr in stale_rows:
                    self.audit_service.record_event(
                        event_type="DECISION_MARKED_STALE",
                        run_id=sr["run_id"],
                        finding_id=sr["finding_id"],
                        actor="system",
                        rules_version=SCORING_RULES_VERSION,
                        payload={
                            "superseded_by_run_id": run_id,
                            "fingerprint": fp,
                            "previous_state": sr["state"],
                        },
                    )

                assessment = self.risk_scorer.assess(
                    finding=finding,
                    run_id=run_id,
                    artifact=artifact,
                )
                policy = self.policy_engine.evaluate(finding=finding, assessment=assessment)

                initial_state: ApprovalState
                if policy.outcome == "BLOCK":
                    initial_state = "BLOCKED"
                elif policy.outcome == "ALLOW_AUTO_FIX":
                    initial_state = "NOT_APPLICABLE"
                else:
                    initial_state = "PENDING"

                approval = ApprovalRecord(
                    finding_id=finding.finding_id,
                    run_id=run_id,
                    fingerprint=fp,
                    state=initial_state,
                    decision=None,
                    comment="",
                    reviewer_identity=self.settings.reviewer_identity,
                    risk_score=assessment.risk_score,
                    risk_level=assessment.risk_level,
                    policy_outcome=policy.outcome,
                    rules_version=assessment.rules_version,
                    is_stale=False,
                    updated_at=now,
                )

                self.db.save_risk_and_policy(assessment, policy)
                self.db.upsert_approval_record(approval)

                self.audit_service.record_event(
                    event_type="RISK_CLASSIFIED",
                    run_id=run_id,
                    finding_id=finding.finding_id,
                    actor="risk_engine",
                    rules_version=assessment.rules_version,
                    payload={
                        "risk_score": assessment.risk_score,
                        "risk_level": assessment.risk_level,
                        "impact_flags": assessment.impact_flags.model_dump(),
                    },
                )
                self.audit_service.record_event(
                    event_type="POLICY_EVALUATED",
                    run_id=run_id,
                    finding_id=finding.finding_id,
                    actor="policy_engine",
                    rules_version=assessment.rules_version,
                    payload={
                        "outcome": policy.outcome,
                        "hard_block": policy.hard_block,
                        "hard_block_rules": policy.hard_block_rules,
                        "initial_approval_state": initial_state,
                    },
                )

                finding.risk_assessment = assessment
                finding.policy_decision = policy
                finding.approval_record = approval

            return self.get_run_summary(run_id)

    def submit_decision(
        self,
        *,
        finding_id: str,
        request: SubmitDecisionRequest,
    ) -> ApprovalRecord:
        """Validate and persist a human review decision against the HITL state machine."""
        comment = (request.comment or "").strip()
        max_len = self.settings.hitl_max_comment_length
        if len(comment) > max_len:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Comment exceeds maximum length of {max_len}.",
            )

        if request.decision == "REQUEST_CHANGES" and len(comment) < 3:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="REQUEST_CHANGES requires a comment explaining requested changes.",
            )

        with self._lock:
            existing_row = self.db.get_approval_record(finding_id)
            if not existing_row:
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Approval record for finding '{finding_id}' not found.",
                )

            current_state: ApprovalState = existing_row["state"]
            policy_outcome = existing_row["policy_outcome"]
            run_id = existing_row["run_id"]

            # Hard server-side BLOCK enforcement (cannot be bypassed via API)
            if policy_outcome == "BLOCK" or current_state == "BLOCKED":
                self.audit_service.record_event(
                    event_type="DECISION_BLOCKED_ATTEMPT",
                    run_id=run_id,
                    finding_id=finding_id,
                    actor=self.settings.reviewer_identity,
                    rules_version=existing_row["rules_version"],
                    payload={
                        "attempted_decision": request.decision,
                        "reason": "Policy outcome is BLOCK (non-overridable safety rule).",
                    },
                )
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail=(
                        "POLICY_BLOCKED_DECISION: Finding is BLOCKED by non-overridable safety "
                        "policy and cannot be approved or overridden."
                    ),
                )

            if existing_row["is_stale"] or current_state == "STALE":
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="STALE_DECISION: Finding has been superseded by a newer analysis run.",
                )

            if current_state == "NOT_APPLICABLE":
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="NOT_APPLICABLE: ALLOW_AUTO_FIX findings require no HITL decision.",
                )

            target_state = _DECISION_TO_STATE[request.decision]

            # Idempotent handling if same terminal decision is re-submitted
            if current_state == target_state and existing_row.get("decision") == request.decision:
                return ApprovalRecord(
                    decision_id=existing_row["decision_id"],
                    finding_id=existing_row["finding_id"],
                    run_id=run_id,
                    fingerprint=existing_row["fingerprint"],
                    state=current_state,
                    decision=existing_row["decision"],
                    comment=existing_row["comment"],
                    reviewer_identity=existing_row["reviewer_identity"],
                    risk_score=existing_row["risk_score"],
                    risk_level=existing_row["risk_level"],
                    policy_outcome=policy_outcome,
                    rules_version=existing_row["rules_version"],
                    is_stale=bool(existing_row["is_stale"]),
                    stale_reason=existing_row.get("stale_reason"),
                    updated_at=datetime.fromisoformat(existing_row["updated_at"]),
                )

            allowed_next = _VALID_TRANSITIONS.get(current_state, set())
            if target_state not in allowed_next:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=(
                        f"INVALID_APPROVAL_TRANSITION: Cannot transition from '{current_state}' "
                        f"to '{target_state}'."
                    ),
                )

            now = datetime.now(UTC)
            updated = ApprovalRecord(
                decision_id=existing_row["decision_id"],
                finding_id=finding_id,
                run_id=run_id,
                fingerprint=existing_row["fingerprint"],
                state=target_state,
                decision=request.decision,
                comment=comment,
                reviewer_identity=self.settings.reviewer_identity,
                risk_score=existing_row["risk_score"],
                risk_level=existing_row["risk_level"],
                policy_outcome=policy_outcome,
                rules_version=existing_row["rules_version"],
                is_stale=False,
                stale_reason=None,
                updated_at=now,
            )
            self.db.upsert_approval_record(updated)

            self.audit_service.record_event(
                event_type="DECISION_SUBMITTED",
                run_id=run_id,
                finding_id=finding_id,
                actor=self.settings.reviewer_identity,
                rules_version=existing_row["rules_version"],
                payload={
                    "previous_state": current_state,
                    "new_state": target_state,
                    "decision": request.decision,
                    "comment": comment,
                    "risk_score": existing_row["risk_score"],
                    "risk_level": existing_row["risk_level"],
                    "policy_outcome": policy_outcome,
                },
            )
            return updated

    def get_run_summary(self, run_id: str) -> RunApprovalSummary:
        risk_rows = self.db.get_run_risk_rows(run_id)
        approval_rows = self.db.get_run_approval_rows(run_id)

        summary = RunApprovalSummary(run_id=run_id, total_findings=len(risk_rows))
        for r in risk_rows:
            lvl = r["risk_level"]
            summary.by_risk_level[lvl] = summary.by_risk_level.get(lvl, 0) + 1
            out = r["policy_outcome"]
            summary.by_policy_outcome[out] = summary.by_policy_outcome.get(out, 0) + 1
            if out == "BLOCK":
                summary.blocked_count += 1

        for a in approval_rows:
            st = a["state"]
            summary.by_approval_state[st] = summary.by_approval_state.get(st, 0) + 1
            if st in ("PENDING", "CHANGES_REQUESTED"):
                summary.pending_decisions += 1

        return summary

    def enrich_run_dict(self, run_dict: dict) -> dict:
        """Attach persisted Phase 4 risk, policy, and approval data to a run dict."""
        run_id = run_dict.get("run_id")
        if not run_id:
            return run_dict

        risk_by_id = {r["finding_id"]: r for r in self.db.get_run_risk_rows(run_id)}
        app_by_id = {a["finding_id"]: a for a in self.db.get_run_approval_rows(run_id)}

        for f in run_dict.get("findings", []):
            fid = f.get("finding_id")
            if fid in risk_by_id:
                f["risk_assessment"] = risk_by_id[fid]["assessment"]
                f["policy_decision"] = risk_by_id[fid]["policy"]
            if fid in app_by_id:
                row = dict(app_by_id[fid])
                row["is_stale"] = bool(row.get("is_stale", 0))
                f["approval_record"] = row

        run_dict["run_approval_summary"] = self.get_run_summary(run_id).model_dump()
        return run_dict
