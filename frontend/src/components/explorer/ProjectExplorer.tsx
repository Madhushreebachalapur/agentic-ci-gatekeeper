import {
  ChevronDown,
  ChevronRight,
  Folder,
  FolderOpen,
  FolderPlus,
  Loader2,
  Minimize2,
  RefreshCw,
} from "lucide-react";
import { useEffect, useState } from "react";
import type {
  FileTreeNode,
  GitFileChange,
  ProjectMetadata,
  ProjectTreeResponse,
} from "../../types/ide";
import { getFileIconSpec } from "../../utils/fileIcons";

interface ProjectExplorerProps {
  project: ProjectMetadata | null;
  treeData: ProjectTreeResponse | null;
  loading: boolean;
  error: string | null;
  activeFilePath: string | null;
  dirtyPaths: Set<string>;
  gitFilesMap: Map<string, GitFileChange>;
  onSelectFile: (relPath: string) => void;
  onRefresh: () => void;
  onOpenProjectClick: () => void;
}

export function ProjectExplorer({
  project,
  treeData,
  loading,
  error,
  activeFilePath,
  dirtyPaths,
  gitFilesMap,
  onSelectFile,
  onRefresh,
  onOpenProjectClick,
}: ProjectExplorerProps) {
  const [expandedDirs, setExpandedDirs] = useState<Set<string>>(new Set());

  // Expand top-level directories cleanly when a new project loads
  useEffect(() => {
    if (!treeData) {
      setExpandedDirs(new Set());
      return;
    }
    const topDirs = treeData.tree
      .filter((node) => node.node_type === "directory")
      .slice(0, 3)
      .map((node) => node.path);
    setExpandedDirs(new Set(topDirs));
  }, [treeData?.project_root]);

  const toggleDir = (path: string) => {
    setExpandedDirs((prev) => {
      const next = new Set(prev);
      if (next.has(path)) {
        next.delete(path);
      } else {
        next.add(path);
      }
      return next;
    });
  };

  const collapseAll = () => setExpandedDirs(new Set());

  if (!project) {
    return (
      <div className="p-4 text-xs text-slate-400 flex flex-col items-start gap-3">
        <p className="leading-relaxed">
          No local project directory is open. Open a repository or folder to
          browse and edit files.
        </p>
        <button
          type="button"
          onClick={onOpenProjectClick}
          className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded bg-blue-600 hover:bg-blue-500 text-white font-medium text-xs transition-colors"
        >
          <FolderPlus className="w-3.5 h-3.5" />
          Open Project
        </button>
      </div>
    );
  }

  return (
    <div className="flex flex-col h-full min-h-0">
      <div className="px-2.5 py-1.5 border-b border-[#232836] flex items-center justify-between gap-2 shrink-0">
        <span
          className="text-[11px] font-semibold uppercase tracking-wider text-slate-400 truncate"
          title={project.root_path}
        >
          {project.name}
        </span>
        <div className="flex items-center gap-1">
          <button
            type="button"
            onClick={collapseAll}
            title="Collapse all folders"
            className="p-1 rounded hover:bg-[#232836] text-slate-400 hover:text-slate-200"
          >
            <Minimize2 className="w-3.5 h-3.5" />
          </button>
          <button
            type="button"
            onClick={onRefresh}
            title="Refresh file tree"
            data-testid="refresh-tree-btn"
            className="p-1 rounded hover:bg-[#232836] text-slate-400 hover:text-slate-200"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} />
          </button>
        </div>
      </div>

      {error && (
        <div className="m-2 p-2 rounded bg-rose-950/50 border border-rose-800/70 text-[11px] text-rose-200">
          {error}
        </div>
      )}

      {loading && !treeData ? (
        <div className="p-4 flex items-center gap-2 text-xs text-slate-400">
          <Loader2 className="w-3.5 h-3.5 animate-spin" />
          Loading directory tree...
        </div>
      ) : treeData && treeData.tree.length === 0 ? (
        <div className="p-4 text-xs text-slate-500">
          Directory is empty (or contains only ignored folders).
        </div>
      ) : (
        <div className="flex-1 overflow-y-auto py-1" data-testid="file-tree">
          {treeData?.tree.map((node) => (
            <TreeNodeRow
              key={node.path}
              node={node}
              depth={0}
              expandedDirs={expandedDirs}
              activeFilePath={activeFilePath}
              dirtyPaths={dirtyPaths}
              gitFilesMap={gitFilesMap}
              onToggleDir={toggleDir}
              onSelectFile={onSelectFile}
            />
          ))}
          {treeData?.truncated && (
            <div className="px-3 py-2 text-[11px] text-amber-300/80 border-t border-[#232836] mt-1">
              Tree truncated at {treeData.total_entries} entries.
            </div>
          )}
        </div>
      )}
    </div>
  );
}

