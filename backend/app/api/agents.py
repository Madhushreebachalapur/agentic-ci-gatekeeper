"""Agent pipeline status endpoint reflecting Phase 3 live states."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.ai_boundary.orchestrator import PLANNED_AGENT_STAGES, AgentStageId
from app.api.dependencies import ServiceContainer, get_container
from app.models.schemas import AgentStagePlaceholder, AgentSystemStatusResponse

router = APIRouter(prefix="/agents", tags=["agents"])


@router.get("/status", response_model=AgentSystemStatusResponse)
def get_agent_system_status(
    container: ServiceContainer = Depends(get_container),
) -> AgentSystemStatusResponse:
    active_root = None
    try:
        active_root = container.project_service.get_active_project_root()
    except Exception:
        active_root = None

    job = container.context_coordinator.get_status(active_root)
    provider_configured = container.analysis_service.is_provider_configured()
    provider_name = container.llm_provider.provider_name

    stages: list[AgentStagePlaceholder] = []

    for stage in PLANNED_AGENT_STAGES:
        if stage.id == AgentStageId.REPOSITORY_CONTEXT:
            stages.append(
                AgentStagePlaceholder(
                    id=stage.id.value,
                    name=stage.name,
                    phase=stage.phase,
                    description=stage.description,
                    status=job.state,
                    progress_percent=job.progress_percent,
                    status_message=job.current_step,
                    stats=job.summary_stats,
                )
            )

        elif stage.id == AgentStageId.LOGIC_ANALYSIS:
            # Phase 3 analysis is available, but the pipeline is not
            # considered connected until an analysis job is actively running.
            stages.append(
                AgentStagePlaceholder(
                    id=stage.id.value,
                    name=stage.name,
                    phase=stage.phase,
                    description=stage.description,
                    status="not_connected",
                    status_message=(
                        f"{provider_name.capitalize()} configured; awaiting analysis"
                        if provider_configured
                        else "LLM provider not configured"
                    ),
                )
            )

        else:
            stages.append(
                AgentStagePlaceholder(
                    id=stage.id.value,
                    name=stage.name,
                    phase=stage.phase,
                    description=stage.description,
                    status="not_connected",
                )
            )

    return AgentSystemStatusResponse(
        phase=3,
        connected=False,
        message=(
            f"Phase 3 Multi-Agent Logic Analysis available ({provider_name})."
            if provider_configured
            else "Phase 3 active. LLM provider is unconfigured. "
            "Configure the selected provider in .env."
        ),
        stages=stages,
    )