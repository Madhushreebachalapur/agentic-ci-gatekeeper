"""Health check endpoint."""

from datetime import UTC, datetime

from fastapi import APIRouter, Depends

from app.api.dependencies import ServiceContainer, get_container
from app.models.schemas import HealthResponse

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse)
def health_check(container: ServiceContainer = Depends(get_container)) -> HealthResponse:
    sqlite_ok = container.db.ping()
    git_available = container.git_service.is_git_available()
    return HealthResponse(
        status="ok" if sqlite_ok else "degraded",
        app_name=container.settings.app_name,
        version=container.settings.app_version,
        phase=1,
        timestamp=datetime.now(UTC),
        sqlite_ok=sqlite_ok,
        git_available=git_available,
        agent_system_connected=False,
    )

