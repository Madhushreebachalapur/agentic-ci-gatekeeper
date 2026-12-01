"""FastAPI endpoints for Test Generation, Validation Execution, & Deterministic Commit Gate."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.dependencies import ServiceContainer, get_container
from app.models.gate_schemas import CommitGateReport, GateEvaluateRequest
from app.models.test_schemas import (
    TestApplyRequest,
    TestApprovalRequest,
    TestGenerateRequest,
    TestProposal,
    TestProposalListResponse,
    ValidationRun,
    ValidationRunListResponse,
    ValidationStartRequest,
)

router = APIRouter(prefix="/analysis", tags=["tests-and-gate"])


@router.post("/finding/{finding_id}/tests", response_model=TestProposal)
async def generate_tests_for_finding(
    finding_id: str,
    payload: TestGenerateRequest | None = None,
    container: ServiceContainer = Depends(get_container),
) -> TestProposal:
    """Generate deterministic pytest unit tests for an accepted, verified finding."""
    active_root = container.project_service.get_active_project_root()
    if not active_root:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No active project open.",
        )
    return await container.test_service.generate_tests(
        finding_id=finding_id,
        project_root=active_root,
        request=payload,
        broadcast=container.ws_manager.broadcast,
    )


@router.get("/tests/proposals", response_model=TestProposalListResponse)
def list_test_proposals(
    run_id: str | None = None,
    finding_id: str | None = None,
    patch_id: str | None = None,
    container: ServiceContainer = Depends(get_container),
) -> TestProposalListResponse:
    items = container.test_service.list_proposals(
        run_id=run_id, finding_id=finding_id, patch_id=patch_id
    )
    return TestProposalListResponse(proposals=items, total=len(items))


@router.get("/tests/proposal/{test_proposal_id}", response_model=TestProposal)
def get_test_proposal(
    test_proposal_id: str,
    container: ServiceContainer = Depends(get_container),
) -> TestProposal:
    return container.test_service.get_proposal(test_proposal_id)


@router.post("/tests/proposal/{test_proposal_id}/approve", response_model=TestProposal)
async def approve_test_proposal(
    test_proposal_id: str,
    payload: TestApprovalRequest | None = None,
    container: ServiceContainer = Depends(get_container),
) -> TestProposal:
    prop = container.test_service.approve_proposal(
        test_proposal_id, payload or TestApprovalRequest()
    )
    await container.ws_manager.broadcast({
        "type": "test_approved",
        "run_id": prop.run_id,
        "finding_id": prop.finding_id,
        "test_proposal_id": prop.test_proposal_id,
        "status": prop.status,
    })
    return prop


@router.post("/tests/proposal/{test_proposal_id}/reject", response_model=TestProposal)
async def reject_test_proposal(
    test_proposal_id: str,
    payload: TestApprovalRequest | None = None,
    container: ServiceContainer = Depends(get_container),
) -> TestProposal:
    prop = container.test_service.reject_proposal(
        test_proposal_id, payload or TestApprovalRequest()
    )
    await container.ws_manager.broadcast({
        "type": "test_rejected",
        "run_id": prop.run_id,
        "finding_id": prop.finding_id,
        "test_proposal_id": prop.test_proposal_id,
        "status": prop.status,
    })
    return prop


@router.post("/tests/proposal/{test_proposal_id}/apply", response_model=TestProposal)
async def apply_test_proposal(
    test_proposal_id: str,
    payload: TestApplyRequest | None = None,
    container: ServiceContainer = Depends(get_container),
) -> TestProposal:
    active_root = container.project_service.get_active_project_root()
    if not active_root:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No active project open.",
        )
    prop = container.test_service.apply_proposal(
        test_proposal_id=test_proposal_id,
        project_root=active_root,
        request=payload,
    )
    await container.ws_manager.broadcast({
        "type": "test_applied",
        "run_id": prop.run_id,
        "finding_id": prop.finding_id,
        "test_proposal_id": prop.test_proposal_id,
        "target_test_file": prop.target_test_file,
        "status": prop.status,
    })
    return prop


@router.post("/validation/run", response_model=ValidationRun)
async def run_post_patch_validation(
    payload: ValidationStartRequest,
    container: ServiceContainer = Depends(get_container),
) -> ValidationRun:
    active_root = container.project_service.get_active_project_root()
    if not active_root:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No active project open.",
        )
    return await container.validation_engine.run_validation(
        project_root=active_root,
        request=payload,
        broadcast=container.ws_manager.broadcast,
    )


@router.get("/validation/runs", response_model=ValidationRunListResponse)
def list_validation_runs(
    run_id: str | None = None,
    finding_id: str | None = None,
    patch_id: str | None = None,
    container: ServiceContainer = Depends(get_container),
) -> ValidationRunListResponse:
    rows = container.db.list_validation_runs(
        run_id=run_id, finding_id=finding_id, patch_id=patch_id
    )
    items = [ValidationRun(**r) for r in rows]
    return ValidationRunListResponse(validations=items, total=len(items))


@router.get("/validation/{validation_id}", response_model=ValidationRun)
def get_validation_run(
    validation_id: str,
    container: ServiceContainer = Depends(get_container),
) -> ValidationRun:
    row = container.db.get_validation_run(validation_id)
    if not row:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Validation run '{validation_id}' not found.",
        )
    return ValidationRun(**row)


@router.post("/gate/evaluate", response_model=CommitGateReport)
async def evaluate_commit_gate(
    payload: GateEvaluateRequest,
    container: ServiceContainer = Depends(get_container),
) -> CommitGateReport:
    active_root = container.project_service.get_active_project_root()
    if not active_root:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No active project open.",
        )
    report = container.gate_service.evaluate(
        project_root=active_root,
        request=payload,
    )
    await container.ws_manager.broadcast({
        "type": "gate_evaluated",
        "run_id": report.run_id,
        "gate_id": report.gate_id,
        "outcome": report.outcome,
    })
    return report


@router.get("/gate/{run_id}", response_model=CommitGateReport | None)
def get_latest_commit_gate(
    run_id: str,
    container: ServiceContainer = Depends(get_container),
) -> CommitGateReport | None:
    row = container.db.get_latest_commit_gate(run_id)
    return CommitGateReport(**row) if row else None
