"""Agent 1: Repository Context Agent (Deterministic wrapper around Phase 2 Context Engine).

Reuses Phase 2 ContextPackBuilder without duplication or fake LLM calls.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from pathlib import Path

from app.config.settings import Settings
from app.context_engine.context_pack import ContextPackBuilder
from app.context_engine.coordinator import RepositoryContextCoordinator
from app.context_engine.scanner import ScanArtifact
from app.models.context_schemas import AnalysisScope, ContextPack
from app.models.finding_schemas import AnalysisCostEstimate

logger = logging.getLogger(__name__)


@dataclass
class ContextReport:
    context_pack: ContextPack
    cost_estimate: AnalysisCostEstimate
    formatted_pack_text: str
    target_summary: str
    changed_lines_summary: str
    artifact: ScanArtifact | None = None


class RepositoryContextAgent:
    """Deterministic agent that executes the Phase 2 context retrieval engine."""

    def __init__(
        self,
        context_pack_builder: ContextPackBuilder,
        coordinator: RepositoryContextCoordinator,
        settings: Settings,
    ) -> None:
        self.context_pack_builder = context_pack_builder
        self.coordinator = coordinator
        self.settings = settings

    async def run(
        self,
        project_root: Path,
        scope: AnalysisScope,
        target_file: str | None = None,
        target_symbol: str | None = None,
        unsaved_paths: list[str] | None = None,
        unsaved_contents: dict[str, str] | None = None,
    ) -> ContextReport:
        artifact = self.coordinator.ensure_scanned_sync(project_root)
        context_pack = self.context_pack_builder.build_context_pack(
            project_root=project_root,
            artifact=artifact,
            scope=scope,
            target_file=target_file,
            target_symbol=target_symbol,
            unsaved_paths=unsaved_paths or [],
            unsaved_contents=unsaved_contents or {},
        )

        # Estimate tokens / cost
        total_chars = (
            len(context_pack.target.source or "")
            + sum(len(item.content) for item in context_pack.related_context)
            + len(context_pack.change_info.git_diff or "")
        )
        target_files = context_pack.target.included_files
        total_files = len(target_files) or (1 if context_pack.target.file_path else 0)
        estimated_tokens = total_chars // 4

        max_chars = self.settings.analysis_max_chars_per_run
        max_files = self.settings.analysis_max_files_per_run
        within_limits = total_chars <= max_chars and total_files <= max_files
        limit_reason = None
        if not within_limits:
            limit_reason = (
                f"Scope exceeded caps: {total_chars:,} chars (max {max_chars:,}) "
                f"or {total_files} files (max {max_files})."
            )

        cost_est = AnalysisCostEstimate(
            estimated_files=total_files,
            estimated_chars=total_chars,
            estimated_tokens=estimated_tokens,
            within_limits=within_limits,
            limit_reason=limit_reason,
        )

        # Format context into structured text representation
        lines: list[str] = []
        target = context_pack.target
        lines.append(f"Target scope: {target.scope}")
        if target.file_path:
            lines.append(f"Target file: {target.file_path}")
        if target.symbol_name:
            lines.append(f"Target symbol: {target.symbol_name}")
        if target.source:
            lines.append(f"\n--- TARGET SOURCE ({target.file_path or 'unknown'}) ---")
            lines.append(target.source)

        if context_pack.change_info.git_diff:
            lines.append("\n--- GIT DIFF ---")
            lines.append(context_pack.change_info.git_diff)

        if context_pack.related_context:
            lines.append("\n--- RELATED CONTEXT ITEMS ---")
            for item in context_pack.related_context:
                lines.append(
                    f"\n[Item: {item.context_type} | {item.file_path} "
                    f"lines {item.line_range.start_line}-{item.line_range.end_line} | "
                    f"why: {item.why_included}]"
                )
                lines.append(item.content)

        formatted_pack_text = "\n".join(lines)

        target_summary = (
            target.symbol_name
            or target.file_path
            or f"{len(target.included_files)} files in scope"
        )

        ch_lines = [
            f"{r.start_line}-{r.end_line}"
            for r in context_pack.change_info.changed_lines
        ]
        changed_lines_summary = ", ".join(ch_lines) if ch_lines else "entire file/none specified"

        return ContextReport(
            context_pack=context_pack,
            cost_estimate=cost_est,
            formatted_pack_text=formatted_pack_text,
            target_summary=target_summary,
            changed_lines_summary=changed_lines_summary,
            artifact=artifact,
        )
