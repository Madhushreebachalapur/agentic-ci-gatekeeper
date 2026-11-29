"""Context Pack Builder assembling structured Phase 3-ready ContextPack payloads."""

from datetime import UTC, datetime
from pathlib import Path

from app.config.settings import Settings
from app.context_engine.change_detection import ChangeDetectionService
from app.context_engine.context_retrieval import ContextRetrievalService
from app.context_engine.scanner import ScanArtifact
from app.git_integration.git_service import GitService
from app.models.context_schemas import (
    AnalysisScope,
    ContextChangeInfo,
    ContextPack,
    ContextTarget,
    ContextTruncationInfo,
    LineRange,
)
from app.utils.path_security import normalize_relative_path, resolve_safe_path


class ContextPackBuilder:
    """Assembles serializable ContextPack v2.0.0 objects without calling any LLM."""

    def __init__(
        self,
        settings: Settings,
        git_service: GitService,
        change_service: ChangeDetectionService,
        retrieval_service: ContextRetrievalService,
    ) -> None:
        self.settings = settings
        self.git_service = git_service
        self.change_service = change_service
        self.retrieval_service = retrieval_service

    def build_context_pack(
        self,
        *,
        project_root: Path,
        artifact: ScanArtifact,
        scope: AnalysisScope = "current_file",
        target_file: str | None = None,
        target_symbol: str | None = None,
        unsaved_paths: list[str] | None = None,
        unsaved_contents: dict[str, str] | None = None,
    ) -> ContextPack:
        clean_target: str | None = None
        if target_file:
            resolve_safe_path(project_root, target_file, allow_root=False)
            clean_target = normalize_relative_path(target_file)

        changes = self.change_service.detect_changes(
            project_root=project_root,
            scope=scope,
            current_file=clean_target,
            unsaved_paths=unsaved_paths,
            scan_artifact=artifact,
        )

        resolved_target_file = clean_target or (
            changes.scope_files[0] if changes.scope_files else None
        )

        retrieved, rel_report, resolved_symbol = self.retrieval_service.retrieve(
            artifact=artifact,
            scope=scope,
            target_file=resolved_target_file,
            target_symbol=target_symbol,
            scope_files=changes.scope_files,
            unsaved_contents=unsaved_contents,
        )

        # Target source & line range
        target_source: str | None = None
        target_range: LineRange | None = None
        if resolved_target_file:
            primary_items = [
                it
                for it in retrieved.items
                if it.context_type in ("target_symbol", "target_source")
                and it.file_path == resolved_target_file
            ]
            if primary_items:
                target_source = primary_items[0].content
                target_range = primary_items[0].line_range

        # Build Change Info with Git diff if available
        change_detail = next(
            (c for c in changes.all_changed_files if c.path == resolved_target_file),
            None,
        )
        git_diff_text = ""
        changed_lines = change_detail.changed_lines if change_detail else []
        change_note: str | None = None

        if not changes.git_available:
            change_note = "Git unavailable; change info reflects IDE session only."
        elif not changes.is_git_repo:
            change_note = "Non-Git workspace; Git status and diffs are unavailable."
        elif resolved_target_file and change_detail and not change_detail.untracked:
            if not change_detail.deleted:
                try:
                    git_diff_text, parsed_lines = self.git_service.get_combined_diff(
                        project_root, resolved_target_file
                    )
                    if parsed_lines and not changed_lines:
                        changed_lines = parsed_lines
                except Exception:
                    git_diff_text = ""
        elif resolved_target_file and change_detail and change_detail.untracked:
            change_note = "Target file is untracked in Git (no baseline diff)."

        change_info = ContextChangeInfo(
            git_available=changes.git_available,
            is_git_repo=changes.is_git_repo,
            branch=changes.branch,
            status_label=change_detail.git_status if change_detail else None,
            staged=change_detail.staged if change_detail else False,
            unstaged=change_detail.unstaged if change_detail else False,
            unsaved_in_ide=change_detail.unsaved_in_ide if change_detail else False,
            changed_lines=changed_lines,
            git_diff=git_diff_text[:12_000],
            note=change_note,
        )

        limitations = list(dict.fromkeys([*retrieved.limitations, *changes.non_git_limitations]))
        if changes.scope_empty_reason and not changes.scope_files:
            limitations.append(changes.scope_empty_reason)
        if resolved_symbol and not (rel_report and rel_report.callers):
            limitations.append(
                f"No callers found for '{resolved_symbol.qualified_name}' inside scanned files."
            )
        if resolved_symbol and not (rel_report and rel_report.related_tests):
            limitations.append(
                f"No tests directly referencing '{resolved_symbol.qualified_name}' were found."
            )

        dropped_reasons: list[str] = []
        if retrieved.truncated:
            dropped_reasons.append(
                f"Context capped at {self.settings.context_pack_max_items} items / "
                f"{self.settings.context_pack_max_chars:,} chars."
            )
        if len(git_diff_text) > 12_000:
            dropped_reasons.append("Git diff truncated at 12,000 characters.")

        return ContextPack(
            schema_version="2.0.0",
            generated_at=datetime.now(UTC),
            target=ContextTarget(
                scope=scope,
                file_path=resolved_target_file,
                symbol_id=resolved_symbol.id if resolved_symbol else None,
                symbol_name=(
                    resolved_symbol.qualified_name if resolved_symbol else target_symbol
                ),
                source=target_source,
                line_range=target_range,
                included_files=changes.scope_files,
            ),
            related_context=retrieved.items,
            project_info=artifact.summary.metadata,
            change_info=change_info,
            limitations=limitations,
            unresolved_references=(
                rel_report.unresolved_references if rel_report else []
            ),
            truncation=ContextTruncationInfo(
                max_items=self.settings.context_pack_max_items,
                returned_items=len(retrieved.items),
                max_chars=self.settings.context_pack_max_chars,
                total_chars=retrieved.total_chars,
                truncated=retrieved.truncated or len(git_diff_text) > 12_000,
                dropped_reasons=dropped_reasons,
            ),
        )
