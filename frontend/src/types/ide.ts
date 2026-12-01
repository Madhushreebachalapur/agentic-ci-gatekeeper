export interface ApiErrorDetail {
  code: string;
  message: string;
  details: Record<string, unknown>;
}

export interface HealthResponse {
  status: "ok" | "degraded";
  app_name: string;
  version: string;
  phase: number;
  timestamp: string;
  sqlite_ok: boolean;
  git_available: boolean;
  agent_system_connected: boolean;
}

export interface ProjectMetadata {
  id: number;
  name: string;
  root_path: string;
  is_git_repo: boolean;
  git_branch: string | null;
  last_opened_at: string;
  created_at: string;
}

export interface RecentProjectsResponse {
  active_project: ProjectMetadata | null;
  recent_projects: ProjectMetadata[];
}

export interface DirectoryEntry {
  name: string;
  path: string;
}

export interface BrowseDirectoriesResponse {
  current_path: string;
  parent_path: string | null;
  directories: DirectoryEntry[];
  roots: string[];
}

export interface FileTreeNode {
  name: string;
  path: string;
  node_type: "file" | "directory";
  size_bytes: number | null;
  extension: string | null;
  children: FileTreeNode[] | null;
}

export interface ProjectTreeResponse {
  project_root: string;
  project_name: string;
  total_entries: number;
  truncated: boolean;
  tree: FileTreeNode[];
}

export interface FileReadResponse {
  path: string;
  name: string;
  content: string;
  language: string;
  encoding: string;
  size_bytes: number;
  line_count: number;
  modified_at: string;
}

export interface FileSaveResponse {
  path: string;
  size_bytes: number;
  line_count: number;
  modified_at: string;
  saved: boolean;
}

export type GitStatusLabel =
  | "modified"
  | "added"
  | "deleted"
  | "renamed"
  | "untracked"
  | "conflicted";

export interface GitFileChange {
  path: string;
  index_status: string;
  worktree_status: string;
  status_label: GitStatusLabel;
  staged: boolean;
  unstaged: boolean;
}

export interface GitStatusCounts {
  staged: number;
  modified: number;
  untracked: number;
  deleted: number;
  renamed: number;
  conflicted: number;
}

export interface GitStatusResponse {
  git_available: boolean;
  is_git_repo: boolean;
  branch: string | null;
  detached_head: boolean;
  is_dirty: boolean;
  counts: GitStatusCounts;
  files: GitFileChange[];
  message: string | null;
}

export interface GitDiffResponse {
  path: string;
  staged: boolean;
  has_diff: boolean;
  diff: string;
  message: string | null;
}

export interface TerminalExecuteResponse {
  command: string;
  cwd: string;
  exit_code: number;
  stdout: string;
  stderr: string;
  duration_ms: number;
}

export type AgentStageRuntimeStatus =
  | "idle"
  | "scanning"
  | "analyzing"
  | "completed"
  | "failed"
  | "not_connected";

export interface AgentStagePlaceholder {
  id: string;
  name: string;
  phase: number;
  description: string;
  status: AgentStageRuntimeStatus;
  progress_percent?: number | null;
  status_message?: string | null;
  stats?: Record<string, unknown>;
}

export interface AgentSystemStatusResponse {
  phase: number;
  connected: boolean;
  message: string;
  stages: AgentStagePlaceholder[];
}

export type AnalysisScope =
  | "current_file"
  | "modified_files"
  | "staged_files"
  | "entire_project";

export type SymbolKind =
  | "function"
  | "async_function"
  | "class"
  | "method"
  | "nested_function";

export type ContextItemType =
  | "target_source"
  | "target_symbol"
  | "import"
  | "caller"
  | "dependency"
  | "referenced_definition"
  | "related_class_or_method"
  | "related_test"
  | "project_metadata"
  | "surrounding_code";

export interface LineRange {
  start_line: number;
  end_line: number;
}

export interface ChangedFileDetail {
  path: string;
  git_status: string | null;
  staged: boolean;
  unstaged: boolean;
  untracked: boolean;
  deleted: boolean;
  renamed: boolean;
  unsaved_in_ide: boolean;
  changed_lines: LineRange[];
}

