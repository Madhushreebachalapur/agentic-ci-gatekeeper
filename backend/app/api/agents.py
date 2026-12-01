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

        elif stage.id == AgentStageId.CODE_CORRECTION:
            stages.append(
                AgentStagePlaceholder(
                    id=stage.id.value,
                    name=stage.name,
                    phase=5,
                    description=stage.description,
                    status="idle" if provider_configured else "not_connected",
                    status_message=(
                        f"Ready ({provider_name.capitalize()}); "
                        "eligibility-gated patch generation & atomic apply"
                        if provider_configured
                        else "LLM provider not configured"
                    ),
                )
            )

        elif stage.id == AgentStageId.UNIT_TEST_GENERATION:
            stages.append(
                AgentStagePlaceholder(
                    id=stage.id.value,
                    name=f"{stage.name} (LLM)",
                    phase=6,
                    description=stage.description,
                    status="idle" if provider_configured else "not_connected",
                    status_message=(
                        f"Ready ({provider_name.capitalize()}); AST-scanned pytest generation"
                        if provider_configured
                        else "LLM provider not configured"
                    ),
                )
            )

        elif stage.id == AgentStageId.TEST_EXECUTION:
            stages.append(
                AgentStagePlaceholder(
                    id=stage.id.value,
                    name=f"{stage.name} (Deterministic)",
                    phase=6,
                    description=stage.description,
                    status="idle",
                    status_message="Ready (Isolated temp-copy pytest runner)",
                )
            )

        elif stage.id == AgentStageId.RISK_APPROVAL:
            # Phase 4 Risk & Approval engine is deterministic (no LLM)
            stages.append(
                AgentStagePlaceholder(
                    id=stage.id.value,
                    name=f"{stage.name} (Deterministic)",
                    phase=4,
                    description=stage.description,
                    status="idle",
                    status_message="Ready (Deterministic Risk & Policy Engine)",
                )
            )

        elif stage.id == AgentStageId.COMMIT_GATE:
            stages.append(
                AgentStagePlaceholder(
                    id=stage.id.value,
                    name=f"{stage.name} (Deterministic)",
                    phase=6,
                    description=stage.description,
                    status="idle",
                    status_message="Ready (Evidence-backed release gate; read-only)",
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
        phase=6,
        connected=False,
        message=(
            f"Phase 6 MVP active: Test Generation, Validation & Commit Gate ({provider_name})."
            if provider_configured
            else "Phase 6 MVP active. LLM provider is unconfigured. "
            "Configure the selected provider in .env."
        ),
        stages=stages,
    )