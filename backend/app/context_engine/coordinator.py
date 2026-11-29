"""Scan lifecycle coordinator, deduplication, artifact caching, and WS progress broadcaster."""

import asyncio
import logging
import os
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi import WebSocket

from app.context_engine.relationship_analyzer import RelationshipAnalyzer
from app.context_engine.scanner import RepoScannerService, ScanArtifact
from app.models.context_schemas import ScanJobStatus

logger = logging.getLogger(__name__)


class WsManager:
    """Tracks connected `/ws/status` WebSocket clients and broadcasts JSON events."""

    def __init__(self) -> None:
        self._clients: set[WebSocket] = set()

    async def connect(self, websocket: WebSocket) -> None:
        await websocket.accept()
        self._clients.add(websocket)

    def disconnect(self, websocket: WebSocket) -> None:
        self._clients.discard(websocket)

    async def broadcast(self, payload: dict[str, Any]) -> None:
        stale: list[WebSocket] = []
        for ws in list(self._clients):
            try:
                await ws.send_json(payload)
            except Exception:
                stale.append(ws)
        for ws in stale:
            self._clients.discard(ws)


class RepositoryContextCoordinator:
    """Coordinates deduplicated background repository scans and caches latest scan artifacts."""

    def __init__(
        self,
        scanner: RepoScannerService,
        relationship_analyzer: RelationshipAnalyzer,
        ws_manager: WsManager,
    ) -> None:
        self.scanner = scanner
        self.relationship_analyzer = relationship_analyzer
        self.ws_manager = ws_manager
        self._artifacts: dict[str, ScanArtifact] = {}
        self._jobs: dict[str, ScanJobStatus] = {}
        self._active_tasks: dict[str, asyncio.Task[None]] = {}
        self._last_root: str | None = None

    @staticmethod
    def _key(project_root: Path) -> str:
        return os.path.realpath(project_root)

    def get_cached_artifact(self, project_root: Path) -> ScanArtifact | None:
        return self._artifacts.get(self._key(project_root))

    def ensure_scanned_sync(self, project_root: Path) -> ScanArtifact:
        """Return cached scan artifact or run a synchronous scan (used by direct read queries)."""
        key = self._key(project_root)
        cached = self._artifacts.get(key)
        if cached is not None:
            return cached

        artifact = self.scanner.scan_repository(project_root)
        self.relationship_analyzer.analyze_artifact(artifact)
        self._artifacts[key] = artifact
        self._last_root = key
        self._jobs[key] = ScanJobStatus(
            job_id="sync-" + uuid.uuid4().hex[:8],
            project_root=key,
            state="completed",
            progress_percent=100,
            current_step="Repository context ready",
            started_at=datetime.now(UTC),
            completed_at=datetime.now(UTC),
            summary_stats=self._stats_from_artifact(artifact),
        )
        return artifact

    def get_status(self, project_root: Path | None = None) -> ScanJobStatus:
        key = self._key(project_root) if project_root else self._last_root
        if not key or key not in self._jobs:
            return ScanJobStatus(state="idle", progress_percent=0, current_step="Idle")
        return self._jobs[key]

    async def start_background_scan(
        self, project_root: Path, *, force: bool = False
    ) -> ScanJobStatus:
        key = self._key(project_root)
        self._last_root = key

        existing_task = self._active_tasks.get(key)
        if existing_task is not None and not existing_task.done():
            current = self._jobs[key].model_copy(update={"deduplicated": True})
            return current

        if not force and key in self._artifacts and key in self._jobs:
            status = self._jobs[key].model_copy(update={"deduplicated": True})
            return status

        job_id = uuid.uuid4().hex[:12]
        job = ScanJobStatus(
            job_id=job_id,
            project_root=key,
            state="scanning",
            progress_percent=5,
            current_step="Starting repository scan...",
            deduplicated=False,
            started_at=datetime.now(UTC),
        )
        self._jobs[key] = job
        await self._emit_status(job)

        loop = asyncio.get_running_loop()
        task = asyncio.create_task(self._run_scan_task(key, Path(key), job_id, loop))
        self._active_tasks[key] = task
        return job

    async def _run_scan_task(
        self,
        key: str,
        project_root: Path,
        job_id: str,
        loop: asyncio.AbstractEventLoop,
    ) -> None:
        def progress_cb(pct: int, state: str, step: str) -> None:
            updated = self._jobs[key].model_copy(
                update={
                    "state": state,
                    "progress_percent": pct,
                    "current_step": step,
                }
            )
            self._jobs[key] = updated
            asyncio.run_coroutine_threadsafe(self._emit_status(updated), loop)

        try:
            artifact = await asyncio.to_thread(
                self.scanner.scan_repository, project_root, progress_cb
            )
            await asyncio.to_thread(self.relationship_analyzer.analyze_artifact, artifact)
            self._artifacts[key] = artifact
            completed = self._jobs[key].model_copy(
                update={
                    "state": "completed",
                    "progress_percent": 100,
                    "current_step": "Repository context ready",
                    "completed_at": datetime.now(UTC),
                    "summary_stats": self._stats_from_artifact(artifact),
                }
            )
            self._jobs[key] = completed
            await self._emit_status(completed)
        except Exception as exc:
            logger.exception("Repository scan failed for %s: %s", key, exc)
            failed = self._jobs[key].model_copy(
                update={
                    "state": "failed",
                    "current_step": "Repository scan failed",
                    "completed_at": datetime.now(UTC),
                    "error": str(exc),
                }
            )
            self._jobs[key] = failed
            await self._emit_status(failed)
        finally:
            self._active_tasks.pop(key, None)

    async def _emit_status(self, job: ScanJobStatus) -> None:
        await self.ws_manager.broadcast(
            {
                "type": "agent_stage_update",
                "stage_id": "repository_context",
                "phase": 2,
                "state": job.state,
                "progress_percent": job.progress_percent,
                "current_step": job.current_step,
                "project_root": job.project_root,
                "error": job.error,
                "summary_stats": job.summary_stats,
                "timestamp": datetime.now(UTC).isoformat(),
            }
        )

    @staticmethod
    def _stats_from_artifact(artifact: ScanArtifact) -> dict[str, Any]:
        s = artifact.summary
        return {
            "files_analyzed": s.analyzed_source_files,
            "functions": s.total_functions,
            "classes": s.total_classes,
            "imports": s.total_imports,
            "tests": len(s.metadata.test_files),
            "syntax_errors": len(s.syntax_errors),
        }
