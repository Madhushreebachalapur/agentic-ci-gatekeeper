"""FastAPI endpoints for Phase 5 Patch Generation, Diff Review, Approval, & Safe Application."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.dependencies import ServiceContainer, get_container
from app.models.patch_schemas import (
    PatchApplyRequest,
    PatchApprovalRequest,
    PatchDiffResponse,
    PatchGenerateRequest,
    PatchListResponse,
    PatchProposal,
)

router = APIRouter(prefix="/analysis", tags=["patches"])


@router.post("/finding/{finding_id}/patch", response_model=PatchProposal)
async def generate_patch_for_finding(
    finding_id: str,
    payload: PatchGenerateRequest | None = None,
    container: ServiceContainer = Depends(get_container),
) -> PatchProposal:
    """Generate a localized, validated patch proposal for an eligible verified finding."""
    active_root = container.project_service.get_active_project_root()
    if not active_root:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No active project open.",
        )

    return await container.patch_service.generate_patch(
        finding_id=finding_id,
        project_root=active_root,
        request=payload,
        broadcast=container.ws_manager.broadcast,
    )


@router.get("/patch/{patch_id}", response_model=PatchProposal)
def get_patch_detail(
    patch_id: str,
    container: ServiceContainer = Depends(get_container),
) -> PatchProposal:
    """Retrieve a persisted patch proposal."""
    return container.patch_service.get_patch(patch_id)


@router.get("/patches", response_model=PatchListResponse)
def list_patches(
    run_id: str | None = None,
    finding_id: str | None = None,
    patch_status: str | None = None,
    container: ServiceContainer = Depends(get_container),
) -> PatchListResponse:
    """List patch proposals optionally filtered by run_id, finding_id, or status."""
    items = container.patch_service.list_patches(
        run_id=run_id,
        finding_id=finding_id,
        patch_status=patch_status,
    )
    return PatchListResponse(patches=items, total=len(items))


@router.get("/patch/{patch_id}/diff", response_model=PatchDiffResponse)
def get_patch_diff(
    patch_id: str,
    container: ServiceContainer = Depends(get_container),
) -> PatchDiffResponse:
    """Retrieve deterministic unified diff and original/proposed code for a patch."""
    patch = container.patch_service.get_patch(patch_id)
    return PatchDiffResponse(
        patch_id=patch.patch_id,
        file_path=patch.file_path,
        status=patch.status,
        unified_diff=patch.unified_diff,
        lines_added=patch.lines_added,
        lines_removed=patch.lines_removed,
        original_code=patch.original_code,
        proposed_code=patch.proposed_code,
    )


@router.post("/patch/{patch_id}/approve", response_model=PatchProposal)
async def approve_patch(
    patch_id: str,
    payload: PatchApprovalRequest | None = None,
    container: ServiceContainer = Depends(get_container),
) -> PatchProposal:
    """Approve a generated patch for future application (records decision only)."""
    patch = container.patch_service.approve_patch(
        patch_id, payload or PatchApprovalRequest()
    )
    await container.ws_manager.broadcast({
        "type": "patch_approved",
        "run_id": patch.run_id,
        "finding_id": patch.finding_id,
        "patch_id": patch.patch_id,
        "status": patch.status,
    })
    return patch


@router.post("/patch/{patch_id}/reject", response_model=PatchProposal)
async def reject_patch(
    patch_id: str,
    payload: PatchApprovalRequest | None = None,
    container: ServiceContainer = Depends(get_container),
) -> PatchProposal:
    """Reject a generated patch proposal."""
    patch = container.patch_service.reject_patch(
        patch_id, payload or PatchApprovalRequest()
    )
    await container.ws_manager.broadcast({
        "type": "patch_rejected",
        "run_id": patch.run_id,
        "finding_id": patch.finding_id,
        "patch_id": patch.patch_id,
        "status": patch.status,
    })
    return patch


@router.post("/patch/{patch_id}/apply", response_model=PatchProposal)
async def apply_approved_patch(
    patch_id: str,
    payload: PatchApplyRequest | None = None,
    container: ServiceContainer = Depends(get_container),
) -> PatchProposal:
    """Atomically apply an explicitly approved, eligible, non-stale patch to disk."""
    active_root = container.project_service.get_active_project_root()
    if not active_root:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No active project open.",
        )

    try:
        patch = container.patch_service.apply_patch(
            patch_id=patch_id,
            project_root=active_root,
            request=payload,
        )
    except HTTPException as exc:
        if exc.status_code == status.HTTP_409_CONFLICT:
            current = container.db.get_patch(patch_id)
            if current and current.get("status") == "STALE":
                await container.ws_manager.broadcast({
                    "type": "patch_stale",
                    "run_id": current.get("run_id"),
                    "finding_id": current.get("finding_id"),
                    "patch_id": patch_id,
                    "status": "STALE",
                })
        raise

    await container.ws_manager.broadcast({
        "type": "patch_applied",
        "run_id": patch.run_id,
        "finding_id": patch.finding_id,
        "patch_id": patch.patch_id,
        "file_path": patch.file_path,
        "status": patch.status,
    })
    return patch
