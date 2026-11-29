"""Pydantic request and response models for Phase 1 REST & WebSocket APIs."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class ErrorDetail(BaseModel):
    code: str
    message: str
    details: dict[str, Any] = Field(default_factory=dict)


class ErrorResponse(BaseModel):
    error: ErrorDetail


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    app_name: str
    version: str
    phase: int = 1
    timestamp: datetime
    sqlite_ok: bool
    git_available: bool
    agent_system_connected: bool = False


class OpenProjectRequest(BaseModel):
    path: str = Field(..., min_length=1, description="Absolute local directory path")


class ProjectMetadata(BaseModel):
    id: int
    name: str
    root_path: str
    is_git_repo: bool
    git_branch: str | None = None
    last_opened_at: datetime
    created_at: datetime


class RecentProjectsResponse(BaseModel):
    active_project: ProjectMetadata | None = None
    recent_projects: list[ProjectMetadata] = Field(default_factory=list)


class DirectoryEntry(BaseModel):
    name: str
    path: str


class BrowseDirectoriesResponse(BaseModel):
    current_path: str
    parent_path: str | None = None
    directories: list[DirectoryEntry] = Field(default_factory=list)
    roots: list[str] = Field(default_factory=list)


class FileTreeNode(BaseModel):
    name: str
    path: str  # project-relative POSIX path
    node_type: Literal["file", "directory"]
    size_bytes: int | None = None
    extension: str | None = None
    children: list["FileTreeNode"] | None = None


class ProjectTreeResponse(BaseModel):
    project_root: str
    project_name: str
    total_entries: int
    truncated: bool = False
    tree: list[FileTreeNode] = Field(default_factory=list)


class FileReadResponse(BaseModel):
    path: str
    name: str
    content: str
    language: str
    encoding: str = "utf-8"
    size_bytes: int
    line_count: int
    modified_at: datetime


class FileSaveRequest(BaseModel):
    path: str = Field(..., min_length=1)
    content: str


class FileSaveResponse(BaseModel):
    path: str
    size_bytes: int
    line_count: int
    modified_at: datetime
    saved: bool = True


class GitFileChange(BaseModel):
    path: str
    index_status: str
    worktree_status: str
    status_label: Literal["modified", "added", "deleted", "renamed", "untracked", "conflicted"]
    staged: bool
    unstaged: bool


class GitStatusCounts(BaseModel):
    staged: int = 0
    modified: int = 0
    untracked: int = 0
    deleted: int = 0
    renamed: int = 0
    conflicted: int = 0


class GitStatusResponse(BaseModel):
    git_available: bool
    is_git_repo: bool
    branch: str | None = None
    detached_head: bool = False
    is_dirty: bool = False
    counts: GitStatusCounts = Field(default_factory=GitStatusCounts)
    files: list[GitFileChange] = Field(default_factory=list)
    message: str | None = None


class GitDiffResponse(BaseModel):
    path: str
    staged: bool = False
    has_diff: bool
    diff: str
    message: str | None = None


class TerminalExecuteRequest(BaseModel):
    command: str = Field(..., min_length=1, max_length=500)


class TerminalExecuteResponse(BaseModel):
    command: str
    cwd: str
    exit_code: int
    stdout: str
    stderr: str
    duration_ms: int


class AgentStagePlaceholder(BaseModel):
    id: str
    name: str
    phase: int
    description: str
    status: Literal[
        "idle",
        "scanning",
        "analyzing",
        "completed",
        "failed",
        "not_connected",
    ] = "not_connected"
    progress_percent: int | None = None
    status_message: str | None = None
    stats: dict[str, Any] = Field(default_factory=dict)


class AgentSystemStatusResponse(BaseModel):
    phase: int = 2
    connected: bool = False
    message: str
    stages: list[AgentStagePlaceholder]

