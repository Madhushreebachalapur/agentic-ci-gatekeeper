import {
  AlertTriangle,
  ArrowDownRight,
  ArrowUpRight,
  Box,
  Braces,
  FlaskConical,
  Loader2,
  PackageOpen,
} from "lucide-react";
import type {
  FileStructureResponse,
  SymbolDetailResponse,
  SymbolInfo,
} from "../../types/ide";

interface FunctionExplorerPanelProps {
  activeFilePath: string | null;
  structure: FileStructureResponse | null;
  structureLoading: boolean;
  symbolDetail: SymbolDetailResponse | null;
  detailLoading: boolean;
  onSelectSymbol: (filePath: string, symbolQName: string, line: number) => void;
  onBuildContextPack: (filePath: string, symbolQName: string) => void;
  onJumpToFileLine: (filePath: string, line: number) => void;
}

export function FunctionExplorerPanel({
  activeFilePath,
  structure,
  structureLoading,
  symbolDetail,
  detailLoading,
  onSelectSymbol,
  onBuildContextPack,
  onJumpToFileLine,
}: FunctionExplorerPanelProps) {
  if (!activeFilePath) {
    return (
      <div className="p-4 text-xs text-slate-500">
        Open a Python file in the editor to inspect its functions, classes,
        imports, callers, and related tests.
      </div>
    );
  }

  return (
    <div
      className="flex flex-col h-full min-h-0"
      data-testid="function-explorer-panel"
    >
      <div className="px-3 py-2 border-b border-[#232836] flex items-center justify-between gap-2 shrink-0">
        <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-300 truncate">
          Function Explorer
        </span>
        <span className="text-[10px] font-mono text-slate-500 truncate max-w-[140px]">
          {activeFilePath}
        </span>
      </div>

      {structureLoading ? (
        <div className="p-4 flex items-center gap-2 text-xs text-slate-400">
          <Loader2 className="w-4 h-4 animate-spin text-blue-400" />
          Extracting symbols...
        </div>
      ) : !structure ? (
        <div className="p-4 text-xs text-slate-500">
          No structural data loaded for this file yet.
        </div>
      ) : !structure.supported ? (
        <div className="p-3 m-2.5 rounded bg-[#191d27] border border-[#2b3243] text-xs text-slate-400 space-y-1">
          <div className="font-medium text-slate-200">
            Unsupported Language ({structure.language})
          </div>
          <p className="text-[11px] leading-relaxed">
            {structure.support_message ||
              "Structural AST extraction supports Python only in Phase 2."}
          </p>
        </div>
      ) : structure.syntax_error ? (
        <div className="m-2.5 p-2.5 rounded bg-rose-950/40 border border-rose-800/60 text-xs text-rose-200 space-y-1">
          <div className="flex items-center gap-1.5 font-medium">
            <AlertTriangle className="w-3.5 h-3.5" />
            <span>SyntaxError on line {structure.syntax_error.line ?? "?"}</span>
          </div>
          <div className="font-mono text-[11px]">{structure.syntax_error.message}</div>
        </div>
      ) : (
        <div className="flex-1 overflow-y-auto p-2.5 space-y-3 text-xs">
          {/* Imports */}
          {structure.imports.length > 0 && (
            <div className="p-2 rounded bg-[#11141c] border border-[#232836] space-y-1">
              <div className="text-[10px] uppercase tracking-wider text-slate-400 font-semibold">
                Imports ({structure.imports.length})
              </div>
              {structure.imports.map((imp, idx) => (
                <div
                  key={`${imp.module}-${imp.line}-${idx}`}
                  className="text-[11px] font-mono text-slate-300 flex items-center justify-between gap-2"
                >
                  <span className="truncate">
                    {imp.is_from
                      ? `from ${"." .repeat(imp.level)}${imp.module} import ${imp.names.join(", ")}`
                      : `import ${imp.module}${imp.alias ? ` as ${imp.alias}` : ""}`}
                  </span>
                  {imp.resolved_file ? (
                    <button
                      type="button"
                      onClick={() => onJumpToFileLine(imp.resolved_file!, 1)}
                      className="text-[10px] text-sky-400 hover:underline shrink-0"
                    >
                      {imp.resolved_file}
                    </button>
                  ) : (
                    <span className="text-[10px] text-slate-500 shrink-0">ext</span>
                  )}
                </div>
              ))}
            </div>
          )}

          {/* Symbols List */}
          <div className="space-y-1">
            <div className="px-1 text-[10px] uppercase tracking-wider text-slate-400 font-semibold">
              Symbols ({structure.symbols.length})
            </div>
            {structure.symbols.length === 0 ? (
              <div className="px-1 text-[11px] text-slate-500">
                No functions or classes defined in this file.
              </div>
            ) : (
              structure.symbols.map((sym: SymbolInfo) => {
                const selected = symbolDetail?.symbol.id === sym.id;
                const paramsStr = sym.parameters
                  .map((p) => (p.annotation ? `${p.name}: ${p.annotation}` : p.name))
                  .join(", ");
                return (
                  <button
                    key={sym.id}
                    type="button"
                    data-testid={`symbol-item-${sym.qualified_name}`}
                    onClick={() =>
                      onSelectSymbol(sym.file_path, sym.qualified_name, sym.start_line)
                    }
                    className={`w-full text-left p-2 rounded border transition-colors ${
                      selected
                        ? "bg-[#1e293b] border-blue-500/70 text-slate-100"
                        : "bg-[#11141c] border-[#232836] hover:bg-[#191e2b] text-slate-300"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-1.5">
                      <div className="flex items-center gap-1.5 min-w-0">
                        {sym.kind === "class" ? (
                          <Box className="w-3.5 h-3.5 text-amber-400 shrink-0" />
                        ) : (
                          <Braces className="w-3.5 h-3.5 text-sky-400 shrink-0" />
                        )}
                        <span className="font-mono font-medium truncate">
                          {sym.qualified_name}
                        </span>
                      </div>
                      <span className="text-[10px] font-mono text-slate-500 shrink-0">
                        L{sym.start_line}-{sym.end_line}
                      </span>
                    </div>
                    <div className="text-[10px] font-mono text-slate-400 truncate mt-0.5">
                      ({paramsStr})
                      {sym.return_annotation ? ` -> ${sym.return_annotation}` : ""}
                    </div>
                  </button>
                );
              })
            )}
          </div>

          {/* Selected Symbol Details: Callers, Dependencies, Related Tests */}
          {detailLoading && (
            <div className="p-3 flex items-center gap-2 text-xs text-slate-400">
              <Loader2 className="w-3.5 h-3.5 animate-spin text-blue-400" />
              Resolving callers, dependencies & tests...
            </div>
          )}

          {symbolDetail && !detailLoading && (
            <div
              className="p-2.5 rounded bg-[#10131b] border border-[#2d364a] space-y-2.5"
              data-testid="symbol-detail-card"
            >
              <div className="flex items-center justify-between gap-2">
                <div className="font-mono font-semibold text-sky-300 truncate">
                  {symbolDetail.symbol.qualified_name}
                </div>
                <button
                  type="button"
                  data-testid="build-symbol-pack-btn"
                  onClick={() =>
                    onBuildContextPack(
                      symbolDetail.symbol.file_path,
                      symbolDetail.symbol.qualified_name
                    )
                  }
                  className="inline-flex items-center gap-1 px-2 py-1 rounded bg-blue-600 hover:bg-blue-500 text-white text-[11px] font-medium shrink-0"
                >
                  <PackageOpen className="w-3 h-3" />
                  Context Pack
                </button>
              </div>

              {symbolDetail.symbol.docstring && (
                <p className="text-[11px] text-slate-400 italic">
                  {symbolDetail.symbol.docstring}
                </p>
              )}

              {/* Callers */}
              <div className="space-y-1">
                <div className="flex items-center gap-1 text-[10px] uppercase tracking-wider text-slate-400 font-semibold">
                  <ArrowDownRight className="w-3 h-3 text-emerald-400" />
                  <span>Callers ({symbolDetail.relationships.callers.length})</span>
                </div>
                {symbolDetail.relationships.callers.length === 0 ? (
                  <div className="text-[11px] text-slate-500">
                    No callers found in scanned files.
                  </div>
                ) : (
                  symbolDetail.relationships.callers.map((c) => (
                    <button
                      key={c.symbol_id}
                      type="button"
                      onClick={() => onJumpToFileLine(c.file_path, c.line ?? 1)}
                      className="block w-full text-left text-[11px] font-mono text-emerald-300 hover:underline truncate"
                    >
                      {c.file_path}:{c.line} — {c.qualified_name}
                    </button>
                  ))
                )}
              </div>

              {/* Dependencies */}
              <div className="space-y-1">
                <div className="flex items-center gap-1 text-[10px] uppercase tracking-wider text-slate-400 font-semibold">
                  <ArrowUpRight className="w-3 h-3 text-sky-400" />
                  <span>
                    Dependencies ({symbolDetail.relationships.dependencies.length})
                  </span>
                </div>
                {symbolDetail.relationships.dependencies.length === 0 ? (
                  <div className="text-[11px] text-slate-500">
                    No internal dependencies resolved.
                  </div>
                ) : (
                  symbolDetail.relationships.dependencies.map((d) => (
                    <button
                      key={d.symbol_id}
                      type="button"
                      onClick={() => onJumpToFileLine(d.file_path, d.line ?? 1)}
                      className="block w-full text-left text-[11px] font-mono text-sky-300 hover:underline truncate"
                    >
                      {d.file_path}:{d.line} — {d.qualified_name}
                    </button>
                  ))
                )}
              </div>

              {/* Related Tests */}
              <div className="space-y-1">
                <div className="flex items-center gap-1 text-[10px] uppercase tracking-wider text-slate-400 font-semibold">
                  <FlaskConical className="w-3 h-3 text-violet-400" />
                  <span>
                    Related Tests ({symbolDetail.relationships.related_tests.length})
                  </span>
                </div>
                {symbolDetail.relationships.related_tests.length === 0 ? (
                  <div className="text-[11px] text-slate-500">
                    No directly referencing tests found.
                  </div>
                ) : (
                  symbolDetail.relationships.related_tests.map((t, i) => (
                    <button
                      key={`${t.file_path}-${i}`}
                      type="button"
                      onClick={() => onJumpToFileLine(t.file_path, t.line ?? 1)}
                      className="block w-full text-left text-[11px] font-mono text-violet-300 hover:underline truncate"
                    >
                      {t.file_path}
                      {t.test_symbol ? `::${t.test_symbol}` : ""}
                    </button>
                  ))
                )}
              </div>

              {/* Unresolved References */}
              {symbolDetail.relationships.unresolved_references.length > 0 && (
                <div className="space-y-1 pt-1 border-t border-[#232836]">
                  <div className="text-[10px] uppercase tracking-wider text-amber-300 font-semibold">
                    Unresolved Calls (
                    {symbolDetail.relationships.unresolved_references.length})
                  </div>
                  {symbolDetail.relationships.unresolved_references.map((u, idx) => (
                    <div key={idx} className="text-[11px] text-slate-400">
                      <span className="font-mono text-amber-200">
                        L{u.line} {u.expression}
                      </span>{" "}
                      — {u.reason}
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
