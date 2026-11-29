import {
  AlertTriangle,
  Boxes,
  FileCode2,
  FlaskConical,
  FolderGit2,
  Loader2,
  Lock,
  RefreshCw,
} from "lucide-react";
import type { ProjectMetadata, RepoScanSummary } from "../../types/ide";

interface RepositoryContextPanelProps {
  project: ProjectMetadata | null;
  summary: RepoScanSummary | null;
  loading: boolean;
  error: string | null;
  onRunScan: () => void;
  onOpenFile: (path: string) => void;
}

export function RepositoryContextPanel({
  project,
  summary,
  loading,
  error,
  onRunScan,
  onOpenFile,
}: RepositoryContextPanelProps) {
  if (!project) {
    return (
      <div className="p-4 text-xs text-slate-500">
        Open a project directory to scan its repository context.
      </div>
    );
  }

  return (
    <div
      className="flex flex-col h-full min-h-0"
      data-testid="repo-context-panel"
    >
      <div className="px-3 py-2 border-b border-[#232836] flex items-center justify-between shrink-0">
        <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-300">
          Repository Context
        </span>
        <button
          type="button"
          onClick={onRunScan}
          disabled={loading}
          data-testid="run-context-scan-btn"
          className="inline-flex items-center gap-1 px-2 py-0.5 rounded bg-[#1f2430] hover:bg-[#272d3b] text-[11px] text-slate-200 border border-[#2f3647] disabled:opacity-50"
        >
          <RefreshCw className={`w-3 h-3 ${loading ? "animate-spin" : ""}`} />
          <span>{loading ? "Scanning..." : summary ? "Rescan" : "Scan"}</span>
        </button>
      </div>

      {error && (
        <div className="m-2.5 p-2 rounded bg-rose-950/60 border border-rose-800/70 text-[11px] text-rose-200">
          {error}
        </div>
      )}

      {loading && !summary ? (
        <div className="p-4 flex items-center gap-2 text-xs text-slate-400">
          <Loader2 className="w-4 h-4 animate-spin text-blue-400" />
          Scanning files and parsing Python AST...
        </div>
      ) : !summary ? (
        <div className="p-4 text-xs text-slate-400 space-y-2">
          <p className="leading-relaxed">
            No repository context scan has run yet for{" "}
            <span className="font-mono text-slate-200">{project.name}</span>.
          </p>
          <button
            type="button"
            onClick={onRunScan}
            className="px-2.5 py-1.5 rounded bg-blue-600 hover:bg-blue-500 text-white font-medium text-xs"
          >
            Scan Repository Context
          </button>
        </div>
      ) : (
        <div className="flex-1 overflow-y-auto p-2.5 space-y-3 text-xs">
          {/* Metrics Grid */}
          <div className="grid grid-cols-2 gap-1.5">
            <div className="p-2 rounded bg-[#11141c] border border-[#232836]">
              <div className="text-[10px] text-slate-500">Analyzed Files</div>
              <div
                className="text-sm font-mono font-semibold text-slate-100"
                data-testid="scan-files-count"
              >
                {summary.analyzed_source_files}
              </div>
            </div>
            <div className="p-2 rounded bg-[#11141c] border border-[#232836]">
              <div className="text-[10px] text-slate-500">Functions / Classes</div>
              <div className="text-sm font-mono font-semibold text-slate-100">
                {summary.total_functions} / {summary.total_classes}
              </div>
            </div>
            <div className="p-2 rounded bg-[#11141c] border border-[#232836]">
              <div className="text-[10px] text-slate-500">Imports Extracted</div>
              <div className="text-sm font-mono font-semibold text-slate-100">
                {summary.total_imports}
              </div>
            </div>
            <div className="p-2 rounded bg-[#11141c] border border-[#232836]">
              <div className="text-[10px] text-slate-500">Test Files</div>
              <div className="text-sm font-mono font-semibold text-slate-100">
                {summary.metadata.test_files.length}
              </div>
            </div>
          </div>

          {/* Languages */}
          <div className="p-2.5 rounded bg-[#11141c] border border-[#232836] space-y-1.5">
            <div className="flex items-center gap-1.5 text-[11px] font-medium text-slate-300">
              <FileCode2 className="w-3.5 h-3.5 text-sky-400" />
              <span>Languages</span>
            </div>
            {Object.keys(summary.language_counts).length === 0 ? (
              <div className="text-[11px] text-slate-500">No text files found.</div>
            ) : (
              <div className="flex flex-wrap gap-1.5">
                {Object.entries(summary.language_counts).map(([lang, count]) => (
                  <span
                    key={lang}
                    className="px-1.5 py-0.5 rounded bg-[#1a1f2b] border border-[#2a3142] text-[10px] font-mono text-slate-300"
                  >
                    {lang}: {count}
                  </span>
                ))}
              </div>
            )}
          </div>

          {/* Project Metadata & Dependencies */}
          <div className="p-2.5 rounded bg-[#11141c] border border-[#232836] space-y-1.5">
            <div className="flex items-center gap-1.5 text-[11px] font-medium text-slate-300">
              <Boxes className="w-3.5 h-3.5 text-emerald-400" />
              <span>Metadata & Dependencies</span>
            </div>
            <div className="space-y-1 text-[11px] text-slate-400">
              <div>
                Python hint:{" "}
                <span className="font-mono text-slate-200">
                  {summary.metadata.python_version_hint ?? "Not specified"}
                </span>
              </div>
              <div>
                Frameworks:{" "}
                <span className="text-slate-200">
                  {summary.metadata.frameworks.length > 0
                    ? summary.metadata.frameworks.join(", ")
                    : "None detected"}
                </span>
              </div>
              <div>
                Manifests:{" "}
                <span className="font-mono text-slate-300">
                  {summary.metadata.manifests.length > 0
                    ? summary.metadata.manifests.join(", ")
                    : "None"}
                </span>
              </div>
              {summary.metadata.dependencies.length > 0 && (
                <div className="pt-1 flex flex-wrap gap-1">
                  {summary.metadata.dependencies.slice(0, 14).map((dep) => (
                    <span
                      key={dep}
                      className="px-1.5 py-0.5 rounded bg-[#181d28] text-[10px] font-mono text-slate-300 border border-[#272e3e]"
                    >
                      {dep}
                    </span>
                  ))}
                </div>
              )}
            </div>
          </div>

          {/* Related Tests */}
          <div className="p-2.5 rounded bg-[#11141c] border border-[#232836] space-y-1.5">
            <div className="flex items-center gap-1.5 text-[11px] font-medium text-slate-300">
              <FlaskConical className="w-3.5 h-3.5 text-violet-400" />
              <span>Discovered Tests ({summary.metadata.test_files.length})</span>
            </div>
            {summary.metadata.test_files.length === 0 ? (
              <div className="text-[11px] text-slate-500">
                No test files discovered.
              </div>
            ) : (
              <div className="space-y-1">
                {summary.metadata.test_files.map((tf) => (
                  <button
                    key={tf}
                    type="button"
                    onClick={() => onOpenFile(tf)}
                    className="block w-full text-left font-mono text-[11px] text-sky-300 hover:underline truncate"
                  >
                    {tf}
                  </button>
                ))}
              </div>
            )}
          </div>

          {/* Security Exclusions & Ignored Dirs */}
          <div className="p-2.5 rounded bg-[#11141c] border border-[#232836] space-y-1 text-[11px] text-slate-400">
            <div className="flex items-center gap-1.5 font-medium text-slate-300">
              <Lock className="w-3.5 h-3.5 text-amber-400" />
              <span>Exclusions & Security</span>
            </div>
            <div>
              Sensitive files excluded:{" "}
              <span className="font-mono text-amber-300">
                {summary.excluded_sensitive_count}
              </span>
            </div>
            <div>
              .gitignore:{" "}
              <span className="font-mono text-slate-200">
                {summary.gitignore_loaded ? "Applied" : "Not present"}
              </span>
            </div>
            {summary.ignored_directories_hit.length > 0 && (
              <div className="text-[10px] text-slate-500 truncate">
                Ignored dirs: {summary.ignored_directories_hit.join(", ")}
              </div>
            )}
          </div>

          {/* Syntax Errors */}
          {summary.syntax_errors.length > 0 && (
            <div className="p-2.5 rounded bg-rose-950/30 border border-rose-800/60 space-y-1 text-[11px]">
              <div className="flex items-center gap-1.5 font-medium text-rose-300">
                <AlertTriangle className="w-3.5 h-3.5" />
                <span>Python Syntax Errors ({summary.syntax_errors.length})</span>
              </div>
              {summary.syntax_errors.map((err, i) => (
                <button
                  key={`${err.path}-${i}`}
                  type="button"
                  onClick={() => onOpenFile(err.path)}
                  className="block text-left text-rose-200 hover:underline"
                >
                  {err.path}:{err.line ?? "?"} — {err.message}
                </button>
              ))}
            </div>
          )}

          {/* Honest Analysis Limitations */}
          {summary.limitations.length > 0 && (
            <div className="p-2.5 rounded bg-[#191d27] border border-[#2b3243] space-y-1 text-[11px] text-slate-400">
              <div className="flex items-center gap-1.5 font-medium text-slate-300">
                <FolderGit2 className="w-3.5 h-3.5 text-amber-400" />
                <span>Analysis Limitations</span>
              </div>
              <ul className="list-disc pl-4 space-y-0.5">
                {summary.limitations.map((lim, idx) => (
                  <li key={idx}>{lim}</li>
                ))}
              </ul>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
