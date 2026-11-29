"""Application service container and FastAPI dependency providers."""

from __future__ import annotations

from dataclasses import dataclass

from fastapi import Request

from app.agents.context_agent import RepositoryContextAgent
from app.agents.logic_agent import LogicAnalysisAgent
from app.agents.orchestrator import Phase3Orchestrator
from app.ai_boundary.llm_provider import BaseLLMProvider, create_llm_provider
from app.config.settings import Settings
from app.context_engine.change_detection import ChangeDetectionService
from app.context_engine.context_pack import ContextPackBuilder
from app.context_engine.context_retrieval import ContextRetrievalService
from app.context_engine.coordinator import RepositoryContextCoordinator, WsManager
from app.context_engine.relationship_analyzer import RelationshipAnalyzer
from app.context_engine.scanner import RepoScannerService
from app.git_integration.git_service import GitService
from app.services.analysis_service import AnalysisService
from app.services.database import DatabaseService
from app.services.file_service import FileService
from app.services.project_service import ProjectService
from app.services.terminal_service import TerminalService


@dataclass
class ServiceContainer:
    settings: Settings
    db: DatabaseService
    git_service: GitService
    project_service: ProjectService
    file_service: FileService
    terminal_service: TerminalService
    ws_manager: WsManager
    scanner_service: RepoScannerService
    relationship_analyzer: RelationshipAnalyzer
    change_detection_service: ChangeDetectionService
    context_retrieval_service: ContextRetrievalService
    context_pack_builder: ContextPackBuilder
    context_coordinator: RepositoryContextCoordinator
    llm_provider: BaseLLMProvider
    context_agent: RepositoryContextAgent
    logic_agent: LogicAnalysisAgent
    orchestrator: Phase3Orchestrator
    analysis_service: AnalysisService


def build_service_container(settings: Settings) -> ServiceContainer:
    db = DatabaseService(settings.sqlite_db_path)
    git_service = GitService()
    project_service = ProjectService(db=db, git_service=git_service)
    file_service = FileService(settings=settings)
    terminal_service = TerminalService(settings=settings)
    ws_manager = WsManager()
    scanner_service = RepoScannerService(settings=settings)
    relationship_analyzer = RelationshipAnalyzer()
    change_detection_service = ChangeDetectionService(git_service=git_service)
    context_retrieval_service = ContextRetrievalService(
        settings=settings,
        relationship_analyzer=relationship_analyzer,
    )
    context_pack_builder = ContextPackBuilder(
        settings=settings,
        git_service=git_service,
        change_service=change_detection_service,
        retrieval_service=context_retrieval_service,
    )
    context_coordinator = RepositoryContextCoordinator(
        scanner=scanner_service,
        relationship_analyzer=relationship_analyzer,
        ws_manager=ws_manager,
    )

    # Phase 3 AI multi-agent boundary
    llm_provider = create_llm_provider(settings)
    context_agent = RepositoryContextAgent(
        context_pack_builder=context_pack_builder,
        coordinator=context_coordinator,
        settings=settings,
    )
    logic_agent = LogicAnalysisAgent(provider=llm_provider)
    orchestrator = Phase3Orchestrator(
        context_agent=context_agent,
        logic_agent=logic_agent,
        db=db,
        ws_manager=ws_manager,
    )
    analysis_service = AnalysisService(
        orchestrator=orchestrator,
        llm_provider=llm_provider,
        db=db,
        settings=settings,
    )

    return ServiceContainer(
        settings=settings,
        db=db,
        git_service=git_service,
        project_service=project_service,
        file_service=file_service,
        terminal_service=terminal_service,
        ws_manager=ws_manager,
        scanner_service=scanner_service,
        relationship_analyzer=relationship_analyzer,
        change_detection_service=change_detection_service,
        context_retrieval_service=context_retrieval_service,
        context_pack_builder=context_pack_builder,
        context_coordinator=context_coordinator,
        llm_provider=llm_provider,
        context_agent=context_agent,
        logic_agent=logic_agent,
        orchestrator=orchestrator,
        analysis_service=analysis_service,
    )


def get_container(request: Request) -> ServiceContainer:
    return request.app.state.container
