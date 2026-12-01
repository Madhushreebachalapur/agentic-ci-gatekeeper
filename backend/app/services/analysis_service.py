"""Service layer managing Phase 3 analysis run lifecycles, background execution, and concurrency."""

from __future__ import annotations

import asyncio
import logging
import uuid
from datetime import UTC, datetime
from pathlib import Path

from app.agents.orchestrator import Phase3Orchestrator
from app.ai_boundary.llm_provider import BaseLLMProvider
from app.config.settings import Settings
from app.models.finding_schemas import (
    AnalysisRunRequest,
    AnalysisRunResponse,
    AnalysisSummary,
)
from app.services.database import DatabaseService

logger = logging.getLogger(__name__)


class AnalysisService:
    """Manages multi-agent logic analysis jobs."""

    def __init__(
        self,
        orchestrator: Phase3Orchestrator,
        llm_provider: BaseLLMProvider,
        db: DatabaseService,
        settings: Settings,
    ) -> None:
        self.orchestrator = orchestrator
        self.llm_provider = llm_provider
        self.db = db
        self.settings = settings
        self._active_tasks: dict[str, asyncio.Task] = {}
        self._running_runs: dict[str, AnalysisRunResponse] = {}

    def is_provider_configured(self) -> bool:
        return self.llm_provider.is_configured

    async def start_analysis(
        self,
        project_root: Path,
        request: AnalysisRunRequest,
    ) -> AnalysisRunResponse:
        """Start a new analysis run (deduplicating if one is already active for this root)."""
        root_str = str(project_root)

        # Check if already running for this project
        for run_id, task in list(self._active_tasks.items()):
            if not task.done():
                running = self._running_runs.get(run_id)
                if running and running.project_root == root_str:
                    logger.info("Reusing in-progress analysis run %s for %s", run_id, root_str)
                    return running

        run_id = str(uuid.uuid4())
        started_at = datetime.now(UTC)

        # Check if provider is configured
        if not self.llm_provider.is_configured:
            err_msg = (
                f"AI analysis unavailable: LLM provider '{self.llm_provider.provider_name}' "
                "is not configured with an API key."
            )
            summary = AnalysisSummary(
                status="failed",
                provider=self.llm_provider.provider_name,
                model=self.settings.llm_model,
            )
            resp = AnalysisRunResponse(
                run_id=run_id,
                project_root=root_str,
                scope=request.scope,
                status="failed",
                started_at=started_at,
                completed_at=started_at,
                summary=summary,
                errors=[err_msg],
                provider_unconfigured=True,
            )
            self.db.save_analysis_run(resp)
            return resp

        # Initial in-memory response
        initial_resp = AnalysisRunResponse(
            run_id=run_id,
            project_root=root_str,
            scope=request.scope,
            status="queued",
            started_at=started_at,
            summary=AnalysisSummary(
                status="queued",
                provider=self.llm_provider.provider_name,
                model=self.settings.llm_model,
            ),
        )
        self._running_runs[run_id] = initial_resp

        # Spawn background orchestrator task
        task = asyncio.create_task(
            self._execute_and_track(run_id, project_root, request)
        )
        self._active_tasks[run_id] = task

        return initial_resp

    async def _execute_and_track(
        self,
        run_id: str,
        project_root: Path,
        request: AnalysisRunRequest,
    ) -> None:
        try:
            result = await self.orchestrator.execute_run(
                run_id=run_id,
                project_root=project_root,
                request=request,
                provider_name=self.llm_provider.provider_name,
                model_name=self.settings.llm_model,
            )
            self._running_runs[run_id] = result
        except asyncio.CancelledError:
            logger.info("Analysis run %s was cancelled.", run_id)
            if run_id in self._running_runs:
                self._running_runs[run_id].status = "cancelled"
        except Exception as exc:
            logger.error("Analysis run %s encountered unhandled exception: %s", run_id, exc)
            if run_id in self._running_runs:
                self._running_runs[run_id].status = "failed"
                self._running_runs[run_id].errors.append(str(exc))
        finally:
            self._active_tasks.pop(run_id, None)

    async def cancel_analysis(self, run_id: str) -> bool:
        task = self._active_tasks.get(run_id)
        if task and not task.done():
            task.cancel()
            self.db.update_analysis_run(run_id=run_id, status="cancelled")
            return True
        return False

    def get_run(self, run_id: str) -> dict | None:
        if run_id in self._running_runs:
            data = self._running_runs[run_id].model_dump()
        else:
            data = self.db.get_analysis_run(run_id)
        if data and self.orchestrator.approval_service is not None:
            return self.orchestrator.approval_service.enrich_run_dict(data)
        return data

    def list_runs(self, project_root: str, limit: int = 10) -> list[dict]:
        return self.db.list_analysis_runs(project_root, limit)

