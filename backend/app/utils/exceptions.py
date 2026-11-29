"""Centralized domain exceptions mapped to consistent HTTP error responses."""

from typing import Any


class AppError(Exception):
    """Base domain error with structured API error metadata."""

    def __init__(
        self,
        code: str,
        message: str,
        status_code: int = 400,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.details = details or {}


class ProjectNotOpenError(AppError):
    def __init__(self, message: str = "No project is currently open.") -> None:
        super().__init__(code="PROJECT_NOT_OPEN", message=message, status_code=409)


class InvalidProjectPathError(AppError):
    def __init__(self, message: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(
            code="INVALID_PROJECT_PATH",
            message=message,
            status_code=400,
            details=details,
        )


class PathTraversalError(AppError):
    def __init__(
        self, message: str = "Access outside the active project root is forbidden."
    ) -> None:
        super().__init__(code="PATH_TRAVERSAL_BLOCKED", message=message, status_code=403)


class FileNotFoundDomainError(AppError):
    def __init__(self, path: str) -> None:
        super().__init__(
            code="FILE_NOT_FOUND",
            message=f"File not found: {path}",
            status_code=404,
            details={"path": path},
        )


class UnsupportedFileError(AppError):
    def __init__(self, message: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(
            code="UNSUPPORTED_FILE",
            message=message,
            status_code=415,
            details=details,
        )


class BinaryFileError(AppError):
    def __init__(self, path: str) -> None:
        super().__init__(
            code="BINARY_FILE_UNSUPPORTED",
            message=f"Binary files cannot be opened in the text editor: {path}",
            status_code=415,
            details={"path": path},
        )


class FileTooLargeError(AppError):
    def __init__(self, path: str, size_bytes: int, max_bytes: int) -> None:
        super().__init__(
            code="FILE_TOO_LARGE",
            message=(
                f"File '{path}' is {size_bytes:,} bytes, exceeding the "
                f"{max_bytes:,}-byte editor limit."
            ),
            status_code=413,
            details={"path": path, "size_bytes": size_bytes, "max_bytes": max_bytes},
        )


class PermissionDeniedError(AppError):
    def __init__(self, message: str) -> None:
        super().__init__(code="PERMISSION_DENIED", message=message, status_code=403)


class GitIntegrationError(AppError):
    def __init__(self, message: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(
            code="GIT_ERROR",
            message=message,
            status_code=400,
            details=details,
        )


class TerminalCommandRejectedError(AppError):
    def __init__(self, message: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(
            code="TERMINAL_COMMAND_REJECTED",
            message=message,
            status_code=403,
            details=details,
        )
