"""Application service container and FastAPI dependency providers."""

from __future__ import annotations

from dataclasses import dataclass

from fastapi import Request

from app.agents.context_agent import RepositoryContextAgent
from app.agents.logic_agent import LogicAnalysisAgent
from app.agents.orchestrator import Phase3Orchestrator
from app.agents.patch_agent import PatchGenerationAgent
from app.agents.test_agent import TestGenerationAgent
from app.ai_boundary.llm_provider import BaseLLMProvider, create_llm_provider
from app.config.settings import Settings
from app.context_engine.change_detection import ChangeDetectionService
from app.context_engine.context_pack import ContextPackBuilder
from app.context_engine.context_retrieval import ContextRetrievalService
from app.context_engine.coordinator import RepositoryContextCoordinator, WsManager
from app.context_engine.relationship_analyzer import RelationshipAnalyzer
from app.context_engine.scanner import RepoScannerService
from app.git_integration.git_service import GitService
from app.patch_engine.eligibility import PatchEligibilityService
from app.risk_engine.policy_engine import PolicyEngine
from app.risk_engine.risk_scorer import RiskScoringEngine
from app.services.analysis_service import AnalysisService
from app.services.approval_service import ApprovalService
from app.services.audit_service import AuditService
from app.services.database import DatabaseService
from app.services.file_service import FileService
from app.services.gate_service import CommitGateService
from app.services.patch_service import PatchService
from app.services.project_service import ProjectService
from app.services.terminal_service import TerminalService
from app.services.test_service import TestProposalService
from app.test_engine.executor import IsolatedPytestExecutor
from app.test_engine.validation_engine import ValidationEngine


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
    risk_scorer: RiskScoringEngine
    policy_engine: PolicyEngine
    audit_service: AuditService
    approval_service: ApprovalService
    patch_eligibility: PatchEligibilityService
    patch_agent: PatchGenerationAgent
    patch_service: PatchService
    test_agent: TestGenerationAgent
    test_service: TestProposalService
    pytest_executor: IsolatedPytestExecutor
    validation_engine: ValidationEngine
    gate_service: CommitGateService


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

    # Phase 4 Risk, Policy, HITL Approval, & Audit
    risk_scorer = RiskScoringEngine(
        settings=settings,
        relationship_analyzer=relationship_analyzer,
    )
    policy_engine = PolicyEngine()
    audit_service = AuditService(db=db)
    approval_service = ApprovalService(
        settings=settings,
        db=db,
        risk_scorer=risk_scorer,
        policy_engine=policy_engine,
        audit_service=audit_service,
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
        approval_service=approval_service,
    )
    analysis_service = AnalysisService(
        orchestrator=orchestrator,
        llm_provider=llm_provider,
        db=db,
        settings=settings,
    )

    # Phase 5 Patch Generation, Eligibility, Validation & Safe Application
    patch_eligibility = PatchEligibilityService()
    patch_agent = PatchGenerationAgent(provider=llm_provider, settings=settings)
    patch_service = PatchService(
        settings=settings,
        db=db,
        eligibility_service=patch_eligibility,
        patch_agent=patch_agent,
        risk_scorer=risk_scorer,
        policy_engine=policy_engine,
        audit_service=audit_service,
    )

    # Phase 6A Unit Test Generation, Safe Execution, Validation & Commit Gate
    test_agent = TestGenerationAgent(provider=llm_provider, settings=settings)
    test_service = TestProposalService(
        settings=settings,
        db=db,
        test_agent=test_agent,
        audit_service=audit_service,
    )
    pytest_executor = IsolatedPytestExecutor(settings=settings)
    validation_engine = ValidationEngine(
        settings=settings,
        db=db,
        executor=pytest_executor,
        audit_service=audit_service,
    )
    gate_service = CommitGateService(
        settings=settings,
        db=db,
        audit_service=audit_service,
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
        risk_scorer=risk_scorer,
        policy_engine=policy_engine,
        audit_service=audit_service,
        approval_service=approval_service,
        patch_eligibility=patch_eligibility,
        patch_agent=patch_agent,
        patch_service=patch_service,
        test_agent=test_agent,
        test_service=test_service,
        pytest_executor=pytest_executor,
        validation_engine=validation_engine,
        gate_service=gate_service,
    )


def get_container(request: Request) -> ServiceContainer:
    return request.app.state.container