export interface ChangeDetectionResponse {
  git_available: boolean;
  is_git_repo: boolean;
  branch: string | null;
  non_git_limitations: string[];
  modified_files: ChangedFileDetail[];
  staged_files: ChangedFileDetail[];
  unstaged_files: ChangedFileDetail[];
  untracked_files: ChangedFileDetail[];
  deleted_files: ChangedFileDetail[];
  renamed_files: ChangedFileDetail[];
  unsaved_ide_files: ChangedFileDetail[];
  all_changed_files: ChangedFileDetail[];
  scope: AnalysisScope;
  scope_files: string[];
  scope_empty_reason: string | null;
}

export interface ScannedFileInfo {
  path: string;
  extension: string | null;
  language: string;
  size_bytes: number;
  category: "source" | "test" | "config" | "manifest" | "docs" | "other";
}

export interface ProjectMetadataSummary {
  python_version_hint: string | null;
  frameworks: string[];
  package_managers: string[];
  manifests: string[];
  config_files: string[];
  test_directories: string[];
  test_files: string[];
  dependencies: string[];
}

export interface SyntaxIssue {
  path: string;
  line: number | null;
  offset: number | null;
  message: string;
}

export interface UnsupportedLanguageSummary {
  language: string;
  file_count: number;
  sample_files: string[];
  note: string;
}

export interface RepoScanSummary {
  project_root: string;
  project_name: string;
  scanned_at: string;
  total_files_discovered: number;
  analyzed_source_files: number;
  skipped_binary_count: number;
  skipped_oversized_count: number;
  excluded_sensitive_count: number;
  excluded_sensitive_files: string[];
  ignored_directories_hit: string[];
  gitignore_loaded: boolean;
  truncated: boolean;
  language_counts: Record<string, number>;
  directory_count: number;
  files: ScannedFileInfo[];
  metadata: ProjectMetadataSummary;
  total_functions: number;
  total_classes: number;
  total_imports: number;
  syntax_errors: SyntaxIssue[];
  unsupported_languages: UnsupportedLanguageSummary[];
  limitations: string[];
}

export interface ParameterInfo {
  name: string;
  annotation: string | null;
  has_default: boolean;
  kind: string;
}

export interface ImportInfo {
  module: string;
  names: string[];
  alias: string | null;
  is_from: boolean;
  level: number;
  line: number;
  resolved_file: string | null;
}

export interface CallSiteInfo {
  callee_name: string;
  raw_expression: string;
  line: number;
  caller_symbol: string | null;
}

export interface SymbolInfo {
  id: string;
  name: string;
  qualified_name: string;
  kind: SymbolKind;
  file_path: string;
  parent_symbol: string | null;
  parameters: ParameterInfo[];
  return_annotation: string | null;
  docstring: string | null;
  start_line: number;
  end_line: number;
  decorators: string[];
  calls: CallSiteInfo[];
}

export interface GlobalDefinition {
  name: string;
  line: number;
  kind: "variable" | "annotated_variable" | "type_alias";
}

export interface FileStructureResponse {
  path: string;
  language: string;
  supported: boolean;
  support_message: string | null;
  imports: ImportInfo[];
  symbols: SymbolInfo[];
  globals: GlobalDefinition[];
  syntax_error: SyntaxIssue | null;
}

export interface SymbolReference {
  symbol_id: string;
  name: string;
  qualified_name: string;
  file_path: string;
  kind: SymbolKind | "module";
  line: number | null;
  confidence: "resolved" | "heuristic";
  reason: string;
}

export interface UnresolvedReference {
  source_file: string;
  source_symbol: string | null;
  expression: string;
  line: number;
  reason: string;
}

export interface RelatedTestInfo {
  file_path: string;
  test_symbol: string | null;
  line: number | null;
  reason: string;
}

export interface RelationshipReport {
  file_path: string;
  symbol_id: string | null;
  symbol_name: string | null;
  imports: ImportInfo[];
  imported_by: string[];
  callers: SymbolReference[];
  dependencies: SymbolReference[];
  related_classes_or_methods: SymbolReference[];
  related_tests: RelatedTestInfo[];
  unresolved_references: UnresolvedReference[];
}

export interface SymbolDetailResponse {
  symbol: SymbolInfo;
  source_snippet: string;
  relationships: RelationshipReport;
}

export interface ContextItem {
  id: string;
  file_path: string;
  context_type: ContextItemType;
  symbol_name: string | null;
  line_range: LineRange;
  why_included: string;
  relationship: string;
  relevance_score: number;
  content: string;
}

export interface ContextTarget {
  scope: AnalysisScope;
  file_path: string | null;
  symbol_id: string | null;
  symbol_name: string | null;
  source: string | null;
  line_range: LineRange | null;
  included_files: string[];
}

