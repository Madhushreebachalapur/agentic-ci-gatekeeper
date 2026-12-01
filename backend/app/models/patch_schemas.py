"""Pydantic schemas and lifecycle state machine for Phase 5 Patch Generation & Safe Application."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.models.risk_schemas import PolicyOutcome, RiskLevel

PatchStatus = Literal[
    "GENERATING",
    "GENERATED",
    "PENDING_REVIEW",
    "APPROVED",
    "REJECTED",
    "APPLIED",
    "FAILED",
    "STALE",
]


def _new_patch_id() -> str:
    return str(uuid.uuid4())


VALID_PATCH_TRANSITIONS: dict[PatchStatus, set[PatchStatus]] = {
    "GENERATING": {"GENERATED", "PENDING_REVIEW", "FAILED"},
    "GENERATED": {"PENDING_REVIEW", "APPROVED", "REJECTED", "STALE", "FAILED"},
    "PENDING_REVIEW": {"APPROVED", "REJECTED", "STALE", "FAILED"},
    "APPROVED": {"APPLIED", "REJECTED", "STALE", "FAILED"},
    "REJECTED": set(),
    "APPLIED": set(),
    "FAILED": set(),
    "STALE": set(),
}


class PatchEditBlock(BaseModel):
    """A single localized replacement block returned by the patch agent."""

    target_start_line: int = Field(..., ge=1)
    target_end_line: int = Field(..., ge=1)
    original_text: str
    replacement_text: str


class PatchAgentOutput(BaseModel):
    """Structured JSON output expected from the Patch Generation Agent."""

    edit_blocks: list[PatchEditBlock] = Field(default_factory=list)
    explanation: str = ""
    fix_rationale: str = ""
    side_effects: str = ""
    signature_changed: bool = False
    imports_changed: bool = False


class EligibilityResult(BaseModel):
    """Result of server-side patch eligibility evaluation."""

    eligible: bool
    reasons: list[str] = Field(default_factory=list)
    hard_blocked: bool = False
    requires_finding_approval: bool = False


class PatchValidationResult(BaseModel):
    """Result of deterministic patch validation."""

    valid: bool
    errors: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    lines_added: int = 0
    lines_removed: int = 0
    syntax_checked: bool = False
    safety_rechecked: bool = False


class PatchProposal(BaseModel):
    """Persisted Phase 5 patch proposal with deterministic diff and lifecycle state."""

    patch_id: str = Field(default_factory=_new_patch_id)
    finding_id: str
    finding_fingerprint: str = ""
    run_id: str
    file_path: str
    affected_symbol: str | None = None
    original_code: str = ""
    proposed_code: str = ""
    unified_diff: str = ""
    lines_added: int = 0
    lines_removed: int = 0
    edit_blocks: list[PatchEditBlock] = Field(default_factory=list)
    explanation: str = ""
    fix_rationale: str = ""
    side_effects: str = ""
    signature_changed: bool = False
    imports_changed: bool = False
    risk_level: RiskLevel
    risk_score: int = Field(..., ge=0, le=100)
    policy_outcome: PolicyOutcome
    status: PatchStatus = "PENDING_REVIEW"
    original_file_hash: str = ""
    proposed_file_hash: str = ""
    resulting_file_hash: str | None = None
    model: str = ""
    provider: str = ""
    prompt_version: str = ""
    validation_results: PatchValidationResult = Field(
        default_factory=lambda: PatchValidationResult(valid=False)
    )
    flags: dict[str, Any] = Field(default_factory=dict)
    reviewer_identity: str | None = None
    approval_comment: str = ""
    failure_reason: str | None = None
    stale_reason: str | None = None
    superseded_by: str | None = None
    supersedes: str | None = None
    created_at: datetime
    updated_at: datetime
    applied_at: datetime | None = None


class PatchGenerateRequest(BaseModel):
    """Optional parameters when requesting patch generation."""

    regenerate: bool = False
    unsaved_paths: list[str] = Field(default_factory=list)


class PatchApprovalRequest(BaseModel):
    """Request body for approving or rejecting a generated patch."""

    comment: str = Field(default="", max_length=1000)


class PatchApplyRequest(BaseModel):
    """Request body for applying an approved patch safely to disk."""

    unsaved_paths: list[str] = Field(default_factory=list)
    expected_original_hash: str | None = None


class PatchDiffResponse(BaseModel):
    """Response payload for patch diff retrieval."""

    patch_id: str
    file_path: str
    status: PatchStatus
    unified_diff: str
    lines_added: int
    lines_removed: int
    original_code: str
    proposed_code: str


class PatchListResponse(BaseModel):
    """Response payload for listing patches."""

    patches: list[PatchProposal] = Field(default_factory=list)
    total: int = 0
