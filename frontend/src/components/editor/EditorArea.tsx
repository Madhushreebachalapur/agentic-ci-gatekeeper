import Editor, { type OnMount } from "@monaco-editor/react";
import {
  AlertTriangle,
  Code2,
  FolderOpen,
  Loader2,
  Save,
  X,
} from "lucide-react";
import { useEffect, useRef } from "react";
import type { IdeSettings, OpenEditorTab, ProjectMetadata } from "../../types/ide";
import { getFileIconSpec } from "../../utils/fileIcons";
import { formatBytes } from "../../utils/formatters";

interface EditorAreaProps {
  project: ProjectMetadata | null;
  tabs: OpenEditorTab[];
  activeTab: OpenEditorTab | null;
  settings: IdeSettings;
  editorError: string | null;
  loadingPath: string | null;
  revealLineTarget?: { path: string; line: number; nonce: number } | null;
  onSelectTab: (path: string) => void;
  onCloseTab: (path: string) => void;
  onChangeContent: (path: string, content: string) => void;
  onSaveTab: (path: string) => void;
  onDismissError: () => void;
  onOpenProjectClick: () => void;
}

export function EditorArea({
  project,
  tabs,
  activeTab,
  settings,
  editorError,
  loadingPath,
  revealLineTarget,
  onSelectTab,
  onCloseTab,
  onChangeContent,
  onSaveTab,
  onDismissError,
  onOpenProjectClick,
}: EditorAreaProps) {
  const activePathRef = useRef<string | null>(null);
  activePathRef.current = activeTab?.path ?? null;

  const editorInstanceRef = useRef<Parameters<OnMount>[0] | null>(null);

  const onSaveRef = useRef(onSaveTab);
  onSaveRef.current = onSaveTab;

  // Global Ctrl/Cmd+S shortcut fallback
  useEffect(() => {
    const handler = (event: KeyboardEvent) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "s") {
        event.preventDefault();
        if (activePathRef.current) {
          onSaveRef.current(activePathRef.current);
        }
      }
    };
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, []);

  useEffect(() => {
    if (
      revealLineTarget &&
      activeTab?.path === revealLineTarget.path &&
      editorInstanceRef.current
    ) {
      editorInstanceRef.current.revealLineInCenter(revealLineTarget.line);
      editorInstanceRef.current.setPosition({
        lineNumber: revealLineTarget.line,
        column: 1,
      });
    }
  }, [activeTab?.path, revealLineTarget]);

  const handleEditorMount: OnMount = (editor, monaco) => {
    editorInstanceRef.current = editor;
    monaco.editor.defineTheme("gatekeeper-slate", {
      base: "vs-dark",
      inherit: true,
      rules: [],
      colors: {
        "editor.background": "#11141c",
        "editorLineNumber.foreground": "#475569",
        "editorLineNumber.activeForeground": "#94a3b8",
        "editor.lineHighlightBackground": "#191e2b",
        "editorCursor.foreground": "#60a5fa",
      },
    });
    monaco.editor.setTheme("gatekeeper-slate");

    editor.addCommand(monaco.KeyMod.CtrlCmd | monaco.KeyCode.KeyS, () => {
      if (activePathRef.current) {
        onSaveRef.current(activePathRef.current);
      }
    });
  };

  return (
    <div className="flex flex-col flex-1 min-h-0 min-w-0 bg-[#11141c]">
      {/* Tab Bar */}
      <div
        className="h-9 bg-[#151821] border-b border-[#272d3b] flex items-center overflow-x-auto shrink-0"
        data-testid="editor-tabs"
      >
        {tabs.map((tab) => {
          const isActive = activeTab?.path === tab.path;
          const { Icon, className: iconColor } = getFileIconSpec(tab.name);
          return (
            <div
              key={tab.path}
              data-tab-path={tab.path}
              onClick={() => onSelectTab(tab.path)}
              className={`group h-full flex items-center gap-1.5 px-3 border-r border-[#232836] cursor-pointer text-xs select-none shrink-0 max-w-[200px] ${isActive
                ? "bg-[#11141c] text-slate-100 border-t-2 border-t-blue-500"
                : "bg-[#151821] text-slate-400 hover:bg-[#191d27] hover:text-slate-200"
                }`}
              title={tab.path}
            >
              <Icon className={`w-3.5 h-3.5 shrink-0 ${iconColor}`} />
              <span className="truncate">{tab.name}</span>
              {tab.isDirty && (
                <span
                  className="w-2 h-2 rounded-full bg-amber-400 shrink-0"
                  title="Unsaved changes"
                  data-testid={`dirty-indicator-${tab.path}`}
                />
              )}
              <button
                type="button"
                onClick={(e) => {
                  e.stopPropagation();
                  onCloseTab(tab.path);
                }}
                aria-label={`Close ${tab.name}`}
                className="p-0.5 rounded hover:bg-[#2a3142] text-slate-500 hover:text-slate-200 ml-0.5"
              >
                <X className="w-3 h-3" />
              </button>
            </div>
          );
        })}
      </div>

      {/* Error Banner */}
      {editorError && (
        <div
          data-testid="editor-error-banner"
          className="px-3 py-2 bg-rose-950/60 border-b border-rose-800/70 text-xs text-rose-200 flex items-center justify-between gap-2 shrink-0"
        >
          <div className="flex items-center gap-2 min-w-0">
            <AlertTriangle className="w-4 h-4 text-rose-400 shrink-0" />
            <span className="truncate">{editorError}</span>
          </div>
          <button
            type="button"
            onClick={onDismissError}
            className="text-rose-300 hover:text-white p-0.5"
          >
            <X className="w-3.5 h-3.5" />
          </button>
        </div>
      )}

      {/* Breadcrumb + Save Bar */}
      {activeTab && (
        <div className="h-7 px-3 bg-[#131720] border-b border-[#222735] flex items-center justify-between gap-2 text-[11px] text-slate-400 shrink-0">
          <div className="flex items-center gap-2 min-w-0 font-mono truncate">
            <span className="text-slate-300 truncate">{activeTab.path}</span>
            <span className="text-slate-600">•</span>
            <span>{activeTab.language}</span>
            <span className="text-slate-600">•</span>
            <span>{formatBytes(activeTab.sizeBytes)}</span>
            <span className="text-slate-600">•</span>
            <span>{activeTab.lineCount} lines</span>
          </div>
          <button
            type="button"
            onClick={() => onSaveTab(activeTab.path)}
            disabled={!activeTab.isDirty || activeTab.isSaving}
            data-testid="save-file-btn"
            className={`inline-flex items-center gap-1 px-2 py-0.5 rounded text-[11px] font-medium transition-colors shrink-0 ${activeTab.isDirty
              ? "bg-blue-600 hover:bg-blue-500 text-white"
              : "bg-[#1a1f2b] text-slate-500 cursor-not-allowed"
              }`}
          >
            {activeTab.isSaving ? (
              <Loader2 className="w-3 h-3 animate-spin" />
            ) : (
              <Save className="w-3 h-3" />
            )}
            <span>{activeTab.isSaving ? "Saving..." : "Save (Ctrl+S)"}</span>
          </button>
        </div>
      )}

      {/* Editor Body / Empty / Loading State */}
      <div className="flex-1 min-h-0 relative">
        {loadingPath && (
          <div className="absolute inset-0 z-10 bg-[#11141c]/80 flex items-center justify-center gap-2 text-xs text-slate-300">
            <Loader2 className="w-4 h-4 animate-spin text-blue-400" />
            Loading {loadingPath}...
          </div>
        )}

        {activeTab ? (
          <Editor
            height="100%"
            path={activeTab.path}
            language={activeTab.language}
            value={activeTab.content}
            theme="gatekeeper-slate"
            onMount={handleEditorMount}
            onChange={(val) => onChangeContent(activeTab.path, val ?? "")}
            options={{
              fontSize: settings.fontSize,
              tabSize: settings.tabSize,
              wordWrap: settings.wordWrap,
              minimap: { enabled: settings.minimap },
              lineNumbers: "on",
              scrollBeyondLastLine: false,
              automaticLayout: true,
              renderWhitespace: "selection",
              fontFamily:
                "JetBrains Mono, Fira Code, Cascadia Code, Consolas, monospace",
              padding: { top: 10 },
            }}
          />
        ) : (
          <div className="h-full flex flex-col items-center justify-center p-6 text-center select-none">
            <Code2 className="w-10 h-10 text-slate-600 mb-3" />
            <h2 className="text-sm font-medium text-slate-300 mb-1">
              {project
                ? `Workspace ready: ${project.name}`
                : "Agentic CI Gatekeeper IDE"}
            </h2>
            <p className="text-xs text-slate-500 max-w-md mb-4">
              {project
                ? "Select any text file from the Project Explorer on the left to inspect or edit it."
                : "Open a local project directory to browse files, edit code, and inspect Git status."}
            </p>
            {!project && (
              <button
                type="button"
                onClick={onOpenProjectClick}
                className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded bg-blue-600 hover:bg-blue-500 text-white text-xs font-medium transition-colors"
              >
                <FolderOpen className="w-3.5 h-3.5" />
                Open Local Project
              </button>
            )}
            <div className="mt-6 grid grid-cols-2 gap-x-6 gap-y-1.5 text-[11px] text-slate-500 font-mono">
              <span>Save active file</span>
              <span className="text-slate-400">Ctrl/Cmd + S</span>
              <span>Sandbox terminal help</span>
              <span className="text-slate-400">Type &apos;help&apos;</span>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}

