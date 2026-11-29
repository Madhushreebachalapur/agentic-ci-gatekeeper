"""File tree traversal, safe reading, and safe writing scoped to the active project root."""

import logging
import os
from datetime import UTC, datetime
from pathlib import Path

from app.config.settings import Settings
from app.models.schemas import (
    FileReadResponse,
    FileSaveResponse,
    FileTreeNode,
    ProjectTreeResponse,
)
from app.utils.exceptions import (
    BinaryFileError,
    FileNotFoundDomainError,
    FileTooLargeError,
    PermissionDeniedError,
    UnsupportedFileError,
)
from app.utils.path_security import normalize_relative_path, resolve_safe_path

logger = logging.getLogger(__name__)

IGNORED_DIRS = frozenset(
    {
        ".git",
        "node_modules",
        "__pycache__",
        ".venv",
        "venv",
        ".mypy_cache",
        ".pytest_cache",
        ".ruff_cache",
        "dist",
        "build",
    }
)

EXTENSION_LANGUAGE_MAP: dict[str, str] = {
    ".py": "python",
    ".pyi": "python",
    ".ts": "typescript",
    ".tsx": "typescript",
    ".js": "javascript",
    ".jsx": "javascript",
    ".mjs": "javascript",
    ".cjs": "javascript",
    ".json": "json",
    ".md": "markdown",
    ".mdx": "markdown",
    ".html": "html",
    ".htm": "html",
    ".css": "css",
    ".scss": "scss",
    ".yaml": "yaml",
    ".yml": "yaml",
    ".toml": "ini",
    ".ini": "ini",
    ".cfg": "ini",
    ".env": "dotenv",
    ".sh": "shell",
    ".bash": "shell",
    ".ps1": "powershell",
    ".sql": "sql",
    ".xml": "xml",
    ".svg": "xml",
    ".txt": "plaintext",
    ".log": "plaintext",
    ".gitignore": "plaintext",
    ".dockerignore": "plaintext",
    "dockerfile": "dockerfile",
}


