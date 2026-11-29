import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ApiClientError, IdeApiClient } from "../services/apiClient";
import type {
  AgentSystemStatusResponse,
  AnalysisScope,
  BackendConnectionState,
  ChangeDetectionResponse,
  ContextPack,
  FileStructureResponse,
  GitDiffResponse,
  GitStatusResponse,
  HealthResponse,
  IdeSettings,
  OpenEditorTab,
  OutputLogEntry,
  OutputLogLevel,
  ProjectMetadata,
  ProjectTreeResponse,
  RepoScanSummary,
  RightPanelTab,
  SymbolDetailResponse,
  AnalysisRunResponse,
} from "../types/ide";
import { getDefaultSettings } from "../utils/formatters";
import { useBackendSocket } from "./useBackendSocket";

const SETTINGS_STORAGE_KEY = "gatekeeper_ide_settings_v1";

function loadStoredSettings(): IdeSettings {
  const defaults = getDefaultSettings();
  try {
    const raw = localStorage.getItem(SETTINGS_STORAGE_KEY);
    if (!raw) return defaults;
    return { ...defaults, ...(JSON.parse(raw) as Partial<IdeSettings>) };
  } catch {
    return defaults;
  }
}

export function useIdeWorkspace() {
  const [settings, setSettings] = useState<IdeSettings>(loadStoredSettings);
  const api = useMemo(
    () => new IdeApiClient(settings.apiBaseUrl),
    [settings.apiBaseUrl]
  );

  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [restConnected, setRestConnected] =
    useState<BackendConnectionState>("connecting");

  const [project, setProject] = useState<ProjectMetadata | null>(null);
  const [recentProjects, setRecentProjects] = useState<ProjectMetadata[]>([]);
  const [treeData, setTreeData] = useState<ProjectTreeResponse | null>(null);
  const [treeLoading, setTreeLoading] = useState(false);
  const [treeError, setTreeError] = useState<string | null>(null);

  const [gitStatus, setGitStatus] = useState<GitStatusResponse | null>(null);
  const [gitLoading, setGitLoading] = useState(false);
  const [gitError, setGitError] = useState<string | null>(null);

  const [tabs, setTabs] = useState<OpenEditorTab[]>([]);
  const [activeTabPath, setActiveTabPath] = useState<string | null>(null);
  const [editorError, setEditorError] = useState<string | null>(null);
  const [fileLoadingPath, setFileLoadingPath] = useState<string | null>(null);
  const [revealLineTarget, setRevealLineTarget] = useState<{
    path: string;
    line: number;
    nonce: number;
  } | null>(null);

  const [agentStatus, setAgentStatus] =
    useState<AgentSystemStatusResponse | null>(null);
  const [outputLogs, setOutputLogs] = useState<OutputLogEntry[]>([]);

  // Phase 2 State
  const [analysisScope, setAnalysisScope] =
    useState<AnalysisScope>("modified_files");
  const [changeDetection, setChangeDetection] =
    useState<ChangeDetectionResponse | null>(null);
  const [changesLoading, setChangesLoading] = useState(false);

  const [repoSummary, setRepoSummary] = useState<RepoScanSummary | null>(null);
  const [scanLoading, setScanLoading] = useState(false);
  const [scanError, setScanError] = useState<string | null>(null);

  const [fileStructure, setFileStructure] =
    useState<FileStructureResponse | null>(null);
  const [structureLoading, setStructureLoading] = useState(false);

  const [symbolDetail, setSymbolDetail] =
    useState<SymbolDetailResponse | null>(null);
  const [symbolDetailLoading, setSymbolDetailLoading] = useState(false);

  const [contextPack, setContextPack] = useState<ContextPack | null>(null);
  const [packLoading, setPackLoading] = useState(false);
  const [packError, setPackError] = useState<string | null>(null);

  // Phase 3 State
  const [analysisRun, setAnalysisRun] = useState<AnalysisRunResponse | null>(null);
  const [analysisLoading, setAnalysisLoading] = useState(false);
  const [analysisError, setAnalysisError] = useState<string | null>(null);

  const [rightPanelTab, setRightPanelTab] = useState<RightPanelTab>("agents");

  const [diffViewer, setDiffViewer] = useState<{
    open: boolean;
    loading: boolean;
    error: string | null;
    data: GitDiffResponse | null;
  }>({ open: false, loading: false, error: null, data: null });

  const logCounter = useRef(0);
  const appendLog = useCallback(
    (level: OutputLogLevel, source: string, message: string) => {
      logCounter.current += 1;
      const entry: OutputLogEntry = {
        id: `${Date.now()}-${logCounter.current}`,
        timestamp: new Date().toISOString(),
        level,
        source,
        message,
      };
      setOutputLogs((prev) => [...prev.slice(-199), entry]);
    },
    []
  );

  const dirtyPathsList = useMemo(
    () => tabs.filter((t) => t.isDirty).map((t) => t.path),
    [tabs]
  );

  const dirtyContentsMap = useMemo(() => {
    const map: Record<string, string> = {};
    for (const t of tabs) {
      if (t.isDirty) map[t.path] = t.content;
    }
    return map;
  }, [tabs]);

  const refreshChangeDetection = useCallback(
    async (
      overrideScope?: AnalysisScope,
      overrideCurrentFile?: string | null,
      overrideUnsaved?: string[]
    ) => {
      setChangesLoading(true);
      try {
        const res = await api.detectChanges(
          overrideScope ?? analysisScope,
          overrideCurrentFile !== undefined ? overrideCurrentFile : activeTabPath,
          overrideUnsaved ?? dirtyPathsList
        );
        setChangeDetection(res);
        return res;
      } catch (err) {
        const msg =
          err instanceof ApiClientError
            ? err.message
            : "Failed to detect repository changes.";
        appendLog("error", "Changes", msg);
        return null;
      } finally {
        setChangesLoading(false);
      }
    },
    [activeTabPath, analysisScope, api, appendLog, dirtyPathsList]
  );

  const refreshFileStructure = useCallback(
    async (relPath: string | null) => {
      if (!relPath) {
        setFileStructure(null);
        setSymbolDetail(null);
        return;
      }
      setStructureLoading(true);
      try {
        const struct = await api.getFileStructure(relPath);
        setFileStructure(struct);
      } catch (err) {
        const msg =
          err instanceof ApiClientError
            ? err.message
            : `Failed to inspect AST structure for '${relPath}'.`;
        appendLog("warn", "AST", msg);
        setFileStructure(null);
      } finally {
        setStructureLoading(false);
      }
    },
    [api, appendLog]
  );

  const activeTabPathRef = useRef<string | null>(null);
  activeTabPathRef.current = activeTabPath;

  const wsState = useBackendSocket(settings.wsUrl, (payload) => {
    if (payload.type === "connection_status" && payload.message) {
      appendLog("info", "WebSocket", payload.message);
      return;
    }
    if (payload.type === "agent_stage_update" && payload.stage_id === "repository_context") {
      const nextState = payload.state ?? "idle";
      setAgentStatus((prev) =>
        prev
          ? {
              ...prev,
              stages: prev.stages.map((st) =>
                st.id === "repository_context"
                  ? {
                      ...st,
                      status: nextState,
                      progress_percent: payload.progress_percent ?? st.progress_percent,
                      status_message: payload.current_step ?? st.status_message,
                      stats: payload.summary_stats ?? st.stats,
                    }
                  : st
              ),
            }
          : prev
      );

      if (nextState === "completed") {
        setScanLoading(false);
        void (async () => {
          try {
            const summary = await api.getContextSummary();
            setRepoSummary(summary);
            appendLog(
              "success",
              "Context",
              `Scan completed: ${summary.analyzed_source_files} files, ${summary.total_functions} functions, ${summary.total_classes} classes.`
            );
            await refreshChangeDetection();
            if (activeTabPathRef.current) {
              await refreshFileStructure(activeTabPathRef.current);
            }
          } catch {
            // Handled by explicit callers
          }
        })();
      } else if (nextState === "failed") {
        setScanLoading(false);
        setScanError(payload.error || "Repository scan failed.");
        appendLog("error", "Context", payload.error || "Repository scan failed.");
      }
    }

    // Phase 3 WebSocket Events
    if (payload.type === "analysis_started") {
      appendLog("info", "Analysis", `Logic bug analysis started for scope '${payload.scope}'.`);
      setAnalysisLoading(true);
      setAnalysisError(null);
    } else if (payload.type === "agent_started") {
      const stageId = payload.stage_id;
      appendLog("info", "Agent", `Started: ${payload.agent_name || stageId}`);
      setAgentStatus((prev) =>
        prev
          ? {
              ...prev,
              stages: prev.stages.map((st) =>
                st.id === stageId
                  ? { ...st, status: "analyzing", status_message: "Running..." }
                  : st
              ),
            }
          : prev
      );
    } else if (payload.type === "agent_completed") {
      const stageId = payload.stage_id;
      appendLog("success", "Agent", `Completed: ${stageId} (${payload.duration_ms ?? 0}ms)`);
      setAgentStatus((prev) =>
        prev
          ? {
              ...prev,
              stages: prev.stages.map((st) =>
                st.id === stageId
                  ? { ...st, status: "completed", status_message: `Done in ${payload.duration_ms ?? 0}ms` }
                  : st
              ),
            }
          : prev
      );
    } else if (payload.type === "agent_failed") {
      const stageId = payload.stage_id;
      appendLog("error", "Agent", `Failed: ${stageId} - ${payload.error}`);
      setAgentStatus((prev) =>
        prev
          ? {
              ...prev,
              stages: prev.stages.map((st) =>
                st.id === stageId
                  ? { ...st, status: "failed", status_message: String(payload.error || "Failed") }
                  : st
              ),
            }
          : prev
      );
    } else if (payload.type === "finding_accepted") {
      appendLog(
        "warn",
        "Finding",
        `[${payload.severity}] ${payload.title} at ${payload.file_path}:${payload.line_start ?? "?"}`
      );
    } else if (payload.type === "finding_rejected") {
      appendLog("info", "Reviewer", `Rejected finding '${payload.title}': ${payload.reason}`);
    } else if (payload.type === "analysis_completed") {
      setAnalysisLoading(false);
      appendLog("success", "Analysis", `Analysis complete. Findings detected: ${payload.findings_count}`);
      const completedRunId = payload.run_id;
      if (completedRunId) {
        void (async () => {
          try {
            const fullRun = await api.getAnalysisRun(completedRunId);
            setAnalysisRun(fullRun);
          } catch {
            // Handled
          }
        })();
      }
    } else if (payload.type === "analysis_failed") {
      setAnalysisLoading(false);
      setAnalysisError("Analysis pipeline failed.");
      appendLog("error", "Analysis", "Analysis pipeline failed.");
    }
  });

  const refreshGitStatus = useCallback(async () => {
    setGitLoading(true);
    setGitError(null);
    try {
      const status = await api.getGitStatus();
      setGitStatus(status);
      if (status.is_git_repo) {
        setProject((prev) =>
          prev
            ? {
                ...prev,
                is_git_repo: true,
                git_branch: status.branch,
              }
            : prev
        );
      }
    } catch (err) {
      const msg =
        err instanceof ApiClientError ? err.message : "Failed to inspect Git status.";
      setGitError(msg);
      appendLog("error", "Git", msg);
    } finally {
      setGitLoading(false);
    }
  }, [api, appendLog]);

  const refreshProjectTree = useCallback(async () => {
    setTreeLoading(true);
    setTreeError(null);
    try {
      const tree = await api.getProjectTree();
      setTreeData(tree);
    } catch (err) {
      const msg =
        err instanceof ApiClientError ? err.message : "Failed to load file tree.";
      setTreeError(msg);
      appendLog("error", "Explorer", msg);
    } finally {
      setTreeLoading(false);
    }
  }, [api, appendLog]);

  const refreshAllProjectData = useCallback(async () => {
    await Promise.all([
      refreshProjectTree(),
      refreshGitStatus(),
      refreshChangeDetection(),
    ]);
  }, [refreshChangeDetection, refreshGitStatus, refreshProjectTree]);

  const bootstrap = useCallback(async () => {
    setRestConnected("connecting");
    try {
      const [healthRes, recentRes, agentsRes] = await Promise.all([
        api.getHealth(),
        api.getRecentProjects(),
        api.getAgentStatus(),
      ]);
      setHealth(healthRes);
      setRestConnected("connected");
      setRecentProjects(recentRes.recent_projects);
      setAgentStatus(agentsRes);
      appendLog(
        "success",
        "Backend",
        `Connected to ${healthRes.app_name} v${healthRes.version}.`
      );

      if (recentRes.active_project) {
        setProject(recentRes.active_project);
        appendLog(
          "info",
          "Project",
          `Restored active project '${recentRes.active_project.name}' (${recentRes.active_project.root_path}).`
        );
        await refreshAllProjectData();
      }
    } catch (err) {
      setRestConnected("disconnected");
      const msg =
        err instanceof ApiClientError
          ? err.message
          : "Backend connection failed.";
      appendLog("error", "Backend", msg);
    }
  }, [api, appendLog, refreshAllProjectData]);

  useEffect(() => {
    void bootstrap();
  }, [bootstrap]);

  // Periodic lightweight health check
  useEffect(() => {
    const timer = window.setInterval(async () => {
      try {
        const h = await api.getHealth();
        setHealth(h);
        setRestConnected("connected");
      } catch {
        setRestConnected("disconnected");
      }
    }, 15000);
    return () => window.clearInterval(timer);
  }, [api]);

  const runRepositoryScan = useCallback(
    async (force = true) => {
      if (!project) return;
      setScanLoading(true);
      setScanError(null);
      appendLog("info", "Context", "Starting repository scan & AST analysis...");
      try {
        const job = await api.triggerScan(force, false);
        const latestAgents = await api.getAgentStatus();
        setAgentStatus(latestAgents);

        const repoStage = latestAgents.stages.find(
          (st) => st.id === "repository_context"
        );
        const effectiveState = repoStage?.status ?? job.state;
        if (effectiveState === "completed") {
          const summary = await api.getContextSummary();
          setRepoSummary(summary);
          setScanLoading(false);
          await refreshChangeDetection();
          if (activeTabPath) {
            await refreshFileStructure(activeTabPath);
          }
        } else if (effectiveState === "failed") {
          setScanLoading(false);
          setScanError(repoStage?.status_message || "Repository scan failed.");
        }
      } catch (err) {
        setScanLoading(false);
        const msg =
          err instanceof ApiClientError ? err.message : "Repository scan failed.";
        setScanError(msg);
        appendLog("error", "Context", msg);
      }
    },
    [activeTabPath, api, appendLog, project, refreshChangeDetection, refreshFileStructure]
  );

  const openProject = useCallback(
    async (path: string) => {
      const meta = await api.openProject(path);
      setProject(meta);
      setTabs([]);
      setActiveTabPath(null);
      setEditorError(null);
      setTreeData(null);
      setGitStatus(null);
      setRepoSummary(null);
      setFileStructure(null);
      setSymbolDetail(null);
      setContextPack(null);
      setScanError(null);
      setPackError(null);
      appendLog("success", "Project", `Opened '${meta.name}' (${meta.root_path}).`);

      const [recentRes, agentsRes] = await Promise.all([
        api.getRecentProjects(),
        api.getAgentStatus(),
      ]);
      setRecentProjects(recentRes.recent_projects);
      setAgentStatus(agentsRes);
      await Promise.all([
        refreshProjectTree(),
        refreshGitStatus(),
        refreshChangeDetection(analysisScope, null, []),
      ]);
      return meta;
    },
    [analysisScope, api, appendLog, refreshChangeDetection, refreshGitStatus, refreshProjectTree]
  );

  const openFile = useCallback(
    async (relPath: string, revealLine?: number) => {
      const existing = tabs.find((t) => t.path === relPath);
      if (existing) {
        setActiveTabPath(relPath);
        setEditorError(null);
        if (revealLine) {
          setRevealLineTarget({ path: relPath, line: revealLine, nonce: Date.now() });
        }
        void refreshFileStructure(relPath);
        return;
      }

      setFileLoadingPath(relPath);
      setEditorError(null);
      try {
        const res = await api.readFile(relPath);
        const newTab: OpenEditorTab = {
          path: res.path,
          name: res.name,
          language: res.language,
          content: res.content,
          savedContent: res.content,
          isDirty: false,
          isSaving: false,
          sizeBytes: res.size_bytes,
          lineCount: res.line_count,
          modifiedAt: res.modified_at,
        };
        setTabs((prev) => [...prev, newTab]);
        setActiveTabPath(res.path);
        setSymbolDetail(null);
        if (revealLine) {
          setRevealLineTarget({ path: res.path, line: revealLine, nonce: Date.now() });
        }
        appendLog("info", "Editor", `Opened ${res.path} (${res.line_count} lines).`);
        void refreshFileStructure(res.path);
        if (analysisScope === "current_file") {
          void refreshChangeDetection("current_file", res.path);
        }
      } catch (err) {
        const msg =
          err instanceof ApiClientError
            ? `[${err.code}] ${err.message}`
            : `Failed to open '${relPath}'.`;
        setEditorError(msg);
        appendLog("error", "Editor", msg);
      } finally {
        setFileLoadingPath(null);
      }
    },
    [analysisScope, api, appendLog, refreshChangeDetection, refreshFileStructure, tabs]
  );

  const selectTab = useCallback(
    (path: string) => {
      setActiveTabPath(path);
      setSymbolDetail(null);
      void refreshFileStructure(path);
      if (analysisScope === "current_file") {
        void refreshChangeDetection("current_file", path);
      }
    },
    [analysisScope, refreshChangeDetection, refreshFileStructure]
  );

  const updateTabContent = useCallback((path: string, newContent: string) => {
    setTabs((prev) =>
      prev.map((tab) =>
        tab.path === path
          ? {
              ...tab,
              content: newContent,
              isDirty: newContent !== tab.savedContent,
              lineCount: newContent ? newContent.split("\n").length : 0,
            }
          : tab
      )
    );
  }, []);

  const saveTab = useCallback(
    async (path: string) => {
      const target = tabs.find((t) => t.path === path);
      if (!target || target.isSaving) return;

      setTabs((prev) =>
        prev.map((t) => (t.path === path ? { ...t, isSaving: true } : t))
      );
      setEditorError(null);
      try {
        const saved = await api.saveFile(target.path, target.content);
        const remainingDirty = tabs
          .filter((t) => t.path !== path && t.isDirty)
          .map((t) => t.path);

        setTabs((prev) =>
          prev.map((t) =>
            t.path === path
              ? {
                  ...t,
                  savedContent: target.content,
                  isDirty: false,
                  isSaving: false,
                  sizeBytes: saved.size_bytes,
                  lineCount: saved.line_count,
                  modifiedAt: saved.modified_at,
                }
              : t
          )
        );
        appendLog(
          "success",
          "Editor",
          `Saved ${target.path} (${saved.size_bytes} bytes).`
        );
        await Promise.all([
          refreshGitStatus(),
          refreshChangeDetection(analysisScope, activeTabPath, remainingDirty),
        ]);
        // Re-scan if repo was already scanned so AST reflects saved file
        if (repoSummary) {
          await runRepositoryScan(true);
        }
      } catch (err) {
        setTabs((prev) =>
          prev.map((t) => (t.path === path ? { ...t, isSaving: false } : t))
        );
        const msg =
          err instanceof ApiClientError
            ? `[${err.code}] ${err.message}`
            : `Failed to save '${target.path}'.`;
        setEditorError(msg);
        appendLog("error", "Editor", msg);
      }
    },
    [
      activeTabPath,
      analysisScope,
      api,
      appendLog,
      refreshChangeDetection,
      refreshGitStatus,
      repoSummary,
      runRepositoryScan,
      tabs,
    ]
  );

  const closeTab = useCallback(
    (path: string, force = false) => {
      const target = tabs.find((t) => t.path === path);
      if (!target) return;
      if (target.isDirty && !force) {
        const proceed = window.confirm(
          `'${target.name}' has unsaved changes. Discard changes and close tab?`
        );
        if (!proceed) return;
      }

      setTabs((prev) => {
        const idx = prev.findIndex((t) => t.path === path);
        const next = prev.filter((t) => t.path !== path);
        if (activeTabPath === path) {
          if (next.length === 0) {
            setActiveTabPath(null);
            setFileStructure(null);
            setSymbolDetail(null);
          } else {
            const fallback = next[Math.min(idx, next.length - 1)];
            setActiveTabPath(fallback.path);
            void refreshFileStructure(fallback.path);
          }
        }
        return next;
      });
    },
    [activeTabPath, refreshFileStructure, tabs]
  );

  const changeScope = useCallback(
    async (nextScope: AnalysisScope) => {
      setAnalysisScope(nextScope);
      if (project) {
        await refreshChangeDetection(nextScope);
      }
    },
    [project, refreshChangeDetection]
  );

  const inspectSymbol = useCallback(
    async (filePath: string, symbolQName: string, line?: number) => {
      setSymbolDetailLoading(true);
      if (line) {
        setRevealLineTarget({ path: filePath, line, nonce: Date.now() });
      }
      try {
        const detail = await api.getSymbolDetail(filePath, symbolQName);
        setSymbolDetail(detail);
      } catch (err) {
        const msg =
          err instanceof ApiClientError
            ? err.message
            : `Failed to inspect symbol '${symbolQName}'.`;
        appendLog("error", "Symbols", msg);
      } finally {
        setSymbolDetailLoading(false);
      }
    },
    [api, appendLog]
  );

  const generateContextPack = useCallback(
    async (options?: {
      targetFile?: string | null;
      targetSymbol?: string | null;
      scopeOverride?: AnalysisScope;
      switchToTab?: boolean;
    }) => {
      if (!project) return;
      setPackLoading(true);
      setPackError(null);
      if (options?.switchToTab ?? true) {
        setRightPanelTab("pack");
      }
      const effectiveScope = options?.scopeOverride ?? analysisScope;
      try {
        const pack = await api.buildContextPack({
          scope: effectiveScope,
          targetFile: options?.targetFile ?? activeTabPath,
          targetSymbol: options?.targetSymbol ?? null,
          unsavedPaths: dirtyPathsList,
          unsavedContents: dirtyContentsMap,
        });
        setContextPack(pack);
        appendLog(
          "success",
          "Context Pack",
          `Generated Context Pack (${pack.related_context.length} items, ${pack.truncation.total_chars} chars) for ${pack.target.symbol_name ?? pack.target.file_path ?? pack.target.scope}.`
        );
      } catch (err) {
        const msg =
          err instanceof ApiClientError
            ? err.message
            : "Failed to build Context Pack.";
        setPackError(msg);
        appendLog("error", "Context Pack", msg);
      } finally {
        setPackLoading(false);
      }
    },
    [activeTabPath, analysisScope, api, appendLog, dirtyContentsMap, dirtyPathsList, project]
  );

  const runAnalysis = useCallback(async () => {
    if (!project) return;
    setAnalysisLoading(true);
    setAnalysisError(null);
    setRightPanelTab("findings");
    appendLog("info", "Analysis", `Initiating logic bug analysis for scope: ${analysisScope}`);
    try {
      const resp = await api.startAnalysis({
        scope: analysisScope,
        targetFile: activeTabPath,
        unsavedPaths: dirtyPathsList,
        unsavedContents: dirtyContentsMap,
      });
      setAnalysisRun(resp);
      if (resp.provider_unconfigured) {
        setAnalysisLoading(false);
        appendLog("warn", "Analysis", "AI analysis unavailable: provider not configured in .env.");
      }
    } catch (err) {
      setAnalysisLoading(false);
      const msg = err instanceof ApiClientError ? err.message : "Failed to start analysis.";
      setAnalysisError(msg);
      appendLog("error", "Analysis", msg);
    }
  }, [activeTabPath, analysisScope, api, appendLog, dirtyContentsMap, dirtyPathsList, project]);

  const cancelAnalysis = useCallback(async () => {
    if (!analysisRun) return;
    try {
      await api.cancelAnalysis(analysisRun.run_id);
      setAnalysisLoading(false);
      appendLog("info", "Analysis", "Analysis cancelled by user.");
    } catch (err) {
      const msg = err instanceof ApiClientError ? err.message : "Failed to cancel analysis.";
      appendLog("error", "Analysis", msg);
    }
  }, [analysisRun, api, appendLog]);

  const viewGitDiff = useCallback(
    async (relPath: string, staged = false) => {
      setDiffViewer({ open: true, loading: true, error: null, data: null });
      try {
        const res = await api.getGitDiff(relPath, staged);
        setDiffViewer({ open: true, loading: false, error: null, data: res });
      } catch (err) {
        const msg =
          err instanceof ApiClientError
            ? err.message
            : `Failed to load diff for '${relPath}'.`;
        setDiffViewer({ open: true, loading: false, error: msg, data: null });
      }
    },
    [api]
  );

  const closeDiffViewer = useCallback(() => {
    setDiffViewer({ open: false, loading: false, error: null, data: null });
  }, []);

  const updateSettings = useCallback((next: IdeSettings) => {
    setSettings(next);
    try {
      localStorage.setItem(SETTINGS_STORAGE_KEY, JSON.stringify(next));
    } catch {
      // Ignore storage failures
    }
  }, []);

  const clearOutputLogs = useCallback(() => {
    setOutputLogs([]);
  }, []);

  const activeTab = useMemo(
    () => tabs.find((t) => t.path === activeTabPath) ?? null,
    [activeTabPath, tabs]
  );

  const overallConnection: BackendConnectionState =
    restConnected === "connected" && wsState === "connected"
      ? "connected"
      : restConnected === "disconnected"
        ? "disconnected"
        : "connecting";

  return {
    api,
    settings,
    updateSettings,
    health,
    connectionState: overallConnection,
    restConnected,
    wsState,
    project,
    recentProjects,
    treeData,
    treeLoading,
    treeError,
    gitStatus,
    gitLoading,
    gitError,
    tabs,
    activeTab,
    activeTabPath,
    setActiveTabPath: selectTab,
    editorError,
    setEditorError,
    fileLoadingPath,
    revealLineTarget,
    agentStatus,
    outputLogs,
    clearOutputLogs,
    appendLog,
    diffViewer,
    viewGitDiff,
    closeDiffViewer,
    openProject,
    refreshProjectTree,
    refreshGitStatus,
    openFile,
    updateTabContent,
    saveTab,
    closeTab,
    bootstrap,
    // Phase 2
    analysisScope,
    changeScope,
    changeDetection,
    changesLoading,
    refreshChangeDetection,
    repoSummary,
    scanLoading,
    scanError,
    runRepositoryScan,
    fileStructure,
    structureLoading,
    refreshFileStructure,
    symbolDetail,
    symbolDetailLoading,
    inspectSymbol,
    contextPack,
    packLoading,
    packError,
    generateContextPack,
    rightPanelTab,
    setRightPanelTab,
    // Phase 3
    analysisRun,
    analysisLoading,
    analysisError,
    runAnalysis,
    cancelAnalysis,
  };
}
