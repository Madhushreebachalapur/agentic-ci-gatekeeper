"""Project lifecycle, recent history, and safe directory browsing service."""

import logging
import os
import string
from datetime import datetime
from pathlib import Path

from app.git_integration.git_service import GitService
from app.models.schemas import (
    BrowseDirectoriesResponse,
    DirectoryEntry,
    ProjectMetadata,
    RecentProjectsResponse,
)
from app.services.database import DatabaseService
from app.utils.exceptions import InvalidProjectPathError, ProjectNotOpenError
from app.utils.path_security import validate_project_root

logger = logging.getLogger(__name__)


class ProjectService:
    """Manages opening, tracking, and resolving local project workspaces."""

    def __init__(self, db: DatabaseService, git_service: GitService) -> None:
        self.db = db
        self.git_service = git_service

    def open_project(self, path_str: str) -> ProjectMetadata:
        root = validate_project_root(path_str)
        name = root.name or str(root)
        record = self.db.upsert_project(name=name, root_path=str(root))
        logger.info("Opened project '%s' at %s", name, root)
        return self._to_metadata(record)

    def get_active_project_root(self) -> Path:
        record = self.db.get_active_project_record()
        if not record:
            raise ProjectNotOpenError()

        try:
            return validate_project_root(record["root_path"])
        except Exception as exc:
            self.db.clear_active_project()
            raise ProjectNotOpenError(
                f"Previously active project is no longer accessible: {exc}"
            ) from exc

    def get_active_project(self) -> ProjectMetadata | None:
        record = self.db.get_active_project_record()
        if not record:
            return None
        try:
            validate_project_root(record["root_path"])
        except Exception:
            self.db.clear_active_project()
            return None
        return self._to_metadata(record)

    def get_recent_projects(self) -> RecentProjectsResponse:
        active = self.get_active_project()
        recent_records = self.db.list_recent_projects(limit=10)
        recent: list[ProjectMetadata] = []
        for rec in recent_records:
            if Path(rec["root_path"]).is_dir():
                recent.append(self._to_metadata(rec))
        return RecentProjectsResponse(active_project=active, recent_projects=recent)

    def browse_directories(self, path_str: str | None = None) -> BrowseDirectoriesResponse:
        """Browse local filesystem folders (directories only) to support the Open Project UI."""
        target = Path(os.path.expanduser(path_str.strip())) if path_str else Path.home()
        try:
            resolved = Path(os.path.realpath(target))
        except OSError as exc:
            raise InvalidProjectPathError(f"Cannot resolve directory path: {exc}") from exc

        if not resolved.exists() or not resolved.is_dir():
            raise InvalidProjectPathError(f"Directory does not exist: {resolved}")

        entries: list[DirectoryEntry] = []
        try:
            with os.scandir(resolved) as it:
                for entry in it:
                    if entry.name.startswith("."):
                        continue
                    try:
                        if entry.is_dir(follow_symlinks=False):
                            entries.append(
                                DirectoryEntry(name=entry.name, path=str(Path(entry.path)))
                            )
                    except OSError:
                        continue
        except PermissionError as exc:
            raise InvalidProjectPathError(f"Permission denied listing {resolved}") from exc

        entries.sort(key=lambda item: item.name.lower())
        parent = str(resolved.parent) if resolved.parent != resolved else None
        roots = self._list_system_roots()
        return BrowseDirectoriesResponse(
            current_path=str(resolved),
            parent_path=parent,
            directories=entries[:200],
            roots=roots,
        )

    def _list_system_roots(self) -> list[str]:
        if os.name == "nt":
            roots: list[str] = []
            for letter in string.ascii_uppercase:
                drive = f"{letter}:\\"
                if os.path.exists(drive):
                    roots.append(drive)
            return roots
        return ["/"]

    def _to_metadata(self, record: dict) -> ProjectMetadata:
        root_path = Path(record["root_path"])
        git_status = self.git_service.inspect_repository(root_path)
        return ProjectMetadata(
            id=int(record["id"]),
            name=str(record["name"]),
            root_path=str(root_path),
            is_git_repo=git_status.is_git_repo,
            git_branch=git_status.branch,
            last_opened_at=datetime.fromisoformat(record["last_opened_at"]),
            created_at=datetime.fromisoformat(record["created_at"]),
        )

