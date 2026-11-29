import type {
  AgentSystemStatusResponse,
  AnalysisScope,
  ApiErrorDetail,
  BrowseDirectoriesResponse,
  ChangeDetectionResponse,
  ContextPack,
  FileReadResponse,
  FileSaveResponse,
  FileStructureResponse,
  GitDiffResponse,
  GitStatusResponse,
  HealthResponse,
  ProjectMetadata,
  ProjectTreeResponse,
  RecentProjectsResponse,
  RelationshipReport,
  RepoScanSummary,
  ScanJobStatus,
  SymbolDetailResponse,
  TerminalExecuteResponse,
  AnalysisRunResponse,
  ProviderStatusResponse,
} from "../types/ide";

export class ApiClientError extends Error {
  readonly status: number;
  readonly code: string;
  readonly details: Record<string, unknown>;

  constructor(status: number, detail: ApiErrorDetail) {
    super(detail.message);
    this.name = "ApiClientError";
    this.status = status;
    this.code = detail.code;
    this.details = detail.details ?? {};
  }
}

export class IdeApiClient {
  private baseUrl: string;

  constructor(baseUrl: string) {
    this.baseUrl = baseUrl.replace(/\/+$/, "");
  }

  setBaseUrl(baseUrl: string) {
    this.baseUrl = baseUrl.replace(/\/+$/, "");
  }

  private async request<T>(path: string, init?: RequestInit): Promise<T> {
    let response: Response;
    try {
      response = await fetch(`${this.baseUrl}${path}`, {
        headers: {
          "Content-Type": "application/json",
          ...(init?.headers ?? {}),
        },
        ...init,
      });
    } catch {
      throw new ApiClientError(0, {
        code: "BACKEND_UNREACHABLE",
        message: `Unable to reach backend API at ${this.baseUrl}. Verify FastAPI is running.`,
        details: {},
      });
    }

    if (!response.ok) {
      let detail: ApiErrorDetail = {
        code: `HTTP_${response.status}`,
        message: response.statusText || "Request failed.",
        details: {},
      };
      try {
        const body = (await response.json()) as { error?: ApiErrorDetail };
        if (body?.error?.message) {
          detail = body.error;
        }
      } catch {
        // Non-JSON error body
      }
      throw new ApiClientError(response.status, detail);
    }

    return (await response.json()) as T;
  }

  getHealth(): Promise<HealthResponse> {
    return this.request<HealthResponse>("/health");
  }

  openProject(path: string): Promise<ProjectMetadata> {
    return this.request<ProjectMetadata>("/projects/open", {
      method: "POST",
      body: JSON.stringify({ path }),
    });
  }

  getCurrentProject(): Promise<ProjectMetadata | null> {
    return this.request<ProjectMetadata | null>("/projects/current");
  }

  getRecentProjects(): Promise<RecentProjectsResponse> {
    return this.request<RecentProjectsResponse>("/projects/recent");
  }

  browseDirectories(path?: string): Promise<BrowseDirectoriesResponse> {
    const query = path ? `?path=${encodeURIComponent(path)}` : "";
    return this.request<BrowseDirectoriesResponse>(`/projects/browse${query}`);
  }

  getProjectTree(): Promise<ProjectTreeResponse> {
    return this.request<ProjectTreeResponse>("/projects/tree");
  }

  readFile(path: string): Promise<FileReadResponse> {
    return this.request<FileReadResponse>(
      `/files/read?path=${encodeURIComponent(path)}`
    );
  }

  saveFile(path: string, content: string): Promise<FileSaveResponse> {
    return this.request<FileSaveResponse>("/files/save", {
      method: "PUT",
      body: JSON.stringify({ path, content }),
    });
  }

  getGitStatus(): Promise<GitStatusResponse> {
    return this.request<GitStatusResponse>("/git/status");
  }

  getGitDiff(path: string, staged = false): Promise<GitDiffResponse> {
    return this.request<GitDiffResponse>(
      `/git/diff?path=${encodeURIComponent(path)}&staged=${staged}`
    );
  }

