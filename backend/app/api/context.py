"""Phase 2 endpoints for Change Detection, Repo Scanning, AST Structure, and Context Packs."""

from fastapi import APIRouter, Depends, Query

from app.api.dependencies import ServiceContainer, get_container
from app.models.context_schemas import (
    AnalysisScope,
    ChangeDetectionRequest,
    ChangeDetectionResponse,
    ContextPack,
    ContextPackRequest,
    ContextRetrieveResponse,
    FileStructureResponse,
    RelationshipReport,
    RepoScanSummary,
    ScanJobStatus,
    ScanTriggerRequest,
    SymbolDetailResponse,
    SymbolInfo,
)
from app.utils.exceptions import FileNotFoundDomainError
from app.utils.path_security import normalize_relative_path, resolve_safe_path

router = APIRouter(prefix="/context", tags=["context"])


@router.post("/scan", response_model=ScanJobStatus)
async def trigger_repository_scan(
    payload: ScanTriggerRequest | None = None,
    sync: bool = Query(default=False),
    container: ServiceContainer = Depends(get_container),
) -> ScanJobStatus:
    project_root = container.project_service.get_active_project_root()
    force = payload.force if payload else False
    if sync:
        if force:
            container.context_coordinator._artifacts.pop(
                container.context_coordinator._key(project_root), None
            )
        container.context_coordinator.ensure_scanned_sync(project_root)
        return container.context_coordinator.get_status(project_root)
    return await container.context_coordinator.start_background_scan(
        project_root, force=force
    )


@router.get("/scan/status", response_model=ScanJobStatus)
def get_scan_status(
    container: ServiceContainer = Depends(get_container),
) -> ScanJobStatus:
    project_root = container.project_service.get_active_project_root()
    return container.context_coordinator.get_status(project_root)


@router.get("/summary", response_model=RepoScanSummary)
def get_repository_summary(
    container: ServiceContainer = Depends(get_container),
) -> RepoScanSummary:
    project_root = container.project_service.get_active_project_root()
    artifact = container.context_coordinator.ensure_scanned_sync(project_root)
    return artifact.summary


@router.get("/changes", response_model=ChangeDetectionResponse)
def get_changes(
    scope: AnalysisScope = Query(default="modified_files"),
    current_file: str | None = Query(default=None),
    container: ServiceContainer = Depends(get_container),
) -> ChangeDetectionResponse:
    project_root = container.project_service.get_active_project_root()
    artifact = container.context_coordinator.get_cached_artifact(project_root)
    if scope == "entire_project" and artifact is None:
        artifact = container.context_coordinator.ensure_scanned_sync(project_root)
    return container.change_detection_service.detect_changes(
        project_root=project_root,
        scope=scope,
        current_file=current_file,
        unsaved_paths=[],
        scan_artifact=artifact,
    )


@router.post("/changes", response_model=ChangeDetectionResponse)
def detect_changes_with_ide_state(
    payload: ChangeDetectionRequest,
    container: ServiceContainer = Depends(get_container),
) -> ChangeDetectionResponse:
    project_root = container.project_service.get_active_project_root()
    artifact = container.context_coordinator.get_cached_artifact(project_root)
    if payload.scope == "entire_project" and artifact is None:
        artifact = container.context_coordinator.ensure_scanned_sync(project_root)
    return container.change_detection_service.detect_changes(
        project_root=project_root,
        scope=payload.scope,
        current_file=payload.current_file,
        unsaved_paths=payload.unsaved_paths,
        scan_artifact=artifact,
    )


@router.get("/structure", response_model=FileStructureResponse)
def get_file_structure(
    path: str = Query(..., min_length=1),
    container: ServiceContainer = Depends(get_container),
) -> FileStructureResponse:
    project_root = container.project_service.get_active_project_root()
    resolve_safe_path(project_root, path, allow_root=False)
    clean_rel = normalize_relative_path(path)

    artifact = container.context_coordinator.ensure_scanned_sync(project_root)
    if clean_rel in artifact.structures:
        return artifact.structures[clean_rel]

    # Fallback: read safely via FileService (enforces binary/size/encoding limits)
    file_resp = container.file_service.read_file(project_root, clean_rel)
    if file_resp.language == "python":
        return container.scanner_service.python_analyzer.analyze(
            clean_rel, file_resp.content, "python"
        )
    return container.scanner_service.unsupported_analyzer.analyze(
        clean_rel, file_resp.content, file_resp.language
    )


