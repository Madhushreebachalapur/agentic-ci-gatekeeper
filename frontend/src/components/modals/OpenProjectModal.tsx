import {
  ArrowUp,
  Folder,
  FolderOpen,
  History,
  Loader2,
  X,
} from "lucide-react";
import { useEffect, useState } from "react";
import { ApiClientError, IdeApiClient } from "../../services/apiClient";
import type {
  BrowseDirectoriesResponse,
  ProjectMetadata,
} from "../../types/ide";

interface OpenProjectModalProps {
  open: boolean;
  api: IdeApiClient;
  recentProjects: ProjectMetadata[];
  onClose: () => void;
  onOpenProject: (path: string) => Promise<ProjectMetadata>;
}

export function OpenProjectModal({
  open,
  api,
  recentProjects,
  onClose,
  onOpenProject,
}: OpenProjectModalProps) {
  const [pathInput, setPathInput] = useState("");
  const [browseState, setBrowseState] =
    useState<BrowseDirectoriesResponse | null>(null);
  const [browsing, setBrowsing] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadDirectory = async (targetPath?: string) => {
    setBrowsing(true);
    setError(null);
    try {
      const res = await api.browseDirectories(targetPath);
      setBrowseState(res);
      setPathInput(res.current_path);
    } catch (err) {
      setError(
        err instanceof ApiClientError
          ? err.message
          : "Unable to browse directories."
      );
    } finally {
      setBrowsing(false);
    }
  };

  useEffect(() => {
    if (open) {
      setError(null);
      void loadDirectory();
    }
  }, [open]);

  if (!open) return null;

  const handleSubmit = async (targetPath: string) => {
    const trimmed = targetPath.trim();
    if (!trimmed) {
      setError("Please enter or select a local project directory path.");
      return;
    }
    setSubmitting(true);
    setError(null);
    try {
      await onOpenProject(trimmed);
      onClose();
    } catch (err) {
      setError(
        err instanceof ApiClientError
          ? err.message
          : "Failed to open project directory."
      );
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 bg-black/70 flex items-center justify-center p-4"
      data-testid="open-project-modal"
    >
      <div className="w-full max-w-2xl bg-[#151821] border border-[#2d3548] rounded-md shadow-2xl flex flex-col max-h-[85vh]">
        <div className="px-4 py-3 border-b border-[#272d3b] flex items-center justify-between">
          <div className="flex items-center gap-2">
            <FolderOpen className="w-4 h-4 text-blue-400" />
            <h2 className="text-sm font-semibold text-slate-100">
              Open Local Project
            </h2>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1 rounded hover:bg-[#232836] text-slate-400 hover:text-slate-200"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="p-4 space-y-4 overflow-y-auto">
          {/* Direct Path Form */}
          <form
            onSubmit={(e) => {
              e.preventDefault();
              void handleSubmit(pathInput);
            }}
            className="space-y-1.5"
          >
            <label className="block text-xs font-medium text-slate-300">
              Project Directory Path
            </label>
            <div className="flex gap-2">
              <input
                type="text"
                value={pathInput}
                onChange={(e) => setPathInput(e.target.value)}
                placeholder="C:\path\to\your\repository"
                data-testid="project-path-input"
                className="flex-1 px-3 py-1.5 rounded bg-[#0f1117] border border-[#2d3548] focus:border-blue-500 outline-none text-xs font-mono text-slate-100"
              />
              <button
                type="submit"
                disabled={submitting}
                data-testid="confirm-open-project-btn"
                className="px-3 py-1.5 rounded bg-blue-600 hover:bg-blue-500 disabled:opacity-60 text-white text-xs font-medium inline-flex items-center gap-1.5 shrink-0"
              >
                {submitting && <Loader2 className="w-3.5 h-3.5 animate-spin" />}
                Open Folder
              </button>
            </div>
          </form>

          {error && (
            <div
              data-testid="open-project-error"
              className="p-2.5 rounded bg-rose-950/60 border border-rose-800/70 text-xs text-rose-200"
            >
              {error}
            </div>
          )}

          {/* Directory Browser */}
          <div className="border border-[#272d3b] rounded bg-[#10131b]">
            <div className="px-3 py-2 border-b border-[#232836] flex items-center justify-between gap-2">
              <div className="flex items-center gap-2 min-w-0">
                <button
                  type="button"
                  disabled={!browseState?.parent_path || browsing}
                  onClick={() =>
                    browseState?.parent_path &&
                    void loadDirectory(browseState.parent_path)
                  }
                  className="p-1 rounded bg-[#191d27] hover:bg-[#232836] disabled:opacity-40 text-slate-300"
                  title="Go to parent directory"
                >
                  <ArrowUp className="w-3.5 h-3.5" />
                </button>
                <span className="text-[11px] font-mono text-slate-300 truncate">
                  {browseState?.current_path ?? "Loading..."}
                </span>
              </div>
              {browseState?.roots && browseState.roots.length > 1 && (
                <div className="flex items-center gap-1 shrink-0">
                  {browseState.roots.map((root) => (
                    <button
                      key={root}
                      type="button"
                      onClick={() => void loadDirectory(root)}
                      className="px-1.5 py-0.5 rounded bg-[#1b202c] hover:bg-[#272e3f] text-[10px] font-mono text-slate-300"
                    >
                      {root}
                    </button>
                  ))}
                </div>
              )}
            </div>

            <div className="max-h-48 overflow-y-auto divide-y divide-[#1a1f2b]">
              {browsing ? (
                <div className="p-3 flex items-center gap-2 text-xs text-slate-400">
                  <Loader2 className="w-3.5 h-3.5 animate-spin" />
                  Reading folders...
                </div>
              ) : browseState && browseState.directories.length > 0 ? (
                browseState.directories.map((dir) => (
                  <div
                    key={dir.path}
                    className="px-3 py-1.5 flex items-center justify-between hover:bg-[#191d27] text-xs"
                  >
                    <button
                      type="button"
                      onClick={() => void loadDirectory(dir.path)}
                      className="flex items-center gap-2 text-slate-200 truncate flex-1 text-left"
                    >
                      <Folder className="w-3.5 h-3.5 text-amber-400 shrink-0" />
                      <span className="truncate">{dir.name}</span>
                    </button>
                    <button
                      type="button"
                      onClick={() => void handleSubmit(dir.path)}
                      className="text-[11px] px-2 py-0.5 rounded bg-[#222836] hover:bg-blue-600 text-slate-300 hover:text-white transition-colors shrink-0"
                    >
                      Select
                    </button>
                  </div>
                ))
              ) : (
                <div className="p-3 text-xs text-slate-500">
                  No subdirectories found in this folder.
                </div>
              )}
            </div>
          </div>

          {/* Recent Projects */}
          {recentProjects.length > 0 && (
            <div className="space-y-1.5">
              <div className="flex items-center gap-1.5 text-xs font-medium text-slate-400">
                <History className="w-3.5 h-3.5" />
                <span>Recent Projects</span>
              </div>
              <div className="space-y-1">
                {recentProjects.map((proj) => (
                  <button
                    key={proj.id}
                    type="button"
                    onClick={() => void handleSubmit(proj.root_path)}
                    className="w-full px-3 py-1.5 rounded bg-[#10131b] hover:bg-[#1b202d] border border-[#232836] flex items-center justify-between text-left text-xs"
                  >
                    <span className="font-medium text-slate-200">{proj.name}</span>
                    <span className="font-mono text-[11px] text-slate-500 truncate max-w-[360px]">
                      {proj.root_path}
                    </span>
                  </button>
                ))}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

