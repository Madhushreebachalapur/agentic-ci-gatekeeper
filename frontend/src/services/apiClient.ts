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
  PatchListResponse,
  PatchProposal,
  ProjectMetadata,
  ProjectTreeResponse,
  RecentProjectsResponse,
  RelationshipReport,
  RepoScanSummary,
  ScanJobStatus,
  SymbolDetailResponse,
  TerminalExecuteResponse,
  AnalysisRunResponse,
  ApprovalDecisionType,
  ApprovalRecord,
  AuditHistoryResponse,
  CommitGateReport,
  ProviderStatusResponse,
  RunApprovalSummary,
  TestProposal,
  ValidationRun,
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

  // Phase 4 Risk, HITL Approvals, & Audit
  getRunRiskSummary(runId: string): Promise<RunApprovalSummary> {
    return this.request<RunApprovalSummary>(
      `/analysis/run/${encodeURIComponent(runId)}/risk-summary`
    );
  }

  submitFindingDecision(
    findingId: string,
    decision: ApprovalDecisionType,
    comment = ""
  ): Promise<ApprovalRecord> {
    return this.request<ApprovalRecord>(
      `/analysis/finding/${encodeURIComponent(findingId)}/decision`,
      {
        method: "POST",
        body: JSON.stringify({ decision, comment }),
      }
    );
  }

  getAuditHistory(params?: {
    runId?: string;
    findingId?: string;
    limit?: number;
    offset?: number;
  }): Promise<AuditHistoryResponse> {
    const qs = new URLSearchParams();
    if (params?.runId) qs.set("run_id", params.runId);
    if (params?.findingId) qs.set("finding_id", params.findingId);
    if (params?.limit) qs.set("limit", String(params.limit));
    if (params?.offset) qs.set("offset", String(params.offset));
    const q = qs.toString();
    return this.request<AuditHistoryResponse>(`/analysis/audit${q ? `?${q}` : ""}`);
  }

  // Phase 5 Patch Generation, Diff Review, Approval & Safe Application
  generatePatch(
    findingId: string,
    regenerate = false,
    unsavedPaths: string[] = []
  ): Promise<PatchProposal> {
    return this.request<PatchProposal>(
      `/analysis/finding/${encodeURIComponent(findingId)}/patch`,
      {
        method: "POST",
        body: JSON.stringify({ regenerate, unsaved_paths: unsavedPaths }),
      }
    );
  }

  getPatch(patchId: string): Promise<PatchProposal> {
    return this.request<PatchProposal>(
      `/analysis/patch/${encodeURIComponent(patchId)}`
    );
  }

  listPatches(params?: {
    runId?: string;
    findingId?: string;
    patchStatus?: string;
  }): Promise<PatchListResponse> {
    const qs = new URLSearchParams();
    if (params?.runId) qs.set("run_id", params.runId);
    if (params?.findingId) qs.set("finding_id", params.findingId);
    if (params?.patchStatus) qs.set("patch_status", params.patchStatus);
    const q = qs.toString();
    return this.request<PatchListResponse>(`/analysis/patches${q ? `?${q}` : ""}`);
  }

  approvePatch(patchId: string, comment = ""): Promise<PatchProposal> {
    return this.request<PatchProposal>(
      `/analysis/patch/${encodeURIComponent(patchId)}/approve`,
      {
        method: "POST",
        body: JSON.stringify({ comment }),
      }
    );
  }

  rejectPatch(patchId: string, comment = ""): Promise<PatchProposal> {
    return this.request<PatchProposal>(
      `/analysis/patch/${encodeURIComponent(patchId)}/reject`,
      {
        method: "POST",
        body: JSON.stringify({ comment }),
      }
    );
  }

  applyPatch(
    patchId: string,
    unsavedPaths: string[] = [],
    expectedOriginalHash?: string
  ): Promise<PatchProposal> {
    return this.request<PatchProposal>(
      `/analysis/patch/${encodeURIComponent(patchId)}/apply`,
      {
        method: "POST",
        body: JSON.stringify({
          unsaved_paths: unsavedPaths,
          expected_original_hash: expectedOriginalHash ?? null,
        }),
      }
    );
  }

  // Phase 6 MVP: Unit Test Generation, Safe Execution, Validation & Commit Gate
  generateTests(
    findingId: string,
    patchId?: string,
    regenerate = false
  ): Promise<TestProposal> {
    return this.request<TestProposal>(
      `/analysis/finding/${encodeURIComponent(findingId)}/tests`,
      {
        method: "POST",
        body: JSON.stringify({ patch_id: patchId ?? null, regenerate }),
      }
    );
  }

  approveTestProposal(testProposalId: string, comment = ""): Promise<TestProposal> {
    return this.request<TestProposal>(
      `/analysis/tests/proposal/${encodeURIComponent(testProposalId)}/approve`,
      {
        method: "POST",
        body: JSON.stringify({ comment }),
      }
    );
  }

  rejectTestProposal(testProposalId: string, comment = ""): Promise<TestProposal> {
    return this.request<TestProposal>(
      `/analysis/tests/proposal/${encodeURIComponent(testProposalId)}/reject`,
      {
        method: "POST",
        body: JSON.stringify({ comment }),
      }
    );
  }

  applyTestProposal(
    testProposalId: string,
    unsavedPaths: string[] = []
  ): Promise<TestProposal> {
    return this.request<TestProposal>(
      `/analysis/tests/proposal/${encodeURIComponent(testProposalId)}/apply`,
      {
        method: "POST",
        body: JSON.stringify({ unsaved_paths: unsavedPaths }),
      }
    );
  }

  runValidation(params: {
    findingId: string;
    patchId?: string;
    testProposalId?: string;
    includeRegression?: boolean;
  }): Promise<ValidationRun> {
    return this.request<ValidationRun>("/analysis/validation/run", {
      method: "POST",
      body: JSON.stringify({
        finding_id: params.findingId,
        patch_id: params.patchId ?? null,
        test_proposal_id: params.testProposalId ?? null,
        include_regression_suite: params.includeRegression ?? true,
      }),
    });
  }

  evaluateCommitGate(runId: string, findingId?: string): Promise<CommitGateReport> {
    return this.request<CommitGateReport>("/analysis/gate/evaluate", {
      method: "POST",
      body: JSON.stringify({ run_id: runId, finding_id: findingId ?? null }),
    });
  }

  getCommitGate(runId: string): Promise<CommitGateReport | null> {
    return this.request<CommitGateReport | null>(
      `/analysis/gate/${encodeURIComponent(runId)}`
    );
  }
}