interface TreeNodeRowProps {
  node: FileTreeNode;
  depth: number;
  expandedDirs: Set<string>;
  activeFilePath: string | null;
  dirtyPaths: Set<string>;
  gitFilesMap: Map<string, GitFileChange>;
  onToggleDir: (path: string) => void;
  onSelectFile: (path: string) => void;
}

function TreeNodeRow({
  node,
  depth,
  expandedDirs,
  activeFilePath,
  dirtyPaths,
  gitFilesMap,
  onToggleDir,
  onSelectFile,
}: TreeNodeRowProps) {
  const isDir = node.node_type === "directory";
  const isExpanded = isDir && expandedDirs.has(node.path);
  const isSelected = !isDir && activeFilePath === node.path;
  const isDirty = !isDir && dirtyPaths.has(node.path);
  const gitChange = !isDir ? gitFilesMap.get(node.path) : undefined;
  const { Icon, className: iconColor } = getFileIconSpec(node.name);

  const paddingLeft = 8 + depth * 14;

  const gitBadge =
    gitChange?.status_label === "untracked"
      ? { text: "U", color: "text-emerald-400" }
      : gitChange?.status_label === "modified"
        ? { text: "M", color: "text-amber-400" }
        : gitChange?.status_label === "added"
          ? { text: "A", color: "text-emerald-400" }
          : gitChange?.status_label === "deleted"
            ? { text: "D", color: "text-rose-400" }
            : null;

  return (
    <div>
      <button
        type="button"
        onClick={() => (isDir ? onToggleDir(node.path) : onSelectFile(node.path))}
        data-tree-path={node.path}
        style={{ paddingLeft: `${paddingLeft}px` }}
        className={`w-full pr-2 py-1 flex items-center gap-1.5 text-left text-xs transition-colors ${isSelected
            ? "bg-[#253147] text-slate-100"
            : "text-slate-300 hover:bg-[#1e2330]"
          }`}
      >
        {isDir ? (
          <>
            {isExpanded ? (
              <ChevronDown className="w-3.5 h-3.5 text-slate-400 shrink-0" />
            ) : (
              <ChevronRight className="w-3.5 h-3.5 text-slate-400 shrink-0" />
            )}
            {isExpanded ? (
              <FolderOpen className="w-3.5 h-3.5 text-amber-400/90 shrink-0" />
            ) : (
              <Folder className="w-3.5 h-3.5 text-amber-400/90 shrink-0" />
            )}
          </>
        ) : (
          <>
            <span className="w-3.5 shrink-0" />
            <Icon className={`w-3.5 h-3.5 shrink-0 ${iconColor}`} />
          </>
        )}

        <span className="truncate flex-1">{node.name}</span>

        {isDirty && (
          <span
            className="w-1.5 h-1.5 rounded-full bg-amber-400 shrink-0"
            title="Unsaved changes in editor"
          />
        )}
        {gitBadge && (
          <span
            className={`text-[10px] font-mono font-semibold shrink-0 ${gitBadge.color}`}
            title={`Git: ${gitChange?.status_label}`}
          >
            {gitBadge.text}
          </span>
        )}
      </button>

      {isDir && isExpanded && node.children && (
        <div>
          {node.children.map((child) => (
            <TreeNodeRow
              key={child.path}
              node={child}
              depth={depth + 1}
              expandedDirs={expandedDirs}
              activeFilePath={activeFilePath}
              dirtyPaths={dirtyPaths}
              gitFilesMap={gitFilesMap}
              onToggleDir={onToggleDir}
              onSelectFile={onSelectFile}
            />
          ))}
        </div>
      )}
    </div>
  );
}