  executeTerminal(command: string): Promise<TerminalExecuteResponse> {
    return this.request<TerminalExecuteResponse>("/terminal/execute", {
      method: "POST",
      body: JSON.stringify({ command }),
    });
  }

  getAgentStatus(): Promise<AgentSystemStatusResponse> {
    return this.request<AgentSystemStatusResponse>("/agents/status");
  }

  triggerScan(force = false, sync = false): Promise<ScanJobStatus> {
    return this.request<ScanJobStatus>(`/context/scan?sync=${sync}`, {
      method: "POST",
      body: JSON.stringify({ force }),
    });
  }

  getScanStatus(): Promise<ScanJobStatus> {
    return this.request<ScanJobStatus>("/context/scan/status");
  }

  getContextSummary(): Promise<RepoScanSummary> {
    return this.request<RepoScanSummary>("/context/summary");
  }

  detectChanges(
    scope: AnalysisScope,
    currentFile: string | null,
    unsavedPaths: string[]
  ): Promise<ChangeDetectionResponse> {
    return this.request<ChangeDetectionResponse>("/context/changes", {
      method: "POST",
      body: JSON.stringify({
        scope,
        current_file: currentFile,
        unsaved_paths: unsavedPaths,
      }),
    });
  }

  getFileStructure(path: string): Promise<FileStructureResponse> {
    return this.request<FileStructureResponse>(
      `/context/structure?path=${encodeURIComponent(path)}`
    );
  }

  getSymbolDetail(path: string, symbol: string): Promise<SymbolDetailResponse> {
    return this.request<SymbolDetailResponse>(
      `/context/symbol-detail?path=${encodeURIComponent(path)}&symbol=${encodeURIComponent(symbol)}`
    );
  }

  getRelationships(path: string, symbol?: string): Promise<RelationshipReport> {
    const symPart = symbol ? `&symbol=${encodeURIComponent(symbol)}` : "";
    return this.request<RelationshipReport>(
      `/context/relationships?path=${encodeURIComponent(path)}${symPart}`
    );
  }

  buildContextPack(params: {
    scope: AnalysisScope;
    targetFile?: string | null;
    targetSymbol?: string | null;
    unsavedPaths?: string[];
    unsavedContents?: Record<string, string>;
  }): Promise<ContextPack> {
    return this.request<ContextPack>("/context/pack", {
      method: "POST",
      body: JSON.stringify({
        scope: params.scope,
        target_file: params.targetFile ?? null,
        target_symbol: params.targetSymbol ?? null,
        unsaved_paths: params.unsavedPaths ?? [],
        unsaved_contents: params.unsavedContents ?? {},
      }),
    });
  }

  // Phase 3 Multi-Agent Logic Analysis
  startAnalysis(params: {
    scope: AnalysisScope;
    targetFile?: string | null;
    targetSymbol?: string | null;
    unsavedPaths?: string[];
    unsavedContents?: Record<string, string>;
  }): Promise<AnalysisRunResponse> {
    return this.request<AnalysisRunResponse>("/analysis/run", {
      method: "POST",
      body: JSON.stringify({
        scope: params.scope,
        target_file: params.targetFile ?? null,
        target_symbol: params.targetSymbol ?? null,
        unsaved_paths: params.unsavedPaths ?? [],
        unsaved_contents: params.unsavedContents ?? {},
      }),
    });
  }

  getAnalysisRun(runId: string): Promise<AnalysisRunResponse> {
    return this.request<AnalysisRunResponse>(`/analysis/run/${encodeURIComponent(runId)}`);
  }

  listAnalysisRuns(limit = 10): Promise<Record<string, unknown>[]> {
    return this.request<Record<string, unknown>[]>(`/analysis/runs?limit=${limit}`);
  }

  cancelAnalysis(runId: string): Promise<{ run_id: string; cancelled: boolean }> {
    return this.request<{ run_id: string; cancelled: boolean }>(
      `/analysis/run/${encodeURIComponent(runId)}/cancel`,
      { method: "DELETE" }
    );
  }

  getProviderStatus(): Promise<ProviderStatusResponse> {
    return this.request<ProviderStatusResponse>("/analysis/provider-status");
  }
}

