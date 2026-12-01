"""Extended Pydantic schemas for Phase 3 findings, analysis runs, and agent records."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

from app.models.risk_schemas import (
    ApprovalRecord,
    PolicyDecision,
    RiskAssessment,
    RunApprovalSummary,
)

# ---------------------------------------------------------------------------
# Finding domain types
# ---------------------------------------------------------------------------

FindingCategory = Literal[
    "Logic Error",
    "Incorrect Calculation",
    "Incorrect Condition",
    "Return Value Error",
    "Edge Case",
    "Runtime Error",
    "Integration/Regression",
    "Input Validation",
    "State/Side Effect",
    "Other",
]

FindingSeverity = Literal["Critical", "High", "Medium", "Low", "Informational"]

FindingConfidence = Literal["High", "Medium", "Low"]

ReviewVerdict = Literal[
    "confirmed", "plausible", "speculative", "rejected", "inconclusive"
]

WorkflowStatus = Literal[
    "queued",
    "running",
    "completed",
    "failed",
    "partially_completed",
    "cancelled",
]

AgentRunStatus = Literal[
    "queued", "running", "completed", "failed", "skipped"
]


def _new_id() -> str:
    return str(uuid.uuid4())


class Finding(BaseModel):
    finding_id: str = Field(default_factory=_new_id)
    title: str
    category: FindingCategory
    severity: FindingSeverity
    confidence: FindingConfidence
    status: Literal["pending", "accepted", "rejected"] = "pending"
    file_path: str
    line_start: int | None = None
    line_end: int | None = None
    line_verified: bool = False
    affected_symbol: str | None = None
    evidence: str  # Exact quoted snippet from source
    description: str
    why_it_is_a_bug: str
    expected_behavior: str
    actual_behavior: str
    related_files: list[str] = Field(default_factory=list)
    related_symbols: list[str] = Field(default_factory=list)
    suggested_fix_description: str = ""
    review_status: ReviewVerdict | None = None
    reviewer_notes: str = ""
    # Phase 4 Risk & HITL fields
    fingerprint: str | None = None
    risk_assessment: RiskAssessment | None = None
    policy_decision: PolicyDecision | None = None
    approval_record: ApprovalRecord | None = None


class RawFinding(BaseModel):
    """Unvalidated output from Logic Agent before line verification and review."""

    title: str
    category: FindingCategory
    severity: FindingSeverity
    confidence: FindingConfidence
    file_path: str
    line_start: int | None = None
    line_end: int | None = None
    affected_symbol: str | None = None
    evidence: str
    description: str
    why_it_is_a_bug: str
    expected_behavior: str
    actual_behavior: str
    related_files: list[str] = Field(default_factory=list)
    related_symbols: list[str] = Field(default_factory=list)
    suggested_fix_description: str = ""


class LogicAgentOutput(BaseModel):
    findings: list[RawFinding] = Field(default_factory=list)
    analysis_notes: str = ""
    limitations: list[str] = Field(default_factory=list)


class ReviewerInput(BaseModel):
    finding: RawFinding
    context_snippet: str  # Relevant source content for verification
    target_file_content: str


class ReviewerDecision(BaseModel):
    finding_id_ref: str  # title+file_path hash to correlate
    verdict: ReviewVerdict
    notes: str
    refined_title: str | None = None
    refined_description: str | None = None


class ReviewerOutput(BaseModel):
    decisions: list[ReviewerDecision] = Field(default_factory=list)
    reviewer_notes: str = ""


# ---------------------------------------------------------------------------
# Analysis run schemas
# ---------------------------------------------------------------------------


class AnalysisRunRequest(BaseModel):
    scope: str = "modified_files"
    target_file: str | None = None
    target_symbol: str | None = None
    unsaved_paths: list[str] = Field(default_factory=list)
    unsaved_contents: dict[str, str] = Field(default_factory=dict)


class AnalysisCostEstimate(BaseModel):
    estimated_files: int
    estimated_chars: int
    estimated_tokens: int
    within_limits: bool
    limit_reason: str | None = None


class AgentExecRecord(BaseModel):
    agent_id: str
    stage_id: str
    status: AgentRunStatus = "queued"
    started_at: datetime | None = None
    completed_at: datetime | None = None
    duration_ms: int | None = None
    error: str | None = None
    stats: dict[str, Any] = Field(default_factory=dict)


class AnalysisSummary(BaseModel):
    files_analyzed: int = 0
    functions_analyzed: int = 0
    context_items_retrieved: int = 0
    findings_detected: int = 0
    findings_accepted: int = 0
    findings_rejected: int = 0
    duration_ms: int | None = None
    status: WorkflowStatus = "queued"
    provider: str = ""
    model: str = ""
    prompt_version: str = ""
    context_pack_version: str = "2.0.0"


class AnalysisRunResponse(BaseModel):
    run_id: str
    project_root: str
    scope: str
    target_file: str | None = None
    target_symbol: str | None = None
    status: WorkflowStatus = "queued"
    started_at: datetime | None = None
    completed_at: datetime | None = None
    summary: AnalysisSummary = Field(default_factory=AnalysisSummary)
    findings: list[Finding] = Field(default_factory=list)
    rejected_findings: list[Finding] = Field(default_factory=list)
    agent_records: list[AgentExecRecord] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    cost_estimate: AnalysisCostEstimate | None = None
    provider_unconfigured: bool = False
    run_approval_summary: RunApprovalSummary | None = None
