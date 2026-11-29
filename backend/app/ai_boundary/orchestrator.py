"""LangGraph-ready multi-agent orchestration boundary (design only for Phase 2+)."""

from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, Protocol


class AgentStageId(StrEnum):
    REPOSITORY_CONTEXT = "repository_context"
    LOGIC_ANALYSIS = "logic_analysis"
    CODE_CORRECTION = "code_correction"
    UNIT_TEST_GENERATION = "unit_test_generation"
    TEST_EXECUTION = "test_execution"
    RISK_APPROVAL = "risk_approval"
    COMMIT_GATE = "commit_gate"


@dataclass(frozen=True)
class StageDescriptor:
    id: AgentStageId
    name: str
    phase: int
    description: str


PLANNED_AGENT_STAGES: tuple[StageDescriptor, ...] = (
    StageDescriptor(
        id=AgentStageId.REPOSITORY_CONTEXT,
        name="Repository Context",
        phase=2,
        description="Resolves related files, AST imports, dependencies, and test topology.",
    ),
    StageDescriptor(
        id=AgentStageId.LOGIC_ANALYSIS,
        name="Logic Analysis",
        phase=3,
        description=(
            "Detects contextual logic flaws, edge-case regressions, "
            "and invariant violations."
        ),
    ),
    StageDescriptor(
        id=AgentStageId.CODE_CORRECTION,
        name="Code Correction",
        phase=4,
        description="Generates reviewable minimal patches with diff inspection.",
    ),
    StageDescriptor(
        id=AgentStageId.UNIT_TEST_GENERATION,
        name="Unit Test Generation",
        phase=5,
        description="Synthesizes targeted unit tests aligned with repository conventions.",
    ),
    StageDescriptor(
        id=AgentStageId.TEST_EXECUTION,
        name="Test Execution",
        phase=6,
        description="Runs test suites in bounded validation loops and captures results.",
    ),
    StageDescriptor(
        id=AgentStageId.RISK_APPROVAL,
        name="Risk & Approval",
        phase=7,
        description=(
            "Classifies risky changes (schema, auth, infra, destructive ops) "
            "for human sign-off."
        ),
    ),
    StageDescriptor(
        id=AgentStageId.COMMIT_GATE,
        name="Commit Gate",
        phase=8,
        description="Produces evidence-backed PASS / BLOCKED / NEEDS REVIEW decision.",
    ),
)


@dataclass
class GatekeeperWorkflowState:
    """Shared state contract designed for a future LangGraph StateGraph."""

    project_root: str
    changed_files: list[str] = field(default_factory=list)
    context_bundle: dict[str, Any] = field(default_factory=dict)
    findings: list[dict[str, Any]] = field(default_factory=list)
    proposed_patches: list[dict[str, Any]] = field(default_factory=list)
    generated_tests: list[dict[str, Any]] = field(default_factory=list)
    test_results: dict[str, Any] = field(default_factory=dict)
    risk_flags: list[dict[str, Any]] = field(default_factory=list)
    human_approvals: dict[str, bool] = field(default_factory=dict)
    gate_decision: str | None = None


class OrchestratorBoundary(Protocol):
    """Contract that Phase 2+ LangGraph orchestrator implementations will satisfy."""

    async def run_workflow(self, initial_state: GatekeeperWorkflowState) -> GatekeeperWorkflowState:
        """Execute the multi-agent CI gatekeeper workflow."""
        ...
