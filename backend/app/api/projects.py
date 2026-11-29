"""Project selection, metadata, directory browsing, and tree endpoints."""

from fastapi import APIRouter, Depends, Query

from app.api.dependencies import ServiceContainer, get_container
from app.models.schemas import (
    BrowseDirectoriesResponse,
    OpenProjectRequest,
    ProjectMetadata,
    ProjectTreeResponse,
    RecentProjectsResponse,
)

router = APIRouter(prefix="/projects", tags=["projects"])


@router.post("/open", response_model=ProjectMetadata)
def open_project(
    payload: OpenProjectRequest,
    container: ServiceContainer = Depends(get_container),
) -> ProjectMetadata:
    return container.project_service.open_project(payload.path)


@router.get("/current", response_model=ProjectMetadata | None)
def get_current_project(
    container: ServiceContainer = Depends(get_container),
) -> ProjectMetadata | None:
    return container.project_service.get_active_project()


@router.get("/recent", response_model=RecentProjectsResponse)
def get_recent_projects(
    container: ServiceContainer = Depends(get_container),
) -> RecentProjectsResponse:
    return container.project_service.get_recent_projects()


@router.get("/browse", response_model=BrowseDirectoriesResponse)
def browse_directories(
    path: str | None = Query(default=None),
    container: ServiceContainer = Depends(get_container),
) -> BrowseDirectoriesResponse:
    return container.project_service.browse_directories(path)


@router.get("/tree", response_model=ProjectTreeResponse)
def get_project_tree(
    container: ServiceContainer = Depends(get_container),
) -> ProjectTreeResponse:
    project_root = container.project_service.get_active_project_root()
    return container.file_service.get_project_tree(project_root)

