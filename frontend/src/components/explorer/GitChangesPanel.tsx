import {
  AlertCircle,
  Eye,
  GitBranch,
  Loader2,
  PackageOpen,
  RefreshCw,
} from "lucide-react";
import type {
  ChangeDetectionResponse,
  GitStatusResponse,
  ProjectMetadata,
} from "../../types/ide";

interface GitChangesPanelProps {
  project: ProjectMetadata | null;
  gitStatus: GitStatusResponse | null;
  changeDetection: ChangeDetectionResponse | null;
  loading: boolean;
  error: string | null;
  onRefresh: () => void;
  onOpenFile: (relPath: string) => void;
  onViewDiff: (relPath: string, staged: boolean) => void;
  onBuildContextForFile: (relPath: string) => void;
}

export function GitChangesPanel({
  project,
  gitStatus,
  changeDetection,
  loading,
  error,
  onRefresh,
  onOpenFile,
  onViewDiff,
  onBuildContextForFile,
}: GitChangesPanelProps) {
  if (!project) {
    return (
      <div className="p-4 text-xs text-slate-500">
        Open a project to inspect read-only Git status and changes.
      </div>
    );
  }

  const unsavedFiles = changeDetection?.unsaved_ide_files ?? [];
  const scopeFiles = changeDetection?.scope_files ?? [];

  return (
    <div className="flex flex-col h-full min-h-0">
      <div className="px-2.5 py-1.5 border-b border-[#232836] flex items-center justify-between">
        <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-400">
          Changes & Git (RO)
        </span>
        <button
          type="button"
          onClick={onRefresh}
          title="Refresh Git status & change detection"
          data-testid="refresh-git-btn"
          className="p-1 rounded hover:bg-[#232836] text-slate-400 hover:text-slate-200"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} />
        </button>
      </div>

      {error && (
        <div className="m-2 p-2 rounded bg-rose-950/50 border border-rose-800/70 text-[11px] text-rose-200">
          {error}
        </div>
      )}

      {loading && !gitStatus ? (
        <div className="p-4 flex items-center gap-2 text-xs text-slate-400">
          <Loader2 className="w-3.5 h-3.5 animate-spin" />
          Inspecting changes...
        </div>
      ) : (
        <div className="flex-1 overflow-y-auto p-2 space-y-3">
          {/* Active Scope Summary */}
          {changeDetection && (
            <div
              className="p-2 rounded bg-[#11141c] border border-[#232836] space-y-1 text-[11px]"
              data-testid="scope-summary-box"
            >
              <div className="flex items-center justify-between text-slate-300 font-medium">
                <span>Scope: {changeDetection.scope.replace("_", " ")}</span>
                <span className="font-mono text-sky-300">
                  {scopeFiles.length} file(s)
                </span>
              </div>
              {scopeFiles.length === 0 ? (
                <div className="text-[11px] text-slate-500">
                  {changeDetection.scope_empty_reason ??
                    "No files match the active scope."}
                </div>
              ) : (
                <div className="text-[10px] font-mono text-slate-400 truncate">
                  {scopeFiles.slice(0, 3).join(", ")}
                  {scopeFiles.length > 3 ? ` +${scopeFiles.length - 3} more` : ""}
                </div>
              )}
            </div>
          )}

          {/* Unsaved IDE Buffer Changes */}
          {unsavedFiles.length > 0 && (
            <div className="space-y-1" data-testid="unsaved-changes-list">
              <div className="px-1 text-[11px] font-medium text-amber-300">
                Unsaved in IDE ({unsavedFiles.length})
              </div>
              {unsavedFiles.map((uf) => (
                <div
                  key={`unsaved-${uf.path}`}
                  className="flex items-center justify-between gap-1.5 px-2 py-1 rounded bg-amber-950/20 border border-amber-900/40 text-xs"
                >
                  <button
                    type="button"
                    onClick={() => onOpenFile(uf.path)}
                    className="truncate text-left text-amber-200 flex-1"
                  >
                    {uf.path}
                  </button>
                  <button
                    type="button"
                    onClick={() => onBuildContextForFile(uf.path)}
                    title="Build Context Pack for file"
                    className="p-0.5 rounded hover:bg-[#2c3344] text-amber-300"
                  >
                    <PackageOpen className="w-3.5 h-3.5" />
                  </button>
                </div>
              ))}
            </div>
          )}

          {/* Git Repository Section */}
          {!gitStatus?.is_git_repo ? (
            <div
              className="p-3 rounded bg-[#11141c] border border-[#232836] text-xs text-slate-400 space-y-1.5"
              data-testid="non-git-info"
            >
              <div className="flex items-center gap-1.5 font-medium text-slate-300">
                <AlertCircle className="w-3.5 h-3.5 text-amber-400 shrink-0" />
                <span>Not a Git Repository</span>
              </div>
              <p className="text-[11px] text-slate-500 leading-relaxed">
                {gitStatus?.message ||
                  "Staged, unstaged, untracked, and Git diff views are unavailable without Git. IDE-session unsaved edits are still tracked above."}
              </p>
            </div>
          ) : (
            <div className="space-y-3" data-testid="git-status-panel">
              <div className="p-2 rounded bg-[#151821] border border-[#272d3b] space-y-1.5">
                <div className="flex items-center gap-1.5 text-xs text-sky-300 font-mono">
                  <GitBranch className="w-3.5 h-3.5 shrink-0" />
                  <span className="truncate">{gitStatus.branch}</span>
                </div>
                <div className="grid grid-cols-3 gap-1 text-[10px] text-slate-400 pt-1">
                  <span>Staged: {gitStatus.counts.staged}</span>
                  <span>Modified: {gitStatus.counts.modified}</span>
                  <span>Untracked: {gitStatus.counts.untracked}</span>
                  <span>Deleted: {gitStatus.counts.deleted}</span>
                  <span>Renamed: {gitStatus.counts.renamed}</span>
                </div>
              </div>

              {gitStatus.files.length === 0 ? (
                <div className="px-1 py-2 text-xs text-slate-500">
                  Working tree clean. No modified or untracked files.
                </div>
              ) : (
                <div className="space-y-1">
                  <div className="px-1 text-[11px] font-medium text-slate-400">
                    Git Changed Files ({gitStatus.files.length})
                  </div>
                  {gitStatus.files.map((file) => (
                    <div
                      key={`${file.path}-${file.index_status}${file.worktree_status}`}
                      className="group flex items-center justify-between gap-1 px-2 py-1 rounded hover:bg-[#1f2430] text-xs"
                    >
                      <button
                        type="button"
                        onClick={() => onOpenFile(file.path)}
                        className="truncate text-left text-slate-200 flex-1"
                        title={file.path}
                      >
                        {file.path}
                      </button>
                      <div className="flex items-center gap-1 shrink-0">
                        {file.status_label !== "deleted" && (
                          <button
                            type="button"
                            onClick={() => onBuildContextForFile(file.path)}
                            title="Build Context Pack for changed file"
                            className="p-0.5 rounded hover:bg-[#2c3344] text-slate-400 hover:text-blue-300"
                          >
                            <PackageOpen className="w-3.5 h-3.5" />
                          </button>
                        )}
                        {file.status_label !== "untracked" &&
                          file.status_label !== "deleted" && (
                            <button
                              type="button"
                              onClick={() =>
                                onViewDiff(file.path, file.staged && !file.unstaged)
                              }
                              title="View read-only Git diff"
                              className="p-0.5 rounded hover:bg-[#2c3344] text-slate-400 hover:text-sky-300"
                            >
                              <Eye className="w-3.5 h-3.5" />
                            </button>
                          )}
                        <span
                          className={`text-[10px] font-mono uppercase px-1 rounded ${
                            file.status_label === "untracked"
                              ? "text-emerald-400 bg-emerald-950/40"
                              : file.status_label === "deleted"
                                ? "text-rose-400 bg-rose-950/40"
                                : "text-amber-300 bg-amber-950/40"
                          }`}
                        >
                          {file.staged ? "S·" : ""}
                          {file.status_label}
                        </span>
                      </div>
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
