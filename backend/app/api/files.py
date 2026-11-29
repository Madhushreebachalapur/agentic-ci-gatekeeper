"""File read and save endpoints strictly scoped to the active project root."""

from fastapi import APIRouter, Depends, Query

from app.api.dependencies import ServiceContainer, get_container
from app.models.schemas import FileReadResponse, FileSaveRequest, FileSaveResponse

router = APIRouter(prefix="/files", tags=["files"])


@router.get("/read", response_model=FileReadResponse)
def read_file(
    path: str = Query(..., min_length=1, description="Project-relative file path"),
    container: ServiceContainer = Depends(get_container),
) -> FileReadResponse:
    project_root = container.project_service.get_active_project_root()
    return container.file_service.read_file(project_root, path)


@router.put("/save", response_model=FileSaveResponse)
def save_file(
    payload: FileSaveRequest,
    container: ServiceContainer = Depends(get_container),
) -> FileSaveResponse:
    project_root = container.project_service.get_active_project_root()
    return container.file_service.save_file(project_root, payload.path, payload.content)

