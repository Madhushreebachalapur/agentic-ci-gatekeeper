"""Relevance-ranked context retrieval engine with explicit 'why_included' explanations."""

from app.config.settings import Settings
from app.context_engine.python_ast_analyzer import PythonAstAnalyzer
from app.context_engine.relationship_analyzer import RelationshipAnalyzer
from app.context_engine.scanner import ScanArtifact
from app.models.context_schemas import (
    AnalysisScope,
    ContextItem,
    ContextRetrieveResponse,
    LineRange,
    RelationshipReport,
    SymbolInfo,
)


class ContextRetrievalService:
    """Selects relevant target source, callers, dependencies, imports, and tests."""

    def __init__(
        self,
        settings: Settings,
        relationship_analyzer: RelationshipAnalyzer,
    ) -> None:
        self.settings = settings
        self.relationship_analyzer = relationship_analyzer
        self.python_analyzer = PythonAstAnalyzer()

    def retrieve(
        self,
        *,
        artifact: ScanArtifact,
        scope: AnalysisScope,
        target_file: str | None = None,
        target_symbol: str | None = None,
        scope_files: list[str] | None = None,
        unsaved_contents: dict[str, str] | None = None,
    ) -> tuple[ContextRetrieveResponse, RelationshipReport | None, SymbolInfo | None]:
        unsaved_map = unsaved_contents or {}
        effective_sources = dict(artifact.sources)
        effective_structures = dict(artifact.structures)

        # Reflect any unsaved IDE edits in Python structure & source on the fly
        for fpath, raw_content in unsaved_map.items():
            effective_sources[fpath] = raw_content
            if fpath.endswith(".py"):
                effective_structures[fpath] = self.python_analyzer.analyze(
                    fpath, raw_content, "python"
                )

        working_artifact = ScanArtifact(
            summary=artifact.summary,
            structures=effective_structures,
            sources=effective_sources,
        )

        candidates: list[ContextItem] = []
        limitations = list(artifact.summary.limitations)
        primary_rel: RelationshipReport | None = None
        resolved_symbol: SymbolInfo | None = None

        chosen_files: list[str] = []
        if target_file:
            chosen_files = [target_file]
        elif scope_files:
            chosen_files = list(scope_files[:5])

        if not chosen_files:
            return (
                ContextRetrieveResponse(
                    target_file=target_file,
                    target_symbol=target_symbol,
                    scope=scope,
                    items=[],
                    total_chars=0,
                    truncated=False,
                    limitations=limitations
                    + ["No target file or changed files match the selected scope."],
                ),
                None,
                None,
            )

        primary_file = chosen_files[0]
        primary_struct = working_artifact.structures.get(primary_file)
        primary_source = working_artifact.sources.get(primary_file)

        if primary_file and primary_struct:
            primary_rel = self.relationship_analyzer.get_relationships(
                working_artifact,
                file_path=primary_file,
                symbol_name=target_symbol,
            )
            if target_symbol:
                resolved_symbol = self.relationship_analyzer._find_symbol(
                    primary_struct, target_symbol
                )

        # 1. Target symbol or file source
        if primary_source is not None:
            if resolved_symbol is not None:
                snippet = self._slice_lines(
                    primary_source,
                    resolved_symbol.start_line,
                    resolved_symbol.end_line,
                )
                candidates.append(
                    ContextItem(
                        id=f"target:{resolved_symbol.id}",
                        file_path=primary_file,
                        context_type="target_symbol",
                        symbol_name=resolved_symbol.qualified_name,
                        line_range=LineRange(
                            start_line=resolved_symbol.start_line,
                            end_line=resolved_symbol.end_line,
                        ),
                        why_included=(
                            f"Selected target symbol '{resolved_symbol.qualified_name}' "
                            f"({resolved_symbol.kind})."
                        ),
                        relationship="target",
                        relevance_score=1.0,
                        content=snippet,
                    )
                )
                # Surrounding imports header for context
                if primary_struct and primary_struct.imports:
                    max_imp_line = max(imp.line for imp in primary_struct.imports)
                    imp_block = self._slice_lines(primary_source, 1, max_imp_line)
                    candidates.append(
                        ContextItem(
                            id=f"imports:{primary_file}",
                            file_path=primary_file,
                            context_type="import",
                            symbol_name=None,
                            line_range=LineRange(start_line=1, end_line=max_imp_line),
                            why_included=(
                                f"Module imports for '{primary_file}' to resolve symbol bindings."
                            ),
                            relationship="imports_of_target_file",
                            relevance_score=0.92,
                            content=imp_block,
                        )
                    )
            else:
                lines = primary_source.splitlines()
                end_ln = min(len(lines), 180) if lines else 1
                candidates.append(
                    ContextItem(
                        id=f"target:{primary_file}",
                        file_path=primary_file,
                        context_type="target_source",
                        symbol_name=None,
                        line_range=LineRange(start_line=1, end_line=max(1, end_ln)),
                        why_included=f"Primary target file in '{scope}' scope.",
                        relationship="target",
                        relevance_score=1.0,
                        content=self._slice_lines(primary_source, 1, max(1, end_ln)),
                    )
                )

        # 2. Additional scope files if multi-file scope
        for extra_file in chosen_files[1:]:
            extra_src = working_artifact.sources.get(extra_file)
            if extra_src is None:
                continue
            lines = extra_src.splitlines()
            end_ln = min(len(lines), 100) if lines else 1
            candidates.append(
                ContextItem(
                    id=f"scope:{extra_file}",
                    file_path=extra_file,
                    context_type="surrounding_code",
                    symbol_name=None,
                    line_range=LineRange(start_line=1, end_line=max(1, end_ln)),
                    why_included=f"Included in active '{scope}' scope.",
                    relationship="in_analysis_scope",
                    relevance_score=0.80,
                    content=self._slice_lines(extra_src, 1, max(1, end_ln)),
                )
            )

        # 3. Callers, Dependencies, Related Class/Methods, and Related Tests
        if primary_rel is not None:
            for caller in primary_rel.callers:
                src = working_artifact.sources.get(caller.file_path, "")
                caller_sym = self._lookup_symbol(
                    working_artifact, caller.file_path, caller.qualified_name
                )
                s_line = caller_sym.start_line if caller_sym else (caller.line or 1)
                e_line = caller_sym.end_line if caller_sym else (caller.line or 1)
                candidates.append(
                    ContextItem(
                        id=f"caller:{caller.symbol_id}",
                        file_path=caller.file_path,
                        context_type="caller",
                        symbol_name=caller.qualified_name,
                        line_range=LineRange(start_line=s_line, end_line=e_line),
                        why_included=caller.reason,
                        relationship="calls_target",
                        relevance_score=0.95,
                        content=self._slice_lines(src, s_line, e_line),
                    )
                )

            for dep in primary_rel.dependencies:
                src = working_artifact.sources.get(dep.file_path, "")
                dep_sym = self._lookup_symbol(working_artifact, dep.file_path, dep.qualified_name)
                s_line = dep_sym.start_line if dep_sym else (dep.line or 1)
                e_line = dep_sym.end_line if dep_sym else (dep.line or 1)
                candidates.append(
                    ContextItem(
                        id=f"dep:{dep.symbol_id}",
                        file_path=dep.file_path,
                        context_type="dependency",
                        symbol_name=dep.qualified_name,
                        line_range=LineRange(start_line=s_line, end_line=e_line),
                        why_included=f"Target calls '{dep.qualified_name}' ({dep.reason}).",
                        relationship="called_by_target",
                        relevance_score=0.90,
                        content=self._slice_lines(src, s_line, e_line),
                    )
                )

            for rel_test in primary_rel.related_tests:
                src = working_artifact.sources.get(rel_test.file_path, "")
                if rel_test.test_symbol:
                    tsym = self._lookup_symbol(
                        working_artifact, rel_test.file_path, rel_test.test_symbol
                    )
                    s_line = tsym.start_line if tsym else (rel_test.line or 1)
                    e_line = tsym.end_line if tsym else (rel_test.line or 1)
                else:
                    lines = src.splitlines()
                    s_line = 1
                    e_line = min(len(lines), 80) if lines else 1
                candidates.append(
                    ContextItem(
                        id=f"test:{rel_test.file_path}::{rel_test.test_symbol or 'module'}",
                        file_path=rel_test.file_path,
                        context_type="related_test",
                        symbol_name=rel_test.test_symbol,
                        line_range=LineRange(start_line=s_line, end_line=e_line),
                        why_included=rel_test.reason,
                        relationship="tests_target",
                        relevance_score=0.93,
                        content=self._slice_lines(src, s_line, e_line),
                    )
                )

            for member in primary_rel.related_classes_or_methods[:5]:
                src = working_artifact.sources.get(member.file_path, "")
                msym = self._lookup_symbol(
                    working_artifact, member.file_path, member.qualified_name
                )
                s_line = msym.start_line if msym else (member.line or 1)
                e_line = msym.end_line if msym else (member.line or 1)
                candidates.append(
                    ContextItem(
                        id=f"member:{member.symbol_id}",
                        file_path=member.file_path,
                        context_type="related_class_or_method",
                        symbol_name=member.qualified_name,
                        line_range=LineRange(start_line=s_line, end_line=e_line),
                        why_included=member.reason,
                        relationship="same_class_member",
                        relevance_score=0.72,
                        content=self._slice_lines(src, s_line, e_line),
                    )
                )

            if primary_rel.unresolved_references:
                limitations.append(
                    f"{len(primary_rel.unresolved_references)} call expression(s) could not be "
                    "statically resolved (listed in unresolved_references)."
                )

        # Deduplicate and rank by relevance_score descending, enforcing item & char caps
        deduped: list[ContextItem] = []
        seen_ids: set[str] = set()
        for item in sorted(candidates, key=lambda c: c.relevance_score, reverse=True):
            if item.id in seen_ids:
                continue
            seen_ids.add(item.id)
            deduped.append(item)

        selected: list[ContextItem] = []
        total_chars = 0
        truncated = False
        for item in deduped:
            if len(selected) >= self.settings.context_pack_max_items:
                truncated = True
                break
            item_chars = len(item.content)
            if total_chars + item_chars > self.settings.context_pack_max_chars and selected:
                truncated = True
                continue
            selected.append(item)
            total_chars += item_chars

        return (
            ContextRetrieveResponse(
                target_file=primary_file,
                target_symbol=resolved_symbol.qualified_name if resolved_symbol else target_symbol,
                scope=scope,
                items=selected,
                total_chars=total_chars,
                truncated=truncated,
                limitations=limitations,
            ),
            primary_rel,
            resolved_symbol,
        )

    @staticmethod
    def _slice_lines(source: str, start_line: int, end_line: int) -> str:
        if not source:
            return ""
        lines = source.splitlines()
        start_idx = max(0, start_line - 1)
        end_idx = min(len(lines), max(start_line, end_line))
        return "\n".join(lines[start_idx:end_idx])

    @staticmethod
    def _lookup_symbol(
        artifact: ScanArtifact, file_path: str, qualified_name: str
    ) -> SymbolInfo | None:
        struct = artifact.structures.get(file_path)
        if not struct:
            return None
        for sym in struct.symbols:
            if sym.qualified_name == qualified_name:
                return sym
        return None