export interface ContextChangeInfo {
  git_available: boolean;
  is_git_repo: boolean;
  branch: string | null;
  status_label: string | null;
  staged: boolean;
  unstaged: boolean;
  unsaved_in_ide: boolean;
  changed_lines: LineRange[];
  git_diff: string;
  note: string | null;
}

export interface ContextTruncationInfo {
  max_items: number;
  returned_items: number;
  max_chars: number;
  total_chars: number;
  truncated: boolean;
  dropped_reasons: string[];
}

export interface ContextPack {
  schema_version: string;
  generated_at: string;
  target: ContextTarget;
  related_context: ContextItem[];
  project_info: ProjectMetadataSummary;
  change_info: ContextChangeInfo;
  limitations: string[];
  unresolved_references: UnresolvedReference[];
  truncation: ContextTruncationInfo;
}

export interface ScanJobStatus {
  job_id: string | null;
  project_root: string | null;
  state: "idle" | "scanning" | "analyzing" | "completed" | "failed";
  progress_percent: number;
  current_step: string;
  deduplicated: boolean;
  started_at: string | null;
  completed_at: string | null;
  error: string | null;
  summary_stats: Record<string, unknown>;
}

export type RightPanelTab = "agents" | "context" | "symbols" | "pack" | "findings";

export type FindingCategory =
  | "Logic Error"
  | "Incorrect Calculation"
  | "Incorrect Condition"
  | "Return Value Error"
  | "Edge Case"
  | "Runtime Error"
  | "Integration/Regression"
  | "Input Validation"
  | "State/Side Effect"
  | "Other";

export type FindingSeverity = "Critical" | "High" | "Medium" | "Low" | "Informational";
export type FindingConfidence = "High" | "Medium" | "Low";
export type ReviewVerdict = "confirmed" | "plausible" | "speculative" | "rejected" | "inconclusive";
export type WorkflowStatus = "queued" | "running" | "completed" | "failed" | "partially_completed" | "cancelled";

export interface Finding {
  finding_id: string;
  title: string;
  category: FindingCategory;
  severity: FindingSeverity;
  confidence: FindingConfidence;
  status: "pending" | "accepted" | "rejected";
  file_path: string;
  line_start?: number | null;
  line_end?: number | null;
  line_verified: boolean;
  affected_symbol?: string | null;
  evidence: string;
  description: string;
  why_it_is_a_bug: string;
  expected_behavior: string;
  actual_behavior: string;
  related_files: string[];
  related_symbols: string[];
  suggested_fix_description: string;
  review_status?: ReviewVerdict | null;
  reviewer_notes: string;
  // Phase 4 Risk & HITL fields
  fingerprint?: string | null;
  risk_assessment?: RiskAssessment | null;
  policy_decision?: PolicyDecision | null;
  approval_record?: ApprovalRecord | null;
}

export type RiskLevel = "LOW" | "MEDIUM" | "HIGH" | "CRITICAL";
export type PolicyOutcome =
  | "ALLOW_AUTO_FIX"
  | "REQUIRE_REVIEW"
  | "REQUIRE_APPROVAL"
  | "BLOCK";
export type ApprovalDecisionType = "APPROVE" | "REJECT" | "REQUEST_CHANGES";
export type ApprovalState =
  | "PENDING"
  | "APPROVED"
  | "REJECTED"
  | "CHANGES_REQUESTED"
  | "BLOCKED"
  | "NOT_APPLICABLE"
  | "STALE";

export interface FactorContribution {
  factor_name: string;
  points: number;
  max_points: number;
  evidence: string;
  matched_rule: string;
}

export interface ImpactFlags {
  sensitive_area: boolean;
  database_schema: boolean;
  infrastructure: boolean;
  destructive_operation: boolean;
  public_interface: boolean;
  critical_business_logic: boolean;
}

export interface RiskAssessment {
  finding_id: string;
  run_id: string;
  risk_score: number;
  risk_level: RiskLevel;
  rules_version: string;
  factors: FactorContribution[];
  impact_flags: ImpactFlags;
  reasons: string[];
  heuristic_disclaimer: string;
  created_at: string;
}

export interface PolicyDecision {
  finding_id: string;
  outcome: PolicyOutcome;
  reason: string;
  hard_block: boolean;
  hard_block_rules: string[];
  auto_fix_eligible: boolean;
}

