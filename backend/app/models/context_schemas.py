"""Versioned Pydantic schemas for Phase 2 Change Detection and Repository Context Engine."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

AnalysisScope = Literal[
    "current_file",
    "modified_files",
    "staged_files",
    "entire_project",
]

SymbolKind = Literal["function", "async_function", "class", "method", "nested_function"]

ContextItemType = Literal[
    "target_source",
    "target_symbol",
    "import",
    "caller",
    "dependency",
    "referenced_definition",
    "related_class_or_method",
    "related_test",
    "project_metadata",
    "surrounding_code",
]


class LineRange(BaseModel):
    start_line: int
    end_line: int


class ChangedFileDetail(BaseModel):
    path: str
    git_status: str | None = None
    staged: bool = False
    unstaged: bool = False
    untracked: bool = False
    deleted: bool = False
    renamed: bool = False
    unsaved_in_ide: bool = False
    changed_lines: list[LineRange] = Field(default_factory=list)


class ChangeDetectionRequest(BaseModel):
    scope: AnalysisScope = "modified_files"
    current_file: str | None = None
    unsaved_paths: list[str] = Field(default_factory=list)


class ChangeDetectionResponse(BaseModel):
    git_available: bool
    is_git_repo: bool
    branch: str | None = None
    non_git_limitations: list[str] = Field(default_factory=list)
    modified_files: list[ChangedFileDetail] = Field(default_factory=list)
    staged_files: list[ChangedFileDetail] = Field(default_factory=list)
    unstaged_files: list[ChangedFileDetail] = Field(default_factory=list)
    untracked_files: list[ChangedFileDetail] = Field(default_factory=list)
    deleted_files: list[ChangedFileDetail] = Field(default_factory=list)
    renamed_files: list[ChangedFileDetail] = Field(default_factory=list)
    unsaved_ide_files: list[ChangedFileDetail] = Field(default_factory=list)
    all_changed_files: list[ChangedFileDetail] = Field(default_factory=list)
    scope: AnalysisScope
    scope_files: list[str] = Field(default_factory=list)
    scope_empty_reason: str | None = None


class ScannedFileInfo(BaseModel):
    path: str
    extension: str | None = None
    language: str
    size_bytes: int
    category: Literal["source", "test", "config", "manifest", "docs", "other"]


class ProjectMetadataSummary(BaseModel):
    python_version_hint: str | None = None
    frameworks: list[str] = Field(default_factory=list)
    package_managers: list[str] = Field(default_factory=list)
    manifests: list[str] = Field(default_factory=list)
    config_files: list[str] = Field(default_factory=list)
    test_directories: list[str] = Field(default_factory=list)
    test_files: list[str] = Field(default_factory=list)
    dependencies: list[str] = Field(default_factory=list)


class SyntaxIssue(BaseModel):
    path: str
    line: int | None = None
    offset: int | None = None
    message: str


class UnsupportedLanguageSummary(BaseModel):
    language: str
    file_count: int
    sample_files: list[str] = Field(default_factory=list)
    note: str


class RepoScanSummary(BaseModel):
    project_root: str
    project_name: str
    scanned_at: datetime
    total_files_discovered: int
    analyzed_source_files: int
    skipped_binary_count: int = 0
    skipped_oversized_count: int = 0
    excluded_sensitive_count: int = 0
    excluded_sensitive_files: list[str] = Field(default_factory=list)
    ignored_directories_hit: list[str] = Field(default_factory=list)
    gitignore_loaded: bool = False
    truncated: bool = False
    language_counts: dict[str, int] = Field(default_factory=dict)
    directory_count: int = 0
    files: list[ScannedFileInfo] = Field(default_factory=list)
    metadata: ProjectMetadataSummary
    total_functions: int = 0
    total_classes: int = 0
    total_imports: int = 0
    syntax_errors: list[SyntaxIssue] = Field(default_factory=list)
    unsupported_languages: list[UnsupportedLanguageSummary] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)


class ParameterInfo(BaseModel):
    name: str
    annotation: str | None = None
    has_default: bool = False
    kind: str = "positional_or_keyword"


class ImportInfo(BaseModel):
    module: str
    names: list[str] = Field(default_factory=list)
    alias: str | None = None
    is_from: bool = False
    level: int = 0
    line: int
    resolved_file: str | None = None


class CallSiteInfo(BaseModel):
    callee_name: str
    raw_expression: str
    line: int
    caller_symbol: str | None = None


class SymbolInfo(BaseModel):
    id: str  # "<file_path>::<qualified_name>"
    name: str
    qualified_name: str
    kind: SymbolKind
    file_path: str
    parent_symbol: str | None = None
    parameters: list[ParameterInfo] = Field(default_factory=list)
    return_annotation: str | None = None
    docstring: str | None = None
    start_line: int
    end_line: int
    decorators: list[str] = Field(default_factory=list)
    calls: list[CallSiteInfo] = Field(default_factory=list)


class GlobalDefinition(BaseModel):
    name: str
    line: int
    kind: Literal["variable", "annotated_variable", "type_alias"] = "variable"


class FileStructureResponse(BaseModel):
    path: str
    language: str
    supported: bool
    support_message: str | None = None
    imports: list[ImportInfo] = Field(default_factory=list)
    symbols: list[SymbolInfo] = Field(default_factory=list)
    globals: list[GlobalDefinition] = Field(default_factory=list)
    syntax_error: SyntaxIssue | None = None


class SymbolReference(BaseModel):
    symbol_id: str
    name: str
    qualified_name: str
    file_path: str
    kind: SymbolKind | Literal["module"]
    line: int | None = None
    confidence: Literal["resolved", "heuristic"] = "resolved"
    reason: str


class UnresolvedReference(BaseModel):
    source_file: str
    source_symbol: str | None = None
    expression: str
    line: int
    reason: str


class RelatedTestInfo(BaseModel):
    file_path: str
    test_symbol: str | None = None
    line: int | None = None
    reason: str


class RelationshipReport(BaseModel):
    file_path: str
    symbol_id: str | None = None
    symbol_name: str | None = None
    imports: list[ImportInfo] = Field(default_factory=list)
    imported_by: list[str] = Field(default_factory=list)
    callers: list[SymbolReference] = Field(default_factory=list)
    dependencies: list[SymbolReference] = Field(default_factory=list)
    related_classes_or_methods: list[SymbolReference] = Field(default_factory=list)
    related_tests: list[RelatedTestInfo] = Field(default_factory=list)
    unresolved_references: list[UnresolvedReference] = Field(default_factory=list)


class SymbolDetailResponse(BaseModel):
    symbol: SymbolInfo
    source_snippet: str
    relationships: RelationshipReport


class ContextItem(BaseModel):
    id: str
    file_path: str
    context_type: ContextItemType
    symbol_name: str | None = None
    line_range: LineRange
    why_included: str
    relationship: str
    relevance_score: float
    content: str


class ContextPackRequest(BaseModel):
    scope: AnalysisScope = "current_file"
    target_file: str | None = None
    target_symbol: str | None = None
    unsaved_paths: list[str] = Field(default_factory=list)
    unsaved_contents: dict[str, str] = Field(default_factory=dict)


class ContextRetrieveResponse(BaseModel):
    target_file: str | None = None
    target_symbol: str | None = None
    scope: AnalysisScope
    items: list[ContextItem] = Field(default_factory=list)
    total_chars: int = 0
    truncated: bool = False
    limitations: list[str] = Field(default_factory=list)


class ContextTarget(BaseModel):
    scope: AnalysisScope
    file_path: str | None = None
    symbol_id: str | None = None
    symbol_name: str | None = None
    source: str | None = None
    line_range: LineRange | None = None
    included_files: list[str] = Field(default_factory=list)


class ContextChangeInfo(BaseModel):
    git_available: bool
    is_git_repo: bool
    branch: str | None = None
    status_label: str | None = None
    staged: bool = False
    unstaged: bool = False
    unsaved_in_ide: bool = False
    changed_lines: list[LineRange] = Field(default_factory=list)
    git_diff: str = ""
    note: str | None = None


class ContextTruncationInfo(BaseModel):
    max_items: int
    returned_items: int
    max_chars: int
    total_chars: int
    truncated: bool = False
    dropped_reasons: list[str] = Field(default_factory=list)


class ContextPack(BaseModel):
    schema_version: str = "2.0.0"
    generated_at: datetime
    target: ContextTarget
    related_context: list[ContextItem] = Field(default_factory=list)
    project_info: ProjectMetadataSummary
    change_info: ContextChangeInfo
    limitations: list[str] = Field(default_factory=list)
    unresolved_references: list[UnresolvedReference] = Field(default_factory=list)
    truncation: ContextTruncationInfo


class ScanTriggerRequest(BaseModel):
    force: bool = False


class ScanJobStatus(BaseModel):
    job_id: str | None = None
    project_root: str | None = None
    state: Literal["idle", "scanning", "analyzing", "completed", "failed"] = "idle"
    progress_percent: int = 0
    current_step: str = "Idle"
    deduplicated: bool = False
    started_at: datetime | None = None
    completed_at: datetime | None = None
    error: str | None = None
    summary_stats: dict[str, Any] = Field(default_factory=dict)
