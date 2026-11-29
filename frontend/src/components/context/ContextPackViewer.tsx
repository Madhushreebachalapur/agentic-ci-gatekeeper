import {
  AlertTriangle,
  Code,
  Info,
  Loader2,
  PackageOpen,
  RefreshCw,
} from "lucide-react";
import { useState } from "react";
import type {
  AnalysisScope,
  ContextPack,
  ProjectMetadata,
} from "../../types/ide";

interface ContextPackViewerProps {
  project: ProjectMetadata | null;
  scope: AnalysisScope;
  activeFilePath: string | null;
  contextPack: ContextPack | null;
  loading: boolean;
  error: string | null;
  onBuildPack: () => void;
  onJumpToFileLine: (filePath: string, line: number) => void;
}

export function ContextPackViewer({
  project,
  scope,
  activeFilePath,
  contextPack,
  loading,
  error,
  onBuildPack,
  onJumpToFileLine,
}: ContextPackViewerProps) {
  const [showRawJson, setShowRawJson] = useState(false);

  if (!project) {
    return (
      <div className="p-4 text-xs text-slate-500">
        Open a project to build and inspect a Phase 2 Context Pack.
      </div>
    );
  }

  return (
    <div
      className="flex flex-col h-full min-h-0"
      data-testid="context-pack-viewer"
    >
      <div className="px-3 py-2 border-b border-[#232836] flex items-center justify-between gap-2 shrink-0">
        <div className="flex items-center gap-1.5 min-w-0">
          <PackageOpen className="w-3.5 h-3.5 text-blue-400 shrink-0" />
          <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-300 truncate">
            Context Pack
          </span>
        </div>
        <div className="flex items-center gap-1 shrink-0">
          {contextPack && (
            <button
              type="button"
              onClick={() => setShowRawJson((v) => !v)}
              title="Toggle raw JSON payload"
              className="p-1 rounded bg-[#1f2430] hover:bg-[#272d3b] text-slate-300 border border-[#2f3647]"
            >
              <Code className="w-3 h-3" />
            </button>
          )}
          <button
            type="button"
            onClick={onBuildPack}
            disabled={loading}
            data-testid="generate-context-pack-btn"
            className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-blue-600 hover:bg-blue-500 disabled:opacity-50 text-[11px] font-medium text-white"
          >
            <RefreshCw className={`w-3 h-3 ${loading ? "animate-spin" : ""}`} />
            <span>{loading ? "Building..." : "Build Pack"}</span>
          </button>
        </div>
      </div>

      {error && (
        <div className="m-2.5 p-2 rounded bg-rose-950/60 border border-rose-800/70 text-[11px] text-rose-200">
          {error}
        </div>
      )}

      {loading && !contextPack ? (
        <div className="p-4 flex items-center gap-2 text-xs text-slate-400">
          <Loader2 className="w-4 h-4 animate-spin text-blue-400" />
          Assembling Phase 3-ready Context Pack...
        </div>
      ) : !contextPack ? (
        <div className="p-4 text-xs text-slate-400 space-y-2">
          <p className="leading-relaxed">
            Generate a structured Context Pack for{" "}
            <span className="font-mono text-slate-200">
              {activeFilePath ?? scope.replace("_", " ")}
            </span>{" "}
            to inspect exactly what future Phase 3 agents will receive.
          </p>
          <button
            type="button"
            onClick={onBuildPack}
            className="px-2.5 py-1.5 rounded bg-blue-600 hover:bg-blue-500 text-white text-xs font-medium"
          >
            Generate Context Pack
          </button>
        </div>
      ) : showRawJson ? (
        <pre
          className="flex-1 overflow-auto p-2.5 text-[11px] font-mono text-slate-300 bg-[#0d1017]"
          data-testid="context-pack-json"
        >
          {JSON.stringify(contextPack, null, 2)}
        </pre>
      ) : (
        <div className="flex-1 overflow-y-auto p-2.5 space-y-3 text-xs">
          {/* Target & Schema Header */}
          <div className="p-2.5 rounded bg-[#11141c] border border-[#232836] space-y-1">
            <div className="flex items-center justify-between text-[10px] text-slate-500 font-mono">
              <span>SCHEMA v{contextPack.schema_version}</span>
              <span>
                {contextPack.truncation.returned_items}/
                {contextPack.truncation.max_items} items •{" "}
                {contextPack.truncation.total_chars} chars
              </span>
            </div>
            <div className="font-mono text-sky-300 truncate">
              Target:{" "}
              {contextPack.target.symbol_name
                ? `${contextPack.target.file_path}::${contextPack.target.symbol_name}`
                : contextPack.target.file_path ?? "No target file in scope"}
            </div>
            <div className="text-[11px] text-slate-400">
              Scope:{" "}
              <span className="font-mono text-slate-200">
                {contextPack.target.scope}
              </span>{" "}
              ({contextPack.target.included_files.length} file(s))
            </div>
          </div>

          {/* Change Info */}
          <div className="p-2.5 rounded bg-[#11141c] border border-[#232836] space-y-1 text-[11px]">
            <div className="font-semibold text-slate-300">Change Metadata</div>
            <div className="text-slate-400">
              Git:{" "}
              <span className="font-mono text-slate-200">
                {contextPack.change_info.is_git_repo
                  ? `${contextPack.change_info.branch} (${contextPack.change_info.status_label ?? "clean"})`
                  : "Non-Git workspace"}
              </span>
            </div>
            {contextPack.change_info.unsaved_in_ide && (
              <div className="text-amber-300">
                Includes unsaved IDE editor buffer.
              </div>
            )}
            {contextPack.change_info.note && (
              <div className="text-slate-500">{contextPack.change_info.note}</div>
            )}
          </div>

          {/* Context Items with Why Included */}
          <div className="space-y-2">
            <div className="px-1 text-[10px] uppercase tracking-wider text-slate-400 font-semibold">
              Included Context Items ({contextPack.related_context.length})
            </div>
            {contextPack.related_context.length === 0 ? (
              <div className="p-2.5 rounded bg-[#11141c] border border-[#232836] text-[11px] text-slate-500">
                No context items selected for this target/scope.
              </div>
            ) : (
              contextPack.related_context.map((item) => (
                <div
                  key={item.id}
                  data-testid={`context-item-${item.context_type}`}
                  className="p-2.5 rounded bg-[#11141c] border border-[#232836] space-y-1.5"
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="px-1.5 py-0.5 rounded bg-[#1b2436] text-sky-300 border border-[#2a3852] text-[10px] font-mono uppercase">
                      {item.context_type}
                    </span>
                    <button
                      type="button"
                      onClick={() =>
                        onJumpToFileLine(item.file_path, item.line_range.start_line)
                      }
                      className="text-[11px] font-mono text-slate-300 hover:text-sky-300 truncate"
                    >
                      {item.file_path}:{item.line_range.start_line}-
                      {item.line_range.end_line}
                    </button>
                  </div>

                  {item.symbol_name && (
                    <div className="text-[11px] font-mono text-slate-200">
                      Symbol: {item.symbol_name}
                    </div>
                  )}

                  <div className="flex items-start gap-1.5 text-[11px] text-emerald-300/90 bg-emerald-950/20 border border-emerald-900/40 rounded p-1.5">
                    <Info className="w-3.5 h-3.5 shrink-0 mt-0.5" />
                    <span>
                      <strong className="font-medium">Why included:</strong>{" "}
                      {item.why_included}
                    </span>
                  </div>

                  {item.content && (
                    <pre className="p-2 rounded bg-[#0b0e14] border border-[#1f2430] text-[10px] font-mono text-slate-300 overflow-x-auto max-h-36">
                      {item.content}
                    </pre>
                  )}
                </div>
              ))
            )}
          </div>

          {/* Limitations & Unresolved */}
          {(contextPack.limitations.length > 0 ||
            contextPack.unresolved_references.length > 0) && (
            <div className="p-2.5 rounded bg-[#191d27] border border-[#2b3243] space-y-1.5 text-[11px]">
              <div className="flex items-center gap-1.5 font-medium text-amber-300">
                <AlertTriangle className="w-3.5 h-3.5" />
                <span>Limitations & Unresolved Items</span>
              </div>
              <ul className="list-disc pl-4 space-y-0.5 text-slate-400">
                {contextPack.limitations.map((lim, idx) => (
                  <li key={idx}>{lim}</li>
                ))}
                {contextPack.unresolved_references.map((unres, idx) => (
                  <li key={`u-${idx}`}>
                    <span className="font-mono text-amber-200">
                      {unres.source_file}:{unres.line} ({unres.expression})
                    </span>{" "}
                    — {unres.reason}
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