export interface ApprovalRecord {
  decision_id: string;
  finding_id: string;
  run_id: string;
  fingerprint: string;
  state: ApprovalState;
  decision?: ApprovalDecisionType | null;
  comment: string;
  reviewer_identity: string;
  risk_score: number;
  risk_level: RiskLevel;
  policy_outcome: PolicyOutcome;
  rules_version: string;
  is_stale: boolean;
  stale_reason?: string | null;
  updated_at: string;
}

export interface RunApprovalSummary {
  run_id: string;
  total_findings: number;
  by_risk_level: Record<string, number>;
  by_policy_outcome: Record<string, number>;
  by_approval_state: Record<string, number>;
  pending_decisions: number;
  blocked_count: number;
}

export interface AuditEntry {
  audit_id: string;
  sequence_no?: number | null;
  event_type: string;
  run_id: string;
  finding_id: string;
  actor: string;
  rules_version: string;
  payload: Record<string, unknown>;
  created_at: string;
}

export interface AuditHistoryResponse {
  total: number;
  limit: number;
  offset: number;
  entries: AuditEntry[];
}

export interface AgentExecRecord {
  agent_id: string;
  stage_id: string;
  status: "queued" | "running" | "completed" | "failed" | "skipped";
  started_at?: string | null;
  completed_at?: string | null;
  duration_ms?: number | null;
  error?: string | null;
  stats?: Record<string, unknown>;
}

export interface AnalysisSummary {
  files_analyzed: number;
  functions_analyzed: number;
  context_items_retrieved: number;
  findings_detected: number;
  findings_accepted: number;
  findings_rejected: number;
  duration_ms?: number | null;
  status: WorkflowStatus;
  provider: string;
  model: string;
  prompt_version: string;
  context_pack_version: string;
}

export interface AnalysisCostEstimate {
  estimated_files: number;
  estimated_chars: number;
  estimated_tokens: number;
  within_limits: boolean;
  limit_reason?: string | null;
}

export interface AnalysisRunResponse {
  run_id: string;
  project_root: string;
  scope: string;
  target_file?: string | null;
  target_symbol?: string | null;
  status: WorkflowStatus;
  started_at?: string | null;
  completed_at?: string | null;
  summary: AnalysisSummary;
  findings: Finding[];
  rejected_findings: Finding[];
  agent_records: AgentExecRecord[];
  errors: string[];
  cost_estimate?: AnalysisCostEstimate | null;
  provider_unconfigured?: boolean;
  run_approval_summary?: RunApprovalSummary | null;
}

export interface ProviderStatusResponse {
  configured: boolean;
  provider: string;
  model: string;
  message: string;
}

export interface OpenEditorTab {
  path: string;
  name: string;
  language: string;
  content: string;
  savedContent: string;
  isDirty: boolean;
  isSaving: boolean;
  sizeBytes: number;
  lineCount: number;
  modifiedAt: string;
}

export type OutputLogLevel = "info" | "success" | "warn" | "error";

export interface OutputLogEntry {
  id: string;
  timestamp: string;
  level: OutputLogLevel;
  source: string;
  message: string;
}

export interface IdeSettings {
  apiBaseUrl: string;
  wsUrl: string;
  fontSize: number;
  tabSize: number;
  wordWrap: "off" | "on";
  minimap: boolean;
}

export type BackendConnectionState = "connected" | "connecting" | "disconnected";
export type BottomPanelTab = "terminal" | "problems" | "output" | "tests";
export type SidebarTab = "explorer" | "git";

// Phase 5 Patch Generation & Safe Application
export type PatchStatus =
  | "GENERATING"
  | "GENERATED"
  | "PENDING_REVIEW"
  | "APPROVED"
  | "REJECTED"
  | "APPLIED"
  | "FAILED"
  | "STALE";

export interface PatchEditBlock {
  target_start_line: number;
  target_end_line: number;
  original_text: string;
  replacement_text: string;
}

export interface PatchValidationResult {
  valid: boolean;
  errors: string[];
  warnings: string[];
  lines_added: number;
  lines_removed: number;
  syntax_checked: boolean;
  safety_rechecked: boolean;
}

