"""Change detection engine combining Git status, diff hunks, IDE unsaved edits, and scopes."""

import logging
from pathlib import Path

from app.context_engine.scanner import ScanArtifact
from app.git_integration.git_service import GitService
from app.models.context_schemas import (
    AnalysisScope,
    ChangeDetectionResponse,
    ChangedFileDetail,
    LineRange,
)
from app.utils.exceptions import PathTraversalError
from app.utils.path_security import normalize_relative_path

logger = logging.getLogger(__name__)


class ChangeDetectionService:
    """Detects repository & IDE-session changes and resolves Phase 2 analysis scopes."""

    def __init__(self, git_service: GitService) -> None:
        self.git_service = git_service

    def detect_changes(
        self,
        *,
        project_root: Path,
        scope: AnalysisScope = "modified_files",
        current_file: str | None = None,
        unsaved_paths: list[str] | None = None,
        scan_artifact: ScanArtifact | None = None,
    ) -> ChangeDetectionResponse:
        git_status = self.git_service.inspect_repository(project_root)

        normalized_unsaved: set[str] = set()
        for raw_path in unsaved_paths or []:
            try:
                normalized_unsaved.add(normalize_relative_path(raw_path))
            except PathTraversalError as exc:
                logger.debug("Ignoring invalid unsaved path '%s': %s", raw_path, exc)

        normalized_current: str | None = None
        if current_file:
            try:
                normalized_current = normalize_relative_path(current_file)
            except Exception:
                normalized_current = None

        non_git_limitations: list[str] = []
        by_path: dict[str, ChangedFileDetail] = {}

        if not git_status.git_available:
            non_git_limitations.append(
                "Git executable is unavailable on PATH; showing IDE unsaved changes only."
            )
        elif not git_status.is_git_repo:
            non_git_limitations.append(
                "Directory is not a Git repository; staged, unstaged, deleted, and renamed "
                "Git statuses are unavailable. Tracking IDE unsaved edits only."
            )
        else:
            for gf in git_status.files:
                ranges: list[LineRange] = []
                if gf.status_label in ("modified", "added", "renamed"):
                    if gf.staged:
                        ranges.extend(
                            self.git_service.get_changed_line_ranges(
                                project_root, gf.path, staged=True
                            )
                        )
                    if gf.unstaged:
                        ranges.extend(
                            self.git_service.get_changed_line_ranges(
                                project_root, gf.path, staged=False
                            )
                        )
                by_path[gf.path] = ChangedFileDetail(
                    path=gf.path,
                    git_status=gf.status_label,
                    staged=gf.staged,
                    unstaged=gf.unstaged,
                    untracked=gf.status_label == "untracked",
                    deleted=gf.status_label == "deleted",
                    renamed=gf.status_label == "renamed",
                    unsaved_in_ide=gf.path in normalized_unsaved,
                    changed_lines=ranges,
                )

        # Merge IDE unsaved changes that are not already in Git dirty list
        for upath in sorted(normalized_unsaved):
            if upath in by_path:
                by_path[upath].unsaved_in_ide = True
            else:
                by_path[upath] = ChangedFileDetail(
                    path=upath,
                    git_status=None,
                    unsaved_in_ide=True,
                )

        all_changes = sorted(by_path.values(), key=lambda c: c.path.lower())
        modified_files = [
            c
            for c in all_changes
            if c.git_status == "modified" or c.unsaved_in_ide
        ]
        staged_files = [c for c in all_changes if c.staged]
        unstaged_files = [c for c in all_changes if c.unstaged]
        untracked_files = [c for c in all_changes if c.untracked]
        deleted_files = [c for c in all_changes if c.deleted]
        renamed_files = [c for c in all_changes if c.renamed]
        unsaved_ide_files = [c for c in all_changes if c.unsaved_in_ide]

        scope_files, empty_reason = self._resolve_scope(
            scope=scope,
            current_file=normalized_current,
            all_changes=all_changes,
            staged_files=staged_files,
            is_git_repo=git_status.is_git_repo,
            scan_artifact=scan_artifact,
        )

        return ChangeDetectionResponse(
            git_available=git_status.git_available,
            is_git_repo=git_status.is_git_repo,
            branch=git_status.branch,
            non_git_limitations=non_git_limitations,
            modified_files=modified_files,
            staged_files=staged_files,
            unstaged_files=unstaged_files,
            untracked_files=untracked_files,
            deleted_files=deleted_files,
            renamed_files=renamed_files,
            unsaved_ide_files=unsaved_ide_files,
            all_changed_files=all_changes,
            scope=scope,
            scope_files=scope_files,
            scope_empty_reason=empty_reason,
        )

    @staticmethod
    def _resolve_scope(
        *,
        scope: AnalysisScope,
        current_file: str | None,
        all_changes: list[ChangedFileDetail],
        staged_files: list[ChangedFileDetail],
        is_git_repo: bool,
        scan_artifact: ScanArtifact | None,
    ) -> tuple[list[str], str | None]:
        if scope == "current_file":
            if current_file:
                return [current_file], None
            return [], "No file is currently open in the editor."

        if scope == "modified_files":
            active = [c.path for c in all_changes if not c.deleted]
            if active:
                return active, None
            if is_git_repo:
                return [], "Working tree is clean and no files have unsaved IDE edits."
            return [], "No unsaved IDE edits detected in this non-Git folder."

        if scope == "staged_files":
            if not is_git_repo:
                return [], "Staged files scope requires a Git repository."
            staged = [c.path for c in staged_files if not c.deleted]
            if staged:
                return staged, None
            return [], "No files are currently staged in Git."

        # entire_project
        if scan_artifact is None:
            return [], "Run a repository scan first to populate Entire Project scope."
        paths = [f.path for f in scan_artifact.summary.files]
        if paths:
            return paths, None
        return [], "Repository scan found no analyzable text files."