class FileService:
    """Provides safe project-scoped file tree, read, and save operations."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def get_project_tree(self, project_root: Path) -> ProjectTreeResponse:
        real_root = Path(os.path.realpath(project_root))
        counter = [0]
        truncated = [False]

        children = self._walk_dir(
            real_root=real_root,
            current_dir=real_root,
            rel_prefix="",
            depth=0,
            counter=counter,
            truncated=truncated,
        )
        return ProjectTreeResponse(
            project_root=str(real_root),
            project_name=real_root.name or str(real_root),
            total_entries=counter[0],
            truncated=truncated[0],
            tree=children,
        )

    def _walk_dir(
        self,
        *,
        real_root: Path,
        current_dir: Path,
        rel_prefix: str,
        depth: int,
        counter: list[int],
        truncated: list[bool],
    ) -> list[FileTreeNode]:
        if depth >= self.settings.max_tree_depth:
            truncated[0] = True
            return []

        try:
            raw_entries = list(os.scandir(current_dir))
        except OSError:
            return []

        # Directories first, then files; alphabetical case-insensitive
        raw_entries.sort(key=lambda e: (not e.is_dir(follow_symlinks=False), e.name.lower()))
        nodes: list[FileTreeNode] = []

        for entry in raw_entries:
            if counter[0] >= self.settings.max_tree_entries:
                truncated[0] = True
                break

            if entry.is_symlink():
                # Only include symlinks if their real target remains strictly inside project root
                try:
                    target = Path(os.path.realpath(entry.path))
                    target.relative_to(real_root)
                except ValueError:
                    continue

            is_dir = entry.is_dir(follow_symlinks=False)
            if is_dir and entry.name in IGNORED_DIRS:
                continue

            rel_path = f"{rel_prefix}/{entry.name}" if rel_prefix else entry.name
            counter[0] += 1

            if is_dir:
                sub_nodes = self._walk_dir(
                    real_root=real_root,
                    current_dir=Path(entry.path),
                    rel_prefix=rel_path,
                    depth=depth + 1,
                    counter=counter,
                    truncated=truncated,
                )
                nodes.append(
                    FileTreeNode(
                        name=entry.name,
                        path=rel_path,
                        node_type="directory",
                        children=sub_nodes,
                    )
                )
            else:
                try:
                    size = entry.stat(follow_symlinks=False).st_size
                except OSError:
                    size = None
                ext = Path(entry.name).suffix.lower() or None
                nodes.append(
                    FileTreeNode(
                        name=entry.name,
                        path=rel_path,
                        node_type="file",
                        size_bytes=size,
                        extension=ext,
                    )
                )

        return nodes

    def read_file(self, project_root: Path, relative_path: str) -> FileReadResponse:
        clean_rel = normalize_relative_path(relative_path)
        target = resolve_safe_path(project_root, clean_rel)

        if not target.exists():
            raise FileNotFoundDomainError(clean_rel)
        if target.is_dir():
            raise UnsupportedFileError(f"'{clean_rel}' is a directory, not a file.")

        try:
            stat = target.stat()
        except PermissionError as exc:
            raise PermissionDeniedError(f"Permission denied reading '{clean_rel}'.") from exc

        if stat.st_size > self.settings.max_file_size_bytes:
            raise FileTooLargeError(
                clean_rel,
                size_bytes=stat.st_size,
                max_bytes=self.settings.max_file_size_bytes,
            )

        try:
            raw_bytes = target.read_bytes()
        except PermissionError as exc:
            raise PermissionDeniedError(f"Permission denied reading '{clean_rel}'.") from exc
        except OSError as exc:
            raise UnsupportedFileError(f"Unable to read '{clean_rel}': {exc}") from exc

        if self._looks_binary(raw_bytes):
            raise BinaryFileError(clean_rel)

        try:
            text = raw_bytes.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise UnsupportedFileError(
                f"File '{clean_rel}' is not valid UTF-8 text and cannot be edited safely."
            ) from exc

        language = self._detect_language(target.name)
        line_count = text.count("\n") + 1 if text else 0
        modified_at = datetime.fromtimestamp(stat.st_mtime, tz=UTC)

        return FileReadResponse(
            path=clean_rel,
            name=target.name,
            content=text,
            language=language,
            encoding="utf-8",
            size_bytes=len(raw_bytes),
            line_count=line_count,
            modified_at=modified_at,
        )

    def save_file(
        self, project_root: Path, relative_path: str, content: str
    ) -> FileSaveResponse:
        clean_rel = normalize_relative_path(relative_path)
        target = resolve_safe_path(project_root, clean_rel)

        if target.exists() and target.is_dir():
            raise UnsupportedFileError(f"Cannot overwrite directory '{clean_rel}'.")

        encoded = content.encode("utf-8")
        if len(encoded) > self.settings.max_file_size_bytes:
            raise FileTooLargeError(
                clean_rel,
                size_bytes=len(encoded),
                max_bytes=self.settings.max_file_size_bytes,
            )

        if target.exists():
            try:
                existing_sample = target.read_bytes()[:8192]
            except PermissionError as exc:
                raise PermissionDeniedError(
                    f"Permission denied writing '{clean_rel}'."
                ) from exc
            if self._looks_binary(existing_sample):
                raise BinaryFileError(clean_rel)

        if not target.parent.exists():
            raise FileNotFoundDomainError(
                f"Parent directory for '{clean_rel}' does not exist."
            )

        try:
            target.write_bytes(encoded)
            stat = target.stat()
        except PermissionError as exc:
            raise PermissionDeniedError(f"Permission denied saving '{clean_rel}'.") from exc
        except OSError as exc:
            raise UnsupportedFileError(f"Failed to save '{clean_rel}': {exc}") from exc

        line_count = content.count("\n") + 1 if content else 0
        modified_at = datetime.fromtimestamp(stat.st_mtime, tz=UTC)
        logger.info("Saved file '%s' (%d bytes)", clean_rel, len(encoded))

        return FileSaveResponse(
            path=clean_rel,
            size_bytes=len(encoded),
            line_count=line_count,
            modified_at=modified_at,
            saved=True,
        )

    @staticmethod
    def _looks_binary(data: bytes) -> bool:
        if not data:
            return False
        sample = data[:8192]
        return b"\x00" in sample

    @staticmethod
    def _detect_language(filename: str) -> str:
        lower = filename.lower()
        if lower in EXTENSION_LANGUAGE_MAP:
            return EXTENSION_LANGUAGE_MAP[lower]
        ext = Path(lower).suffix
        return EXTENSION_LANGUAGE_MAP.get(ext, "plaintext")