export interface PatchProposal {
  patch_id: string;
  finding_id: string;
  finding_fingerprint: string;
  run_id: string;
  file_path: string;
  affected_symbol?: string | null;
  original_code: string;
  proposed_code: string;
  unified_diff: string;
  lines_added: number;
  lines_removed: number;
  edit_blocks: PatchEditBlock[];
  explanation: string;
  fix_rationale: string;
  side_effects: string;
  signature_changed: boolean;
  imports_changed: boolean;
  risk_level: RiskLevel;
  risk_score: number;
  policy_outcome: PolicyOutcome;
  status: PatchStatus;
  original_file_hash: string;
  proposed_file_hash: string;
  resulting_file_hash?: string | null;
  model: string;
  provider: string;
  prompt_version: string;
  validation_results: PatchValidationResult;
  flags: Record<string, boolean>;
  reviewer_identity?: string | null;
  approval_comment: string;
  failure_reason?: string | null;
  stale_reason?: string | null;
  superseded_by?: string | null;
  supersedes?: string | null;
  created_at: string;
  updated_at: string;
  applied_at?: string | null;
}

export interface PatchListResponse {
  patches: PatchProposal[];
  total: number;
}

// Phase 6 MVP: Unit Test Generation, Safe Execution, Validation & Commit Gate
export type TestProposalStatus =
  | "GENERATING"
  | "GENERATED"
  | "PENDING_REVIEW"
  | "APPROVED"
  | "REJECTED"
  | "APPLIED"
  | "FAILED"
  | "STALE";

export type TestIntent = "bug_reproduction" | "expected_behavior" | "boundary";

export interface GeneratedTestCase {
  name: string;
  intent: TestIntent;
  description: string;
}

export interface TestSafetyFinding {
  rule: string;
  line?: number | null;
  message: string;
}

export interface TestValidationResult {
  valid: boolean;
  errors: string[];
  warnings: string[];
  safety_findings: TestSafetyFinding[];
  syntax_checked: boolean;
  exercises_target_symbol: boolean;
  file_exists_already: boolean;
  heuristic_disclaimer: string;
}

export interface TestProposal {
  test_proposal_id: string;
  finding_id: string;
  patch_id?: string | null;
  run_id: string;
  source_file_path: string;
  affected_symbol?: string | null;
  target_test_file: string;
  test_cases: GeneratedTestCase[];
  test_code: string;
  unified_diff: string;
  coverage_notes: string;
  existing_file_hash?: string | null;
  proposed_file_hash: string;
  resulting_file_hash?: string | null;
  status: TestProposalStatus;
  model: string;
  provider: string;
  prompt_version: string;
  validation_results: TestValidationResult;
  reviewer_identity?: string | null;
  approval_comment: string;
  failure_reason?: string | null;
  stale_reason?: string | null;
  created_at: string;
  updated_at: string;
  applied_at?: string | null;
}

export interface TestCaseResult {
  nodeid: string;
  name: string;
  outcome: "passed" | "failed" | "error" | "skipped";
  duration_seconds: number;
  message: string;
  traceback: string;
}

export interface PytestSuiteRunResult {
  status: "completed" | "failed" | "collection_error" | "timeout" | "internal_error" | "not_run";
  exit_code?: number | null;
  collected: number;
  passed: number;
  failed: number;
  errors: number;
  skipped: number;
  duration_seconds: number;
  stdout: string;
  stderr: string;
  truncated: boolean;
  tests: TestCaseResult[];
  error_message?: string | null;
}

export type ValidationOutcome = "PASS" | "FAIL" | "REGRESSION_DETECTED" | "INCONCLUSIVE" | "NOT_RUN";

export interface ValidationRun {
  validation_id: string;
  run_id: string;
  finding_id: string;
  patch_id?: string | null;
  test_proposal_id?: string | null;
  outcome: ValidationOutcome;
  failure_classification: string;
  reasons: string[];
  post_patch_targeted?: PytestSuiteRunResult | null;
  post_patch_regression?: PytestSuiteRunResult | null;
  new_regressions: string[];
  tested_file_hashes: Record<string, string>;
  created_at: string;
  completed_at?: string | null;
}

export type GateOutcome = "READY" | "READY_WITH_WARNINGS" | "BLOCKED" | "REQUIRES_HUMAN_REVIEW";

export interface GateCheckResult {
  check_id: string;
  name: string;
  status: "pass" | "warn" | "fail";
  evidence: string;
  blocking: boolean;
}

export interface CommitGateReport {
  gate_id: string;
  run_id: string;
  outcome: GateOutcome;
  summary: string;
  checks: GateCheckResult[];
  blocking_reasons: string[];
  review_reasons: string[];
  warnings: string[];
  evaluated_at: string;
}
