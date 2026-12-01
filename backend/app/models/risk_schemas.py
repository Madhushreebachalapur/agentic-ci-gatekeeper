"""Pydantic schemas for Phase 4 Risk Classification, Policy Engine, HITL Approvals, and Audit."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

RiskLevel = Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"]

PolicyOutcome = Literal[
    "ALLOW_AUTO_FIX",
    "REQUIRE_REVIEW",
    "REQUIRE_APPROVAL",
    "BLOCK",
]

ApprovalDecisionType = Literal["APPROVE", "REJECT", "REQUEST_CHANGES"]

ApprovalState = Literal[
    "PENDING",
    "APPROVED",
    "REJECTED",
    "CHANGES_REQUESTED",
    "BLOCKED",
    "NOT_APPLICABLE",
    "STALE",
]


def _new_uuid() -> str:
    return str(uuid.uuid4())


class FactorContribution(BaseModel):
    factor_name: str
    points: int
    max_points: int
    evidence: str
    matched_rule: str


class ImpactFlags(BaseModel):
    sensitive_area: bool = False
    database_schema: bool = False
    infrastructure: bool = False
    destructive_operation: bool = False
    public_interface: bool = False
    critical_business_logic: bool = False


class RiskAssessment(BaseModel):
    finding_id: str
    run_id: str
    risk_score: int = Field(..., ge=0, le=100)
    risk_level: RiskLevel
    rules_version: str
    factors: list[FactorContribution] = Field(default_factory=list)
    impact_flags: ImpactFlags = Field(default_factory=ImpactFlags)
    reasons: list[str] = Field(default_factory=list)
    heuristic_disclaimer: str = (
        "Deterministic heuristic risk assessment; does not guarantee absence of security or "
        "operational impact."
    )
    created_at: datetime


class PolicyDecision(BaseModel):
    finding_id: str
    outcome: PolicyOutcome
    reason: str
    hard_block: bool = False
    hard_block_rules: list[str] = Field(default_factory=list)
    auto_fix_eligible: bool = False


class ApprovalRecord(BaseModel):
    decision_id: str = Field(default_factory=_new_uuid)
    finding_id: str
    run_id: str
    fingerprint: str
    state: ApprovalState
    decision: ApprovalDecisionType | None = None
    comment: str = ""
    reviewer_identity: str
    risk_score: int = Field(..., ge=0, le=100)
    risk_level: RiskLevel
    policy_outcome: PolicyOutcome
    rules_version: str
    is_stale: bool = False
    stale_reason: str | None = None
    updated_at: datetime


class SubmitDecisionRequest(BaseModel):
    decision: ApprovalDecisionType
    comment: str = Field(default="", max_length=1000)


class RunApprovalSummary(BaseModel):
    run_id: str
    total_findings: int = 0
    by_risk_level: dict[str, int] = Field(
        default_factory=lambda: {"LOW": 0, "MEDIUM": 0, "HIGH": 0, "CRITICAL": 0}
    )
    by_policy_outcome: dict[str, int] = Field(
        default_factory=lambda: {
            "ALLOW_AUTO_FIX": 0,
            "REQUIRE_REVIEW": 0,
            "REQUIRE_APPROVAL": 0,
            "BLOCK": 0,
        }
    )
    by_approval_state: dict[str, int] = Field(
        default_factory=lambda: {
            "PENDING": 0,
            "APPROVED": 0,
            "REJECTED": 0,
            "CHANGES_REQUESTED": 0,
            "BLOCKED": 0,
            "NOT_APPLICABLE": 0,
            "STALE": 0,
        }
    )
    pending_decisions: int = 0
    blocked_count: int = 0


class AuditEntry(BaseModel):
    audit_id: str = Field(default_factory=_new_uuid)
    sequence_no: int | None = None
    event_type: Literal[
        "RISK_CLASSIFIED",
        "POLICY_EVALUATED",
        "DECISION_SUBMITTED",
        "DECISION_MARKED_STALE",
        "DECISION_BLOCKED_ATTEMPT",
        "PATCH_GENERATED",
        "PATCH_GENERATION_FAILED",
        "PATCH_APPROVED",
        "PATCH_REJECTED",
        "PATCH_APPLIED",
        "PATCH_APPLY_FAILED",
        "PATCH_MARKED_STALE",
        "TEST_GENERATED",
        "TEST_GENERATION_FAILED",
        "TEST_APPROVED",
        "TEST_REJECTED",
        "TEST_APPLIED",
        "TEST_APPLY_FAILED",
        "TEST_MARKED_STALE",
        "VALIDATION_STARTED",
        "VALIDATION_COMPLETED",
        "GATE_EVALUATED",
    ]
    run_id: str
    finding_id: str
    actor: str
    rules_version: str
    payload: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class AuditHistoryResponse(BaseModel):
    total: int
    limit: int
    offset: int
    entries: list[AuditEntry] = Field(default_factory=list)
