"""Pydantic schemas and state machine for Phase 6A Test Generation, Execution & Validation."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

TestProposalStatus = Literal[
    "GENERATING",
    "GENERATED",
    "PENDING_REVIEW",
    "APPROVED",
    "REJECTED",
    "APPLIED",
    "FAILED",
    "STALE",
]

TestIntent = Literal["bug_reproduction", "expected_behavior", "boundary"]

PytestRunStatus = Literal[
    "completed",
    "failed",
    "collection_error",
    "timeout",
    "internal_error",
    "not_run",
]

TestOutcome = Literal["passed", "failed", "error", "skipped"]

ValidationOutcome = Literal[
    "PASS",
    "FAIL",
    "REGRESSION_DETECTED",
    "INCONCLUSIVE",
    "NOT_RUN",
]

FailureClassification = Literal[
    "patch_likely_wrong",
    "test_likely_wrong",
    "environment_error",
    "pre_existing",
    "none",
]


def _new_uuid() -> str:
    return str(uuid.uuid4())


VALID_TEST_TRANSITIONS: dict[TestProposalStatus, set[TestProposalStatus]] = {
    "GENERATING": {"GENERATED", "PENDING_REVIEW", "FAILED"},
    "GENERATED": {"PENDING_REVIEW", "APPROVED", "REJECTED", "STALE", "FAILED"},
    "PENDING_REVIEW": {"APPROVED", "REJECTED", "STALE", "FAILED"},
    "APPROVED": {"APPLIED", "REJECTED", "STALE", "FAILED"},
    "REJECTED": set(),
    "APPLIED": set(),
    "FAILED": set(),
    "STALE": set(),
}


class GeneratedTestCase(BaseModel):
    name: str
    intent: TestIntent
    description: str = ""


class TestAgentOutput(BaseModel):
    target_test_file: str
    test_cases: list[GeneratedTestCase] = Field(default_factory=list)
    test_code: str
    coverage_notes: str = ""


class TestSafetyFinding(BaseModel):
    rule: str
    line: int | None = None
    message: str


class TestValidationResult(BaseModel):
    valid: bool
    errors: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    safety_findings: list[TestSafetyFinding] = Field(default_factory=list)
    syntax_checked: bool = False
    exercises_target_symbol: bool = False
    file_exists_already: bool = False
    heuristic_disclaimer: str = (
        "Deterministic AST safety scan is heuristic and does not guarantee full isolation; "
        "execution runs in an isolated temp copy with scrubbed environment."
    )


class TestProposal(BaseModel):
    test_proposal_id: str = Field(default_factory=_new_uuid)
    finding_id: str
    patch_id: str | None = None
    run_id: str
    source_file_path: str
    affected_symbol: str | None = None
    target_test_file: str
    test_cases: list[GeneratedTestCase] = Field(default_factory=list)
    test_code: str = ""
    unified_diff: str = ""
    coverage_notes: str = ""
    existing_file_hash: str | None = None
    proposed_file_hash: str = ""
    resulting_file_hash: str | None = None
    status: TestProposalStatus = "PENDING_REVIEW"
    model: str = ""
    provider: str = ""
    prompt_version: str = ""
    validation_results: TestValidationResult = Field(
        default_factory=lambda: TestValidationResult(valid=False)
    )
    reviewer_identity: str | None = None
    approval_comment: str = ""
    failure_reason: str | None = None
    stale_reason: str | None = None
    created_at: datetime
    updated_at: datetime
    applied_at: datetime | None = None


class TestCaseResult(BaseModel):
    nodeid: str
    name: str
    outcome: TestOutcome
    duration_seconds: float = 0.0
    message: str = ""
    traceback: str = ""


class PytestSuiteRunResult(BaseModel):
    status: PytestRunStatus
    exit_code: int | None = None
    collected: int = 0
    passed: int = 0
    failed: int = 0
    errors: int = 0
    skipped: int = 0
    duration_seconds: float = 0.0
    stdout: str = ""
    stderr: str = ""
    truncated: bool = False
    tests: list[TestCaseResult] = Field(default_factory=list)
    error_message: str | None = None


class ValidationRun(BaseModel):
    validation_id: str = Field(default_factory=_new_uuid)
    run_id: str
    finding_id: str
    patch_id: str | None = None
    test_proposal_id: str | None = None
    outcome: ValidationOutcome = "NOT_RUN"
    failure_classification: FailureClassification = "none"
    reasons: list[str] = Field(default_factory=list)
    reproduction_verified: bool = False
    pre_patch_targeted: PytestSuiteRunResult | None = None
    post_patch_targeted: PytestSuiteRunResult | None = None
    pre_patch_regression: PytestSuiteRunResult | None = None
    post_patch_regression: PytestSuiteRunResult | None = None
    new_regressions: list[str] = Field(default_factory=list)
    pre_existing_failures: list[str] = Field(default_factory=list)
    tested_file_hashes: dict[str, str] = Field(default_factory=dict)
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime
    completed_at: datetime | None = None


class TestGenerateRequest(BaseModel):
    patch_id: str | None = None
    regenerate: bool = False


class TestApprovalRequest(BaseModel):
    comment: str = Field(default="", max_length=1000)


class TestApplyRequest(BaseModel):
    unsaved_paths: list[str] = Field(default_factory=list)


class ValidationStartRequest(BaseModel):
    finding_id: str
    patch_id: str | None = None
    test_proposal_id: str | None = None
    include_regression_suite: bool = True
    failed_only_nodeids: list[str] = Field(default_factory=list)


class TestProposalListResponse(BaseModel):
    proposals: list[TestProposal] = Field(default_factory=list)
    total: int = 0


class ValidationRunListResponse(BaseModel):
    validations: list[ValidationRun] = Field(default_factory=list)
    total: int = 0
