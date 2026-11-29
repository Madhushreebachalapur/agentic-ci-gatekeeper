"""Strict path validation and symlink-escape protection scoped to project root."""

import ntpath
import os
import posixpath
from pathlib import Path

from app.utils.exceptions import (
    InvalidProjectPathError,
    PathTraversalError,
    PermissionDeniedError,
)


def validate_project_root(path_str: str) -> Path:
    """Validate and canonicalize a local directory path for use as a project root."""
    if not path_str or not path_str.strip():
        raise InvalidProjectPathError("Project path cannot be empty.")
    if "\x00" in path_str:
        raise InvalidProjectPathError("Project path contains invalid null bytes.")

    try:
        expanded = os.path.expanduser(path_str.strip())
        resolved = Path(os.path.realpath(expanded))
    except OSError as exc:
        raise InvalidProjectPathError(f"Invalid project path: {exc}") from exc

    if not resolved.exists():
        raise InvalidProjectPathError(f"Directory does not exist: {resolved}")
    if not resolved.is_dir():
        raise InvalidProjectPathError(f"Path is not a directory: {resolved}")

    try:
        with os.scandir(resolved) as it:
            next(it, None)
    except PermissionError as exc:
        raise PermissionDeniedError(f"Permission denied accessing directory: {resolved}") from exc
    except OSError as exc:
        raise InvalidProjectPathError(f"Unable to read directory: {exc}") from exc

    return resolved


def _is_within_root(candidate: Path, real_root: Path) -> bool:
    """Return True if candidate is inside or equal to real_root (OS-aware)."""
    try:
        candidate.relative_to(real_root)
        return True
    except ValueError:
        return False


def normalize_relative_path(relative_path: str) -> str:
    """Validate a project-relative path string and normalize separators to '/'."""
    if not relative_path or not relative_path.strip():
        raise PathTraversalError("Relative file path cannot be empty.")
    if "\x00" in relative_path:
        raise PathTraversalError("File path contains invalid null bytes.")

    cleaned = relative_path.strip().replace("\\", "/")

    # Reject absolute paths (POSIX, Windows drive letters, UNC paths)
    if (
        cleaned.startswith("/")
        or posixpath.isabs(cleaned)
        or ntpath.isabs(relative_path.strip())
        or (len(cleaned) >= 2 and cleaned[1] == ":")
    ):
        raise PathTraversalError(
            "Absolute paths are not permitted; provide a project-relative path."
        )

    parts = [part for part in cleaned.split("/") if part not in ("", ".")]
    if not parts:
        raise PathTraversalError("Path must reference a file inside the project root.")

    if any(part == ".." for part in parts):
        raise PathTraversalError("Parent directory traversal ('..') is forbidden.")

    return "/".join(parts)


def resolve_safe_path(
    project_root: Path,
    relative_path: str,
    *,
    allow_root: bool = False,
) -> Path:
    """Resolve relative_path safely inside project_root, blocking traversal/symlinks."""
    real_root = Path(os.path.realpath(project_root))
    if relative_path in ("", ".") and allow_root:
        return real_root

    normalized = normalize_relative_path(relative_path)
    parts = normalized.split("/")

    # Check every existing intermediate path component to prevent symlink escapes
    current = real_root
    for part in parts:
        current = current / part
        if current.is_symlink():
            symlink_target = Path(os.path.realpath(current))
            if not _is_within_root(symlink_target, real_root):
                raise PathTraversalError(
                    f"Symlink escape blocked: '{normalized}' points outside the project root."
                )

    resolved = Path(os.path.realpath(os.path.join(real_root, *parts)))
    if not _is_within_root(resolved, real_root):
        raise PathTraversalError(f"Path '{normalized}' escapes the active project root.")

    if not allow_root and resolved == real_root:
        raise PathTraversalError("Path must refer to a file inside the project root.")

    return resolved
