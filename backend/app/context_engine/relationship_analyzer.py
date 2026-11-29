"""Cross-file Python import, call graph, test discovery, and unresolved-reference analyzer."""

import builtins
from dataclasses import dataclass

from app.context_engine.scanner import ScanArtifact
from app.models.context_schemas import (
    FileStructureResponse,
    ImportInfo,
    RelatedTestInfo,
    RelationshipReport,
    SymbolInfo,
    SymbolReference,
    UnresolvedReference,
)

PYTHON_BUILTINS = frozenset(dir(builtins))


@dataclass
class _ResolvedCallResult:
    target: SymbolInfo | None = None
    confidence: str = "resolved"
    reason: str = ""
    unresolved_reason: str | None = None


class RelationshipAnalyzer:
    """Computes intra-repository Python imports, call edges, callers, tests, and gaps."""

    def analyze_artifact(self, artifact: ScanArtifact) -> dict[str, FileStructureResponse]:
        """Populate `resolved_file` on imports across all scanned Python structures."""
        module_map = self._build_module_index(list(artifact.structures.keys()))
        for file_path, struct in artifact.structures.items():
            if not struct.supported:
                continue
            for imp in struct.imports:
                imp.resolved_file = self._resolve_import_file(
                    source_file=file_path,
                    imp=imp,
                    module_map=module_map,
                )
        return artifact.structures

    def get_relationships(
        self,
        artifact: ScanArtifact,
        *,
        file_path: str,
        symbol_name: str | None = None,
    ) -> RelationshipReport:
        self.analyze_artifact(artifact)
        module_map = self._build_module_index(list(artifact.structures.keys()))

        struct = artifact.structures.get(file_path)
        if struct is None:
            return RelationshipReport(file_path=file_path)

        symbols_by_file: dict[str, dict[str, SymbolInfo]] = {}
        for fpath, fstruct in artifact.structures.items():
            symbols_by_file[fpath] = {sym.qualified_name: sym for sym in fstruct.symbols}

        target_symbol: SymbolInfo | None = None
        if symbol_name:
            target_symbol = self._find_symbol(struct, symbol_name)

        # Files that import this target file
        imported_by: list[str] = []
        for other_path, other_struct in artifact.structures.items():
            if other_path == file_path or not other_struct.supported:
                continue
            if any(imp.resolved_file == file_path for imp in other_struct.imports):
                imported_by.append(other_path)

        # Resolve outgoing calls (dependencies) and unresolved calls from target symbol or file
        dep_map: dict[str, SymbolReference] = {}
        unresolved: list[UnresolvedReference] = []

        source_symbols = (
            [target_symbol]
            if target_symbol is not None
            else [s for s in struct.symbols if s.calls]
        )
        for src_sym in source_symbols:
            if src_sym is None:
                continue
            import_bindings = self._build_import_bindings(
                source_file=file_path,
                struct=struct,
                module_map=module_map,
                symbols_by_file=symbols_by_file,
            )
            for call in src_sym.calls:
                res = self._resolve_call(
                    callee_name=call.callee_name,
                    caller_symbol=src_sym,
                    source_struct=struct,
                    import_bindings=import_bindings,
                    symbols_by_file=symbols_by_file,
                    structures=artifact.structures,
                )
                if res.target is not None:
                    if target_symbol and res.target.id == target_symbol.id:
                        continue
                    dep_map[res.target.id] = SymbolReference(
                        symbol_id=res.target.id,
                        name=res.target.name,
                        qualified_name=res.target.qualified_name,
                        file_path=res.target.file_path,
                        kind=res.target.kind,
                        line=res.target.start_line,
                        confidence="resolved" if res.confidence == "resolved" else "heuristic",
                        reason=res.reason,
                    )
                elif res.unresolved_reason:
                    unresolved.append(
                        UnresolvedReference(
                            source_file=file_path,
                            source_symbol=src_sym.qualified_name,
                            expression=call.raw_expression,
                            line=call.line,
                            reason=res.unresolved_reason,
                        )
                    )

        # Resolve incoming callers across all scanned Python files
        caller_map: dict[str, SymbolReference] = {}
        test_matches: dict[tuple[str, str | None], RelatedTestInfo] = {}
        test_file_set = set(artifact.summary.metadata.test_files)

        target_names = (
            {target_symbol.name, target_symbol.qualified_name}
            if target_symbol
            else {s.name for s in struct.symbols}
        )

        for other_path, other_struct in artifact.structures.items():
            if not other_struct.supported:
                continue
            other_bindings = self._build_import_bindings(
                source_file=other_path,
                struct=other_struct,
                module_map=module_map,
                symbols_by_file=symbols_by_file,
            )
            other_imports_target_file = any(
                imp.resolved_file == file_path for imp in other_struct.imports
            )

            for other_sym in other_struct.symbols:
                for call in other_sym.calls:
                    res = self._resolve_call(
                        callee_name=call.callee_name,
                        caller_symbol=other_sym,
                        source_struct=other_struct,
                        import_bindings=other_bindings,
                        symbols_by_file=symbols_by_file,
                        structures=artifact.structures,
                    )
                    if res.target is None:
                        continue
                    matches_target = (
                        res.target.id == target_symbol.id
                        if target_symbol is not None
                        else res.target.file_path == file_path
                    )
                    if not matches_target:
                        continue
                    if target_symbol is not None and other_sym.id == target_symbol.id:
                        continue

                    if other_path in test_file_set:
                        key = (other_path, other_sym.qualified_name)
                        test_matches[key] = RelatedTestInfo(
                            file_path=other_path,
                            test_symbol=other_sym.qualified_name,
                            line=other_sym.start_line,
                            reason=(
                                f"Test '{other_sym.qualified_name}' calls "
                                f"'{res.target.qualified_name}' (line {call.line})."
                            ),
                        )
                    else:
                        caller_map[other_sym.id] = SymbolReference(
                            symbol_id=other_sym.id,
                            name=other_sym.name,
                            qualified_name=other_sym.qualified_name,
                            file_path=other_path,
                            kind=other_sym.kind,
                            line=call.line,
                            confidence="resolved" if res.confidence == "resolved" else "heuristic",
                            reason=(
                                f"Calls '{res.target.qualified_name}' at "
                                f"{other_path}:{call.line}."
                            ),
                        )

            # For file-level queries, surface test files importing this module
            if target_symbol is None and other_path in test_file_set and other_imports_target_file:
                if not any(fp == other_path for fp, _ in test_matches):
                    test_matches[(other_path, None)] = RelatedTestInfo(
                        file_path=other_path,
                        test_symbol=None,
                        line=None,
                        reason=f"Test file imports '{file_path}'.",
                    )

        # Related classes/methods in same file (e.g. sibling methods if symbol is in a class)
        related_classes_or_methods: list[SymbolReference] = []
        if target_symbol and target_symbol.parent_symbol:
            for sym in struct.symbols:
                if sym.id == target_symbol.id:
                    continue
                if (
                    sym.qualified_name == target_symbol.parent_symbol
                    or sym.parent_symbol == target_symbol.parent_symbol
                ):
                    related_classes_or_methods.append(
                        SymbolReference(
                            symbol_id=sym.id,
                            name=sym.name,
                            qualified_name=sym.qualified_name,
                            file_path=file_path,
                            kind=sym.kind,
                            line=sym.start_line,
                            confidence="resolved",
                            reason=f"Member of enclosing '{target_symbol.parent_symbol}'.",
                        )
                    )
        elif target_symbol and target_symbol.kind == "class":
            for sym in struct.symbols:
                if sym.parent_symbol == target_symbol.qualified_name:
                    related_classes_or_methods.append(
                        SymbolReference(
                            symbol_id=sym.id,
                            name=sym.name,
                            qualified_name=sym.qualified_name,
                            file_path=file_path,
                            kind=sym.kind,
                            line=sym.start_line,
                            confidence="resolved",
                            reason=f"Method defined on class '{target_symbol.qualified_name}'.",
                        )
                    )

        # Deduplicate unresolved references by (line, expression)
        seen_unres: set[tuple[int, str]] = set()
        dedup_unres: list[UnresolvedReference] = []
        for item in unresolved:
            key = (item.line, item.expression)
            if key not in seen_unres:
                seen_unres.add(key)
                dedup_unres.append(item)

        _ = target_names
        return RelationshipReport(
            file_path=file_path,
            symbol_id=target_symbol.id if target_symbol else None,
            symbol_name=target_symbol.qualified_name if target_symbol else None,
            imports=struct.imports,
            imported_by=sorted(imported_by),
            callers=sorted(caller_map.values(), key=lambda r: (r.file_path, r.line or 0)),
            dependencies=sorted(dep_map.values(), key=lambda r: (r.file_path, r.line or 0)),
            related_classes_or_methods=related_classes_or_methods,
            related_tests=sorted(
                test_matches.values(), key=lambda t: (t.file_path, t.line or 0)
            ),
            unresolved_references=dedup_unres,
        )

    @staticmethod
    def _find_symbol(struct: FileStructureResponse, symbol_name: str) -> SymbolInfo | None:
        for sym in struct.symbols:
            if sym.qualified_name == symbol_name or sym.id == symbol_name:
                return sym
        for sym in struct.symbols:
            if sym.name == symbol_name:
                return sym
        return None

    @staticmethod
    def _build_module_index(file_paths: list[str]) -> dict[str, str]:
        index: dict[str, str] = {}
        for fpath in file_paths:
            if not fpath.endswith(".py"):
                continue
            mod = fpath[:-3]
            if mod.endswith("/__init__"):
                mod = mod[: -len("/__init__")]
            dotted = mod.replace("/", ".")
            if dotted:
                index[dotted] = fpath
            # Also index relative to common `src/` root layout
            if dotted.startswith("src."):
                index.setdefault(dotted[4:], fpath)
        return index

    @staticmethod
    def _resolve_import_file(
        *,
        source_file: str,
        imp: ImportInfo,
        module_map: dict[str, str],
    ) -> str | None:
        if imp.level > 0:
            parts = source_file.split("/")[:-1]
            up = imp.level - 1
            base_parts = parts[: len(parts) - up] if up <= len(parts) else []
            prefix = ".".join(base_parts)
            candidate = f"{prefix}.{imp.module}".strip(".") if imp.module else prefix
            if candidate in module_map:
                return module_map[candidate]
            # Handle `from . import submodule`
            for name in imp.names:
                sub = f"{candidate}.{name}".strip(".")
                if sub in module_map:
                    return module_map[sub]
            return None

        if imp.module in module_map:
            return module_map[imp.module]
        if imp.is_from and imp.module:
            for name in imp.names:
                sub = f"{imp.module}.{name}"
                if sub in module_map:
                    return module_map[sub]
        return None

    def _build_import_bindings(
        self,
        *,
        source_file: str,
        struct: FileStructureResponse,
        module_map: dict[str, str],
        symbols_by_file: dict[str, dict[str, SymbolInfo]],
    ) -> dict[str, tuple[str, str | None]]:
        """Map local bound names -> (target_file_path, optional_target_symbol_qname)."""
        bindings: dict[str, tuple[str, str | None]] = {}
        for imp in struct.imports:
            resolved_file = imp.resolved_file or self._resolve_import_file(
                source_file=source_file, imp=imp, module_map=module_map
            )
            if not resolved_file:
                continue

            if not imp.is_from:
                local_name = imp.alias or imp.module.split(".")[0]
                bindings[local_name] = (resolved_file, None)
                bindings[imp.module] = (resolved_file, None)
            else:
                target_syms = symbols_by_file.get(resolved_file, {})
                for name in imp.names:
                    if name == "*":
                        continue
                    if name in target_syms:
                        bindings[name] = (resolved_file, name)
                    else:
                        # Might be a submodule imported via `from pkg import mod`
                        sub_mod = f"{imp.module}.{name}".strip(".")
                        sub_file = module_map.get(sub_mod)
                        if sub_file:
                            bindings[name] = (sub_file, None)
                        else:
                            bindings[name] = (resolved_file, name)
        return bindings

    @staticmethod
    def _resolve_call(
        *,
        callee_name: str,
        caller_symbol: SymbolInfo,
        source_struct: FileStructureResponse,
        import_bindings: dict[str, tuple[str, str | None]],
        symbols_by_file: dict[str, dict[str, SymbolInfo]],
        structures: dict[str, FileStructureResponse],
    ) -> _ResolvedCallResult:
        if "<dynamic>" in callee_name or "(...)" in callee_name or "[...]" in callee_name:
            return _ResolvedCallResult(
                unresolved_reason=(
                    f"Dynamic or computed call expression '{callee_name}' cannot be resolved "
                    "statically via AST."
                )
            )

        local_syms = symbols_by_file.get(source_struct.path, {})

        # 1. `self.method` or `cls.method` within enclosing class
        if callee_name.startswith(("self.", "cls.")) and caller_symbol.parent_symbol:
            method_name = callee_name.split(".", 1)[1]
            if "." not in method_name:
                qname = f"{caller_symbol.parent_symbol}.{method_name}"
                if qname in local_syms:
                    cls_name = caller_symbol.parent_symbol
                    return _ResolvedCallResult(
                        target=local_syms[qname],
                        confidence="resolved",
                        reason=f"Resolved '{callee_name}' on class '{cls_name}'.",
                    )

        # 2. Direct call name (same-file or `from mod import fn`)
        if "." not in callee_name:
            if caller_symbol.parent_symbol:
                nested_q = f"{caller_symbol.qualified_name}.{callee_name}"
                if nested_q in local_syms:
                    return _ResolvedCallResult(
                        target=local_syms[nested_q],
                        confidence="resolved",
                        reason=f"Calls nested function '{nested_q}' in {source_struct.path}.",
                    )
            if callee_name in local_syms:
                return _ResolvedCallResult(
                    target=local_syms[callee_name],
                    confidence="resolved",
                    reason=f"Calls '{callee_name}' defined in {source_struct.path}.",
                )
            if callee_name in import_bindings:
                target_file, target_qname = import_bindings[callee_name]
                target_syms = symbols_by_file.get(target_file, {})
                if target_qname and target_qname in target_syms:
                    return _ResolvedCallResult(
                        target=target_syms[target_qname],
                        confidence="resolved",
                        reason=f"Imported from '{target_file}'.",
                    )
                return _ResolvedCallResult(
                    unresolved_reason=(
                        f"Imported name '{callee_name}' from '{target_file}' was not matched "
                        "to a top-level function or class definition."
                    )
                )

            if callee_name in PYTHON_BUILTINS:
                return _ResolvedCallResult()

            # Check whether it came from an external / third-party import
            for imp in source_struct.imports:
                if imp.resolved_file is None and (
                    callee_name in imp.names or imp.alias == callee_name
                ):
                    return _ResolvedCallResult()

            return _ResolvedCallResult(
                unresolved_reason=(
                    f"Call '{callee_name}' is not defined locally or via a resolved "
                    "intra-repository import."
                )
            )

        # 3. Dotted call (`module.fn` or `ClassName.method` or `obj.method`)
        head, tail = callee_name.split(".", 1)
        if "." not in tail:
            if head in local_syms and local_syms[head].kind == "class":
                qname = f"{head}.{tail}"
                if qname in local_syms:
                    return _ResolvedCallResult(
                        target=local_syms[qname],
                        confidence="resolved",
                        reason=f"Calls method '{qname}' in {source_struct.path}.",
                    )

            if head in import_bindings:
                target_file, bound_sym = import_bindings[head]
                target_syms = symbols_by_file.get(target_file, {})
                if bound_sym is None and tail in target_syms:
                    return _ResolvedCallResult(
                        target=target_syms[tail],
                        confidence="resolved",
                        reason=f"Module call '{head}.{tail}' resolved to '{target_file}'.",
                    )
                if bound_sym and f"{bound_sym}.{tail}" in target_syms:
                    return _ResolvedCallResult(
                        target=target_syms[f"{bound_sym}.{tail}"],
                        confidence="resolved",
                        reason=f"Class method call '{callee_name}' resolved to '{target_file}'.",
                    )

            # Skip reporting known stdlib/third-party module calls as unresolved noise
            for imp in source_struct.imports:
                if imp.resolved_file is None and (
                    imp.alias == head or imp.module.split(".")[0] == head
                ):
                    return _ResolvedCallResult()

        # Check if head is a unique local class or imported module prefix
        _ = structures
        return _ResolvedCallResult(
            unresolved_reason=(
                f"Attribute/chained call '{callee_name}' could not be statically resolved "
                "without type inference."
            )
        )
