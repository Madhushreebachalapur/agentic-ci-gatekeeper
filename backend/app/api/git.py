"""Read-only Git status and diff endpoints."""

from fastapi import APIRouter, Depends, Query

from app.api.dependencies import ServiceContainer, get_container
from app.models.schemas import GitDiffResponse, GitStatusResponse

router = APIRouter(prefix="/git", tags=["git"])


@router.get("/status", response_model=GitStatusResponse)
def git_status(
    container: ServiceContainer = Depends(get_container),
) -> GitStatusResponse:
    project_root = container.project_service.get_active_project_root()
    return container.git_service.inspect_repository(project_root)


@router.get("/diff", response_model=GitDiffResponse)
def git_diff(
    path: str = Query(..., min_length=1, description="Project-relative file path"),
    staged: bool = Query(default=False),
    container: ServiceContainer = Depends(get_container),
) -> GitDiffResponse:
    project_root = container.project_service.get_active_project_root()
    return container.git_service.get_file_diff(project_root, path, staged=staged)

