"""Pydantic schemas for deterministic Commit Gate evaluation."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

GateOutcome = Literal[
    "READY",
    "READY_WITH_WARNINGS",
    "BLOCKED",
    "REQUIRES_HUMAN_REVIEW",
]

GateCheckStatus = Literal["pass", "warn", "fail"]


def _new_gate_id() -> str:
    return str(uuid.uuid4())


class GateCheckResult(BaseModel):
    check_id: str
    name: str
    status: GateCheckStatus
    evidence: str
    blocking: bool = False


class CommitGateReport(BaseModel):
    gate_id: str = Field(default_factory=_new_gate_id)
    run_id: str
    outcome: GateOutcome
    summary: str
    checks: list[GateCheckResult] = Field(default_factory=list)
    blocking_reasons: list[str] = Field(default_factory=list)
    review_reasons: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    evaluated_at: datetime


class GateEvaluateRequest(BaseModel):
    run_id: str
    finding_id: str | None = None
    patch_id: str | None = None
    validation_id: str | None = None
