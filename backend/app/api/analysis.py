"""FastAPI endpoints for Phase 3 Multi-Agent Logic Bug Analysis."""

from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.dependencies import ServiceContainer, get_container
from app.models.finding_schemas import (
    AnalysisRunRequest,
    AnalysisRunResponse,
)
from app.models.risk_schemas import (
    ApprovalRecord,
    AuditHistoryResponse,
    RunApprovalSummary,
    SubmitDecisionRequest,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/analysis", tags=["analysis"])


@router.post("/run", response_model=AnalysisRunResponse)
async def trigger_analysis_run(
    request: AnalysisRunRequest,
    container: ServiceContainer = Depends(get_container),
) -> AnalysisRunResponse:
    """Start an AI multi-agent logic bug analysis run for the active project."""
    active_root = container.project_service.get_active_project_root()
    if not active_root:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No active project open. Open a project before running analysis.",
        )

    return await container.analysis_service.start_analysis(
        project_root=active_root,
        request=request,
    )


@router.get("/run/{run_id}", response_model=dict[str, Any])
def get_analysis_run_status(
    run_id: str,
    container: ServiceContainer = Depends(get_container),
) -> dict[str, Any]:
    """Retrieve the current state or results of an analysis run."""
    run = container.analysis_service.get_run(run_id)
    if not run:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Analysis run '{run_id}' not found.",
        )
    return run


@router.get("/runs", response_model=list[dict[str, Any]])
def list_analysis_runs(
    limit: int = 10,
    container: ServiceContainer = Depends(get_container),
) -> list[dict[str, Any]]:
    """List recent analysis runs for the active project."""
    active_root = container.project_service.get_active_project_root()
    if not active_root:
        return []
    return container.analysis_service.list_runs(str(active_root), limit=limit)


@router.delete("/run/{run_id}/cancel")
async def cancel_analysis_run(
    run_id: str,
    container: ServiceContainer = Depends(get_container),
) -> dict[str, Any]:
    """Cancel an in-progress analysis run."""
    cancelled = await container.analysis_service.cancel_analysis(run_id)
    return {"run_id": run_id, "cancelled": cancelled}


@router.get("/provider-status")
def get_provider_status(
    container: ServiceContainer = Depends(get_container),
) -> dict[str, Any]:
    """Check whether the AI provider is configured and available."""
    configured = container.analysis_service.is_provider_configured()
    return {
        "configured": configured,
        "provider": container.llm_provider.provider_name,
        "model": container.settings.llm_model,
        "message": (
            f"Provider '{container.llm_provider.provider_name}' configured."
            if configured
            else "AI analysis unavailable: provider not configured. Set OPENAI_API_KEY in .env."
        ),
    }


# ---------------------------------------------------------------------------
# Phase 4: Risk Assessment, Policy, HITL Approvals, & Append-Only Audit
# ---------------------------------------------------------------------------


@router.get("/run/{run_id}/risk-summary", response_model=RunApprovalSummary)
def get_run_risk_summary(
    run_id: str,
    container: ServiceContainer = Depends(get_container),
) -> RunApprovalSummary:
    """Return real per-run risk, policy, and HITL approval counts."""
    run = container.analysis_service.get_run(run_id)
    if not run:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Analysis run '{run_id}' not found.",
        )
    return container.approval_service.get_run_summary(run_id)


@router.get("/finding/{finding_id}/risk", response_model=dict[str, Any])
def get_finding_risk_detail(
    finding_id: str,
    container: ServiceContainer = Depends(get_container),
) -> dict[str, Any]:
    """Return risk assessment, policy outcome, and approval record for a finding."""
    risk_row = container.db.get_risk_assessment_row(finding_id)
    if not risk_row:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Risk assessment for finding '{finding_id}' not found.",
        )
    approval_row = container.db.get_approval_record(finding_id)
    return {
        "finding_id": finding_id,
        "risk_assessment": risk_row["assessment"],
        "policy_decision": risk_row["policy"],
        "approval_record": approval_row,
    }


@router.post("/finding/{finding_id}/decision", response_model=ApprovalRecord)
async def submit_finding_decision(
    finding_id: str,
    payload: SubmitDecisionRequest,
    container: ServiceContainer = Depends(get_container),
) -> ApprovalRecord:
    """Submit a HITL approval decision (Approve / Reject / Request Changes).

    Records a decision only; never triggers code changes or execution.
    Hard safety rules (BLOCK) are enforced server-side and cannot be bypassed.
    """
    record = container.approval_service.submit_decision(
        finding_id=finding_id,
        request=payload,
    )
    await container.ws_manager.broadcast({
        "type": "approval_decision_recorded",
        "run_id": record.run_id,
        "finding_id": record.finding_id,
        "state": record.state,
        "decision": record.decision,
        "reviewer_identity": record.reviewer_identity,
        "updated_at": record.updated_at.isoformat(),
    })
    return record


@router.get("/audit", response_model=AuditHistoryResponse)
def get_audit_history(
    run_id: str | None = None,
    finding_id: str | None = None,
    limit: int = 50,
    offset: int = 0,
    container: ServiceContainer = Depends(get_container),
) -> AuditHistoryResponse:
    """Retrieve append-only audit trail entries, filterable by run_id and finding_id."""
    return container.audit_service.get_history(
        run_id=run_id,
        finding_id=finding_id,
        limit=limit,
        offset=offset,
    )

