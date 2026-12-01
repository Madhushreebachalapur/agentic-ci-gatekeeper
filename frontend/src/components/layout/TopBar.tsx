import {
  FolderOpen,
  GitBranch,
  Loader2,
  Play,
  ScanSearch,
  Settings,
  ShieldCheck,
  Wifi,
  WifiOff,
} from "lucide-react";
import type {
  AnalysisScope,
  BackendConnectionState,
  GitStatusResponse,
  ProjectMetadata,
} from "../../types/ide";

interface TopBarProps {
  project: ProjectMetadata | null;
  gitStatus: GitStatusResponse | null;
  connectionState: BackendConnectionState;
  scope: AnalysisScope;
  scopeFilesCount: number | null;
  scanning: boolean;
  analyzing?: boolean;
  onChangeScope: (scope: AnalysisScope) => void;
  onScanContext: () => void;
  onAnalyzeChanges: () => void;
  onOpenProjectClick: () => void;
  onSettingsClick: () => void;
  onRetryConnection: () => void;
}

export function TopBar({
  project,
  gitStatus,
  connectionState,
  scope,
  scopeFilesCount,
  scanning,
  analyzing = false,
  onChangeScope,
  onScanContext,
  onAnalyzeChanges,
  onOpenProjectClick,
  onSettingsClick,
  onRetryConnection,
}: TopBarProps) {
  const branch = gitStatus?.is_git_repo
    ? gitStatus.branch
    : project?.is_git_repo
      ? project.git_branch
      : null;

  const isDirty = gitStatus?.is_dirty ?? false;

  return (
    <header className="h-11 shrink-0 bg-[#151821] border-b border-[#272d3b] px-3 flex items-center justify-between gap-3 select-none">
      {/* Left: Brand + Open Project + Project Metadata */}
      <div className="flex items-center gap-2.5 min-w-0">
        <div className="flex items-center gap-2 pr-2 border-r border-[#272d3b]">
          <ShieldCheck className="w-4 h-4 text-blue-400 shrink-0" />
          <span className="text-xs font-semibold tracking-wide text-slate-100 whitespace-nowrap">
            Agentic CI Gatekeeper
          </span>
          <span className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-[#1f2430] text-sky-300 border border-[#2c3344]">
            Phase 6 MVP
          </span>
        </div>

        <button
          type="button"
          onClick={onOpenProjectClick}
          data-testid="open-project-btn"
          className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded text-xs font-medium bg-[#1f2430] hover:bg-[#272d3b] text-slate-200 border border-[#2f3647] transition-colors shrink-0"
        >
          <FolderOpen className="w-3.5 h-3.5 text-blue-400" />
          Open Project
        </button>

        {project ? (
          <div className="flex items-center gap-2 min-w-0">
            <span
              className="text-xs font-medium text-slate-200 truncate max-w-[150px]"
              title={project.root_path}
              data-testid="active-project-name"
            >
              {project.name}
            </span>

            {branch ? (
              <span
                className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[11px] font-mono bg-[#1a2232] text-sky-300 border border-[#29354d] shrink-0"
                title={`Git branch: ${branch}`}
                data-testid="git-branch-badge"
              >
                <GitBranch className="w-3 h-3" />
                {branch}
                {isDirty && (
                  <span
                    className="w-1.5 h-1.5 rounded-full bg-amber-400"
                    title="Uncommitted changes"
                  />
                )}
              </span>
            ) : (
              <span
                className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[11px] bg-[#1b1f29] text-slate-500 border border-[#272d3b] shrink-0"
                data-testid="no-git-badge"
              >
                No Git
              </span>
            )}
          </div>
        ) : (
          <span className="text-xs text-slate-500 truncate">
            No project opened
          </span>
        )}
      </div>

      {/* Right: Scope Selector + Scan Context (Phase 2) + Settings + Backend Status */}
      <div className="flex items-center gap-2 shrink-0">
        <div className="flex items-center gap-1 bg-[#11141c] border border-[#2a3142] rounded px-1.5 py-0.5">
          <label
            htmlFor="analysis-scope-select"
            className="text-[10px] text-slate-400 uppercase tracking-wider pl-1"
          >
            Scope:
          </label>
          <select
            id="analysis-scope-select"
            name="analysisScope"
            value={scope}
            onChange={(e) => onChangeScope(e.target.value as AnalysisScope)}
            disabled={!project}
            data-testid="scope-selector"
            className="bg-transparent text-xs text-slate-200 outline-none py-0.5 pr-1 cursor-pointer disabled:opacity-50"
          >
            <option value="current_file" className="bg-[#151821]">
              Current File
            </option>
            <option value="modified_files" className="bg-[#151821]">
              Modified Files
            </option>
            <option value="staged_files" className="bg-[#151821]">
              Staged Files
            </option>
            <option value="entire_project" className="bg-[#151821]">
              Entire Project
            </option>
          </select>
          {scopeFilesCount !== null && project && (
            <span
              className="text-[10px] font-mono px-1 rounded bg-[#1f2430] text-sky-300"
              data-testid="scope-count-badge"
            >
              {scopeFilesCount}
            </span>
          )}
        </div>

        <button
          type="button"
          onClick={onScanContext}
          disabled={!project || scanning}
          title="Scan repository, detect changes, and extract AST context"
          data-testid="scan-context-btn"
          className="inline-flex items-center gap-1.5 px-2 py-1 rounded text-xs font-medium bg-[#1e2330] hover:bg-[#272e3f] disabled:opacity-50 text-slate-300 border border-[#2f374a] transition-colors"
        >
          {scanning ? (
            <Loader2 className="w-3.5 h-3.5 animate-spin text-sky-400" />
          ) : (
            <ScanSearch className="w-3.5 h-3.5 text-sky-400" />
          )}
          <span>{scanning ? "Scanning..." : "Scan"}</span>
        </button>

        <button
          type="button"
          onClick={onAnalyzeChanges}
          disabled={!project || analyzing}
          title="Phase 3: Run multi-agent AI logic bug analysis on selected scope"
          data-testid="analyze-changes-btn"
          className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded text-xs font-medium bg-blue-600 hover:bg-blue-500 disabled:bg-[#181c26] disabled:text-slate-500 disabled:border-[#262c3a] text-white border border-blue-500/70 transition-colors"
        >
          {analyzing ? (
            <Loader2 className="w-3.5 h-3.5 animate-spin" />
          ) : (
            <Play className="w-3.5 h-3.5" />
          )}
          <span>{analyzing ? "Analyzing..." : "Analyze Changes"}</span>
        </button>

        <button
          type="button"
          onClick={onSettingsClick}
          title="IDE Settings"
          data-testid="settings-btn"
          className="p-1.5 rounded bg-[#1f2430] hover:bg-[#272d3b] text-slate-300 border border-[#2c3344] transition-colors"
        >
          <Settings className="w-3.5 h-3.5" />
        </button>

        <button
          type="button"
          onClick={onRetryConnection}
          title="Click to check backend connection"
          data-testid="backend-status-badge"
          className={`inline-flex items-center gap-1.5 px-2 py-1 rounded text-[11px] font-medium border transition-colors ${connectionState === "connected"
            ? "bg-emerald-950/40 text-emerald-300 border-emerald-800/60"
            : connectionState === "connecting"
              ? "bg-amber-950/40 text-amber-300 border-amber-800/60"
              : "bg-rose-950/40 text-rose-300 border-rose-800/60"
            }`}
        >
          {connectionState === "connected" ? (
            <Wifi className="w-3 h-3" />
          ) : (
            <WifiOff className="w-3 h-3" />
          )}
          <span>
            {connectionState === "connected"
              ? "Backend Online"
              : connectionState === "connecting"
                ? "Connecting..."
                : "Disconnected"}
          </span>
        </button>
      </div>
    </header>
  );
}
