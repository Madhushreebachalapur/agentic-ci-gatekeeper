"""Controlled sandboxed terminal execution endpoint."""

from fastapi import APIRouter, Depends

from app.api.dependencies import ServiceContainer, get_container
from app.models.schemas import TerminalExecuteRequest, TerminalExecuteResponse

router = APIRouter(prefix="/terminal", tags=["terminal"])


@router.post("/execute", response_model=TerminalExecuteResponse)
def execute_terminal_command(
    payload: TerminalExecuteRequest,
    container: ServiceContainer = Depends(get_container),
) -> TerminalExecuteResponse:
    project_root = container.project_service.get_active_project_root()
    return container.terminal_service.execute(project_root, payload.command)