@router.get("/symbols", response_model=list[SymbolInfo])
def list_symbols(
    path: str | None = Query(default=None),
    container: ServiceContainer = Depends(get_container),
) -> list[SymbolInfo]:
    project_root = container.project_service.get_active_project_root()
    artifact = container.context_coordinator.ensure_scanned_sync(project_root)
    if path:
        resolve_safe_path(project_root, path, allow_root=False)
        clean_rel = normalize_relative_path(path)
        struct = artifact.structures.get(clean_rel)
        if not struct:
            if clean_rel not in artifact.sources:
                file_resp = container.file_service.read_file(project_root, clean_rel)
                if file_resp.language == "python":
                    struct = container.scanner_service.python_analyzer.analyze(
                        clean_rel, file_resp.content, "python"
                    )
                else:
                    return []
            else:
                return []
        return struct.symbols

    all_symbols: list[SymbolInfo] = []
    for fpath in sorted(artifact.structures.keys()):
        all_symbols.extend(artifact.structures[fpath].symbols)
    return all_symbols


@router.get("/symbol-detail", response_model=SymbolDetailResponse)
def get_symbol_detail(
    path: str = Query(..., min_length=1),
    symbol: str = Query(..., min_length=1),
    container: ServiceContainer = Depends(get_container),
) -> SymbolDetailResponse:
    project_root = container.project_service.get_active_project_root()
    resolve_safe_path(project_root, path, allow_root=False)
    clean_rel = normalize_relative_path(path)

    artifact = container.context_coordinator.ensure_scanned_sync(project_root)
    struct = artifact.structures.get(clean_rel)
    if not struct:
        raise FileNotFoundDomainError(clean_rel)

    sym = container.relationship_analyzer._find_symbol(struct, symbol)
    if not sym:
        raise FileNotFoundDomainError(f"{clean_rel}::{symbol}")

    src = artifact.sources.get(clean_rel, "")
    snippet = container.context_retrieval_service._slice_lines(
        src, sym.start_line, sym.end_line
    )
    rel = container.relationship_analyzer.get_relationships(
        artifact, file_path=clean_rel, symbol_name=sym.qualified_name
    )
    return SymbolDetailResponse(symbol=sym, source_snippet=snippet, relationships=rel)


@router.get("/relationships", response_model=RelationshipReport)
def get_relationships(
    path: str = Query(..., min_length=1),
    symbol: str | None = Query(default=None),
    container: ServiceContainer = Depends(get_container),
) -> RelationshipReport:
    project_root = container.project_service.get_active_project_root()
    resolve_safe_path(project_root, path, allow_root=False)
    clean_rel = normalize_relative_path(path)
    artifact = container.context_coordinator.ensure_scanned_sync(project_root)
    return container.relationship_analyzer.get_relationships(
        artifact, file_path=clean_rel, symbol_name=symbol
    )


@router.post("/retrieve", response_model=ContextRetrieveResponse)
def retrieve_context(
    payload: ContextPackRequest,
    container: ServiceContainer = Depends(get_container),
) -> ContextRetrieveResponse:
    project_root = container.project_service.get_active_project_root()
    clean_target: str | None = None
    if payload.target_file:
        resolve_safe_path(project_root, payload.target_file, allow_root=False)
        clean_target = normalize_relative_path(payload.target_file)

    artifact = container.context_coordinator.ensure_scanned_sync(project_root)
    changes = container.change_detection_service.detect_changes(
        project_root=project_root,
        scope=payload.scope,
        current_file=clean_target,
        unsaved_paths=payload.unsaved_paths,
        scan_artifact=artifact,
    )
    resp, _, _ = container.context_retrieval_service.retrieve(
        artifact=artifact,
        scope=payload.scope,
        target_file=clean_target,
        target_symbol=payload.target_symbol,
        scope_files=changes.scope_files,
        unsaved_contents=payload.unsaved_contents,
    )
    return resp


@router.post("/pack", response_model=ContextPack)
def build_context_pack(
    payload: ContextPackRequest,
    container: ServiceContainer = Depends(get_container),
) -> ContextPack:
    project_root = container.project_service.get_active_project_root()
    artifact = container.context_coordinator.ensure_scanned_sync(project_root)
    return container.context_pack_builder.build_context_pack(
        project_root=project_root,
        artifact=artifact,
        scope=payload.scope,
        target_file=payload.target_file,
        target_symbol=payload.target_symbol,
        unsaved_paths=payload.unsaved_paths,
        unsaved_contents=payload.unsaved_contents,
    )
