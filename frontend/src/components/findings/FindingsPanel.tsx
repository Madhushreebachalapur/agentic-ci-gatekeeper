import {
  AlertTriangle,
  Ban,
  Bug,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Eye,
  EyeOff,
  FileCode,
  FlaskConical,
  History,
  Info,
  Loader2,
  Play,
  RotateCcw,
  ShieldAlert,
  ShieldCheck,
  Wrench,
  XCircle,
} from "lucide-react";
import { useState } from "react";
import type {
  AnalysisRunResponse,
  ApprovalDecisionType,
  AuditEntry,
  FindingSeverity,
  PatchProposal,
  PolicyOutcome,
  RiskLevel,
  TestProposal,
} from "../../types/ide";
import { AnalysisSummary } from "./AnalysisSummary";

interface FindingsPanelProps {
  currentRun: AnalysisRunResponse | null;
  loading: boolean;
  onRunAnalysis: () => void;
  onRevealLine: (filePath: string, line: number) => void;
  onSubmitDecision: (findingId: string, decision: ApprovalDecisionType, comment: string) => void;
  decisionLoadingId: string | null;
  decisionFeedback: { type: "success" | "error"; message: string } | null;
  auditEntries: AuditEntry[];
  auditLoading: boolean;
  onRefreshAudit: (runId?: string, findingId?: string) => void;
  patchesByFinding: Record<string, PatchProposal>;
  patchLoadingFindingId: string | null;
  onGeneratePatch: (findingId: string, regenerate?: boolean) => void;
  onOpenPatchReview: (patch: PatchProposal) => void;
  testProposalsByFinding: Record<string, TestProposal>;
  testLoadingFindingId: string | null;
  onGenerateTests: (findingId: string, patchId?: string) => void;
  onOpenTestReview: (prop: TestProposal) => void;
  onRunValidation: (findingId: string, patchId?: string, testProposalId?: string) => void;
}

const SEVERITY_COLORS: Record<FindingSeverity, string> = {
  Critical: "bg-rose-950/70 text-rose-300 border-rose-700/60",
  High: "bg-orange-950/70 text-orange-300 border-orange-700/60",
  Medium: "bg-amber-950/70 text-amber-300 border-amber-700/60",
  Low: "bg-sky-950/70 text-sky-300 border-sky-700/60",
  Informational: "bg-slate-800/70 text-slate-300 border-slate-700",
};

const RISK_COLORS: Record<RiskLevel, string> = {
  CRITICAL: "bg-rose-950/80 text-rose-200 border-rose-600/80",
  HIGH: "bg-orange-950/80 text-orange-200 border-orange-600/80",
  MEDIUM: "bg-amber-950/80 text-amber-200 border-amber-600/80",
  LOW: "bg-emerald-950/70 text-emerald-200 border-emerald-700/70",
};

const POLICY_BADGES: Record<PolicyOutcome, { label: string; cls: string }> = {
  BLOCK: { label: "BLOCK", cls: "bg-rose-950 text-rose-300 border-rose-700" },
  REQUIRE_APPROVAL: {
    label: "REQUIRE APPROVAL",
    cls: "bg-orange-950/80 text-orange-300 border-orange-700/80",
  },
  REQUIRE_REVIEW: {
    label: "REQUIRE REVIEW",
    cls: "bg-amber-950/80 text-amber-300 border-amber-700/80",
  },
  ALLOW_AUTO_FIX: {
    label: "ALLOW AUTO-FIX (ELIGIBLE)",
    cls: "bg-emerald-950/70 text-emerald-300 border-emerald-700/70",
  },
};

export function FindingsPanel({
  currentRun,
  loading,
  onRunAnalysis,
  onRevealLine,
  onSubmitDecision,
  decisionLoadingId,
  decisionFeedback,
  auditEntries,
  auditLoading,
  onRefreshAudit,
  patchesByFinding,
  patchLoadingFindingId,
  onGeneratePatch,
  onOpenPatchReview,
  testProposalsByFinding,
  testLoadingFindingId,
  onGenerateTests,
  onOpenTestReview,
  onRunValidation,
}: FindingsPanelProps) {
  const [expandedId, setExpandedId] = useState<string | null>(null);
  const [showRejected, setShowRejected] = useState(false);
  const [showAudit, setShowAudit] = useState(false);
  const [auditFilterFindingId, setAuditFilterFindingId] = useState<string | null>(null);
  const [commentsByFinding, setCommentsByFinding] = useState<Record<string, string>>({});

  const findings = currentRun?.findings ?? [];
  const rejected = currentRun?.rejected_findings ?? [];

  const toggleExpand = (id: string) => {
    setExpandedId((prev) => (prev === id ? null : id));
  };

  return (
    <div
      className="h-full flex flex-col bg-[#11141c] text-slate-200 min-w-0"
      data-testid="findings-panel"
    >
      {/* Header */}
      <div className="px-3 py-2 border-b border-[#232836] flex items-center justify-between shrink-0 bg-[#151821]">
        <div className="flex items-center gap-1.5">
          <Bug className="w-4 h-4 text-rose-400" />
          <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-300">
            Findings & Risk
          </span>
          {findings.length > 0 && (
            <span className="px-1.5 py-0.2 rounded text-[10px] font-mono bg-rose-950/70 text-rose-300 border border-rose-800/60">
              {findings.length}
            </span>
          )}
        </div>
        <div className="flex items-center gap-1.5">
          <button
            type="button"
            onClick={() => {
              const next = !showAudit;
              setShowAudit(next);
              if (next) {
                setAuditFilterFindingId(null);
                onRefreshAudit(currentRun?.run_id);
              }
            }}
            data-testid="toggle-audit-btn"
            title="View append-only audit trail"
            className={`inline-flex items-center gap-1 px-2 py-0.5 rounded text-[11px] font-medium border transition-colors ${
              showAudit
                ? "bg-sky-950/60 text-sky-300 border-sky-700/60"
                : "bg-[#1e2330] text-slate-300 border-[#2f374a] hover:bg-[#272e3f]"
            }`}
          >
            <History className="w-3 h-3" />
            <span>Audit</span>
          </button>
          <button
            type="button"
            onClick={onRunAnalysis}
            disabled={loading}
            className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-[11px] font-medium bg-blue-600 hover:bg-blue-500 disabled:opacity-50 text-white transition-colors"
          >
            <Play className="w-3 h-3" />
            <span>{loading ? "Analyzing..." : "Analyze"}</span>
          </button>
        </div>
      </div>

      <div className="flex-1 overflow-y-auto p-2.5 space-y-3">
        {/* Phase 5 Patch Generation & Safe Application Notice */}
        <div className="p-2 rounded bg-[#141a26] border border-[#263248] flex items-start gap-2 text-[11px] text-slate-300">
          <Info className="w-3.5 h-3.5 text-sky-400 shrink-0 mt-0.5" />
          <span>
            <strong>Phase 5 Patch Review:</strong> Eligible verified findings can generate a
            localized diff. Patch approval and atomic file application are separate explicit steps.
          </span>
        </div>

        {/* Decision Feedback Banner */}
        {decisionFeedback && (
          <div
            data-testid="decision-feedback-banner"
            className={`p-2 rounded border text-[11px] flex items-start gap-2 ${
              decisionFeedback.type === "success"
                ? "bg-emerald-950/40 border-emerald-800/60 text-emerald-200"
                : "bg-rose-950/40 border-rose-800/60 text-rose-200"
            }`}
          >
            {decisionFeedback.type === "success" ? (
              <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400 shrink-0 mt-0.5" />
            ) : (
              <AlertTriangle className="w-3.5 h-3.5 text-rose-400 shrink-0 mt-0.5" />
            )}
            <span>{decisionFeedback.message}</span>
          </div>
        )}

        {/* Metrics Summary */}
        <AnalysisSummary
          summary={currentRun?.summary ?? null}
          runApprovalSummary={currentRun?.run_approval_summary ?? null}
          providerUnconfigured={currentRun?.provider_unconfigured}
        />

        {/* Audit History Drawer */}
        {showAudit && (
          <div
            className="p-2.5 rounded border border-[#293245] bg-[#0e1118] space-y-2"
            data-testid="audit-history-panel"
          >
            <div className="flex items-center justify-between">
              <span className="text-[10px] font-semibold uppercase tracking-wider text-sky-300">
                Append-Only Audit Trail{" "}
                {auditFilterFindingId ? "(Finding Filtered)" : "(Run / All)"}
              </span>
              <button
                type="button"
                onClick={() =>
                  onRefreshAudit(currentRun?.run_id, auditFilterFindingId ?? undefined)
                }
                className="text-[10px] text-slate-400 hover:text-slate-200 flex items-center gap-1"
              >
                <RotateCcw className="w-3 h-3" />
                Refresh
              </button>
            </div>
            {auditLoading ? (
              <div className="text-[11px] text-slate-500">Loading audit entries...</div>
            ) : auditEntries.length === 0 ? (
              <div className="text-[11px] text-slate-500">No audit entries recorded yet.</div>
            ) : (
              <div className="space-y-1.5 max-h-56 overflow-y-auto pr-1">
                {auditEntries.map((entry) => (
                  <div
                    key={entry.audit_id}
                    className="p-1.5 rounded bg-[#141824] border border-[#222838] text-[10px] font-mono space-y-0.5"
                  >
                    <div className="flex items-center justify-between text-slate-300">
                      <span className="text-sky-300 font-semibold">
                        #{entry.sequence_no ?? "?"} {entry.event_type}
                      </span>
                      <span className="text-slate-500">{entry.actor}</span>
                    </div>
                    <div className="text-slate-400 truncate">
                      finding: {entry.finding_id} | rules: {entry.rules_version}
                    </div>
                    <div className="text-slate-500 truncate">
                      {JSON.stringify(entry.payload)}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}

        {/* Empty / Unanalyzed State */}
        {!currentRun && !loading && (
          <div className="text-center py-8 px-4 space-y-2 border border-dashed border-[#262c3b] rounded">
            <ShieldAlert className="w-6 h-6 text-slate-500 mx-auto" />
            <div className="text-xs font-medium text-slate-300">No Analysis Run Yet</div>
            <p className="text-[11px] text-slate-500 max-w-[240px] mx-auto leading-relaxed">
              Select an analysis scope above and click <strong>Analyze Changes</strong> to run the
              multi-agent detection and risk classification pipeline.
            </p>
          </div>
        )}

        {/* Clean Scan State */}
        {currentRun && currentRun.status === "completed" && findings.length === 0 && (
          <div className="p-3 bg-emerald-950/20 border border-emerald-800/40 rounded space-y-1.5">
            <div className="flex items-center gap-1.5 text-xs font-semibold text-emerald-300">
              <CheckCircle2 className="w-4 h-4 text-emerald-400" />
              <span>No Issues Detected</span>
            </div>
            <p className="text-[11px] text-slate-400 leading-relaxed">
              The Logic Analysis Agent and independent Reviewer inspected the selected scope and
              found no verified defects.
            </p>
            <div className="text-[10px] text-slate-500 pt-1 border-t border-emerald-950/40 italic">
              Note: Automated analysis cannot guarantee the complete absence of bugs.
            </div>
          </div>
        )}

        {/* Accepted Findings List */}
        {findings.length > 0 && (
          <div className="space-y-2">
            <div className="text-[10px] font-semibold uppercase tracking-wider text-slate-400 px-1">
              Assessed Findings ({findings.length})
            </div>
            {findings.map((f) => {
              const sevCls = SEVERITY_COLORS[f.severity] || SEVERITY_COLORS.Medium;
              const isExpanded = expandedId === f.finding_id;
              const risk = f.risk_assessment;
              const policy = f.policy_decision;
              const approval = f.approval_record;

              const riskCls = risk ? RISK_COLORS[risk.risk_level] : "";
              const policyInfo = policy ? POLICY_BADGES[policy.outcome] : null;

              const approvalState = approval?.state ?? "PENDING";
              const isBlocked = approvalState === "BLOCKED" || policy?.outcome === "BLOCK";
              const isStale = Boolean(approval?.is_stale) || approvalState === "STALE";
              const isNotApplicable = approvalState === "NOT_APPLICABLE";
              const isTerminal = approvalState === "APPROVED" || approvalState === "REJECTED";
              const actionsDisabled =
                isBlocked ||
                isStale ||
                isNotApplicable ||
                isTerminal ||
                decisionLoadingId === f.finding_id;

              const disabledReason = isBlocked
                ? "Disabled: Blocked by non-overridable safety policy."
                : isStale
                  ? "Disabled: Finding decision is stale (superseded by newer run)."
                  : isNotApplicable
                    ? "Disabled: ALLOW_AUTO_FIX requires no manual approval."
                    : isTerminal
                      ? `Disabled: Finding is already in terminal state (${approvalState}).`
                      : undefined;

              const commentVal = commentsByFinding[f.finding_id] ?? "";

              return (
                <div
                  key={f.finding_id}
                  data-testid={`finding-card-${f.finding_id}`}
                  className="rounded border border-[#252c3d] bg-[#141824] hover:border-[#323d57] transition-colors"
                >
                  {/* Card Header */}
                  <div
                    className="p-2.5 cursor-pointer flex items-start gap-2 select-none"
                    onClick={() => toggleExpand(f.finding_id)}
                  >
                    <button type="button" className="text-slate-400 mt-0.5 hover:text-slate-200">
                      {isExpanded ? (
                        <ChevronDown className="w-3.5 h-3.5" />
                      ) : (
                        <ChevronRight className="w-3.5 h-3.5" />
                      )}
                    </button>

                    <div className="min-w-0 flex-1 space-y-1.5">
                      <div className="flex items-center justify-between gap-1.5">
                        <span className="text-xs font-medium text-slate-100 truncate">
                          {f.title}
                        </span>
                        <div className="flex items-center gap-1 shrink-0">
                          {risk && (
                            <span
                              data-testid={`risk-badge-${f.finding_id}`}
                              className={`px-1.5 py-0.5 rounded text-[9px] font-mono font-semibold border ${riskCls}`}
                            >
                              {risk.risk_level} {risk.risk_score}
                            </span>
                          )}
                          <span
                            className={`px-1.5 py-0.5 rounded text-[9px] font-mono border ${sevCls}`}
                          >
                            {f.severity}
                          </span>
                        </div>
                      </div>

                      <div className="flex items-center justify-between gap-1 text-[11px] text-slate-400">
                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            if (f.line_start) onRevealLine(f.file_path, f.line_start);
                          }}
                          className="font-mono text-sky-400 hover:text-sky-300 hover:underline flex items-center gap-1 truncate"
                          title="Click to jump to line in editor"
                        >
                          <FileCode className="w-3 h-3 shrink-0" />
                          <span>
                            {f.file_path}:{f.line_start ?? "?"}
                          </span>
                        </button>
                        <div className="flex items-center gap-1 shrink-0">
                          {policyInfo && (
                            <span
                              data-testid={`policy-badge-${f.finding_id}`}
                              className={`px-1.5 py-0.5 rounded text-[9px] font-mono border ${policyInfo.cls}`}
                            >
                              {policyInfo.label}
                            </span>
                          )}
                          <span
                            data-testid={`approval-state-${f.finding_id}`}
                            className="px-1.5 py-0.5 rounded text-[9px] font-mono bg-[#1a202d] text-slate-300 border border-[#2c3548]"
                          >
                            {approvalState}
                          </span>
                        </div>
                      </div>
                    </div>
                  </div>

                  {/* Expanded Body */}
                  {isExpanded && (
                    <div className="px-3 pb-3 pt-2 border-t border-[#1d2333] space-y-2.5 text-xs">
                      {/* Risk Explanation & Per-Factor Breakdown */}
                      {risk && (
                        <div className="p-2 rounded bg-[#0f131c] border border-[#21293b] space-y-1.5">
                          <div className="flex items-center justify-between text-[10px] font-mono">
                            <span className="text-slate-300 font-semibold">
                              Risk Breakdown ({risk.risk_score}/100 — {risk.risk_level})
                            </span>
                            <span className="text-slate-500">{risk.rules_version}</span>
                          </div>
                          <div className="space-y-1">
                            {risk.factors
                              .filter((fac) => fac.points !== 0)
                              .map((fac) => (
                                <div
                                  key={fac.factor_name}
                                  className="flex items-start justify-between gap-2 text-[10px] font-mono"
                                >
                                  <span className="text-slate-400">
                                    {fac.factor_name}:{" "}
                                    <span className="text-slate-500">{fac.evidence}</span>
                                  </span>
                                  <span
                                    className={
                                      fac.points > 0 ? "text-amber-300" : "text-sky-300"
                                    }
                                  >
                                    {fac.points > 0 ? `+${fac.points}` : fac.points}
                                  </span>
                                </div>
                              ))}
                          </div>
                          {policy && (
                            <div className="pt-1 border-t border-[#1e2433] text-[10px] text-slate-300">
                              <strong className="text-slate-400">Policy:</strong> {policy.reason}
                            </div>
                          )}
                        </div>
                      )}

                      {/* Evidence & Bug Details */}
                      {f.evidence && (
                        <div className="space-y-1">
                          <div className="text-[10px] uppercase font-mono text-slate-500">
                            Cited Evidence:
                          </div>
                          <pre className="p-2 rounded bg-[#0b0e14] border border-[#202738] text-[11px] font-mono text-amber-200 overflow-x-auto whitespace-pre-wrap">
                            {f.evidence}
                          </pre>
                        </div>
                      )}

                      <div className="space-y-1">
                        <div className="text-[10px] uppercase font-mono text-slate-500">
                          Why it is a bug:
                        </div>
                        <p className="text-[11px] text-rose-300 leading-relaxed">
                          {f.why_it_is_a_bug}
                        </p>
                      </div>

                      {f.reviewer_notes && (
                        <div className="pt-1 border-t border-[#1e2330] space-y-0.5">
                          <div className="text-[10px] uppercase font-mono text-slate-500">
                            Reviewer Verdict:{" "}
                            <strong className="text-emerald-400">
                              {f.review_status ?? "confirmed"}
                            </strong>{" "}
                            | Confidence: {f.confidence}
                          </div>
                          <p className="text-[10px] text-slate-400 font-mono">
                            {f.reviewer_notes}
                          </p>
                        </div>
                      )}

                      {/* HITL Decision Controls */}
                      <div
                        className="pt-2 border-t border-[#23293a] space-y-2"
                        data-testid={`hitl-controls-${f.finding_id}`}
                      >
                        <div className="flex items-center justify-between text-[10px] font-mono text-slate-400">
                          <span>HITL Decision ({approvalState})</span>
                          <button
                            type="button"
                            onClick={() => {
                              setShowAudit(true);
                              setAuditFilterFindingId(f.finding_id);
                              onRefreshAudit(f.risk_assessment?.run_id, f.finding_id);
                            }}
                            className="text-sky-400 hover:underline flex items-center gap-1"
                          >
                            <History className="w-3 h-3" />
                            Finding Audit
                          </button>
                        </div>

                        {disabledReason && (
                          <div className="text-[10px] font-mono text-amber-300 bg-amber-950/30 border border-amber-800/50 rounded px-2 py-1 flex items-center gap-1.5">
                            <Ban className="w-3 h-3 shrink-0" />
                            <span>{disabledReason}</span>
                          </div>
                        )}

                        <input
                          type="text"
                          value={commentVal}
                          disabled={actionsDisabled}
                          onChange={(e) =>
                            setCommentsByFinding((prev) => ({
                              ...prev,
                              [f.finding_id]: e.target.value,
                            }))
                          }
                          placeholder="Optional comment (required for Request Changes)..."
                          className="w-full px-2 py-1 rounded bg-[#0b0e14] border border-[#262e42] text-[11px] text-slate-200 placeholder:text-slate-600 focus:outline-none focus:border-sky-500 disabled:opacity-50"
                        />

                        <div className="flex items-center gap-1.5">
                          <button
                            type="button"
                            disabled={actionsDisabled}
                            title={disabledReason ?? "Record APPROVE decision (no code changes)"}
                            data-testid={`approve-btn-${f.finding_id}`}
                            onClick={() =>
                              onSubmitDecision(f.finding_id, "APPROVE", commentVal)
                            }
                            className="flex-1 inline-flex items-center justify-center gap-1 px-2 py-1 rounded text-[11px] font-medium bg-emerald-700 hover:bg-emerald-600 disabled:bg-[#1a1f2c] disabled:text-slate-500 text-white transition-colors"
                          >
                            <ShieldCheck className="w-3 h-3" />
                            Approve
                          </button>
                          <button
                            type="button"
                            disabled={actionsDisabled}
                            title={disabledReason ?? "Request changes (comment required)"}
                            data-testid={`request-changes-btn-${f.finding_id}`}
                            onClick={() =>
                              onSubmitDecision(f.finding_id, "REQUEST_CHANGES", commentVal)
                            }
                            className="flex-1 inline-flex items-center justify-center gap-1 px-2 py-1 rounded text-[11px] font-medium bg-amber-700 hover:bg-amber-600 disabled:bg-[#1a1f2c] disabled:text-slate-500 text-white transition-colors"
                          >
                            <RotateCcw className="w-3 h-3" />
                            Request Changes
                          </button>
                          <button
                            type="button"
                            disabled={actionsDisabled}
                            title={disabledReason ?? "Record REJECT decision"}
                            data-testid={`reject-btn-${f.finding_id}`}
                            onClick={() =>
                              onSubmitDecision(f.finding_id, "REJECT", commentVal)
                            }
                            className="flex-1 inline-flex items-center justify-center gap-1 px-2 py-1 rounded text-[11px] font-medium bg-rose-700 hover:bg-rose-600 disabled:bg-[#1a1f2c] disabled:text-slate-500 text-white transition-colors"
                          >
                            <XCircle className="w-3 h-3" />
                            Reject
                          </button>
                        </div>
                      </div>

                      {/* Phase 5 Patch Generation & Diff Review */}
                      {(() => {
                        const existingPatch = patchesByFinding[f.finding_id];
                        const isGeneratingPatch = patchLoadingFindingId === f.finding_id;
                        const hasHardFlag =
                          policy?.outcome === "BLOCK" ||
                          policy?.hard_block ||
                          risk?.risk_level === "CRITICAL" ||
                          risk?.impact_flags.destructive_operation ||
                          risk?.impact_flags.database_schema ||
                          risk?.impact_flags.sensitive_area ||
                          risk?.impact_flags.infrastructure;
                        const needsFindingApproval =
                          (policy?.outcome === "REQUIRE_REVIEW" ||
                            policy?.outcome === "REQUIRE_APPROVAL") &&
                          approvalState !== "APPROVED";
                        const patchDisabledReason = hasHardFlag
                          ? "Blocked by hard safety policy (CRITICAL / destructive / DB / auth / infra)."
                          : needsFindingApproval
                            ? "Approve finding first before generating a patch."
                            : approvalState === "STALE"
                              ? "Finding is STALE; re-run analysis before generating a patch."
                              : null;

                        return (
                          <div
                            className="pt-2 border-t border-[#23293a] flex items-center justify-between gap-2"
                            data-testid={`patch-controls-${f.finding_id}`}
                          >
                            {existingPatch ? (
                              <div className="flex items-center gap-2 flex-1 justify-between">
                                <span
                                  data-testid={`patch-status-${f.finding_id}`}
                                  className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-[#182032] text-sky-300 border border-[#2a3650]"
                                >
                                  Patch: {existingPatch.status}
                                </span>
                                <div className="flex items-center gap-1.5">
                                  <button
                                    type="button"
                                    onClick={() => onOpenPatchReview(existingPatch)}
                                    data-testid={`review-patch-btn-${f.finding_id}`}
                                    className="inline-flex items-center gap-1 px-2.5 py-1 rounded text-[11px] font-medium bg-sky-700 hover:bg-sky-600 text-white transition-colors"
                                  >
                                    <Eye className="w-3 h-3" />
                                    Review Diff
                                  </button>
                                  {existingPatch.status === "STALE" && (
                                    <button
                                      type="button"
                                      disabled={isGeneratingPatch || Boolean(patchDisabledReason)}
                                      onClick={() => onGeneratePatch(f.finding_id, true)}
                                      data-testid={`regenerate-patch-btn-${f.finding_id}`}
                                      className="inline-flex items-center gap-1 px-2 py-1 rounded text-[11px] font-medium bg-amber-700 hover:bg-amber-600 text-white transition-colors"
                                    >
                                      Regenerate
                                    </button>
                                  )}
                                </div>
                              </div>
                            ) : (
                              <button
                                type="button"
                                disabled={isGeneratingPatch || Boolean(patchDisabledReason)}
                                title={
                                  patchDisabledReason ??
                                  "Generate a localized, reviewable patch proposal"
                                }
                                onClick={() => onGeneratePatch(f.finding_id)}
                                data-testid={`generate-patch-btn-${f.finding_id}`}
                                className="w-full inline-flex items-center justify-center gap-1.5 px-2.5 py-1.5 rounded text-[11px] font-medium bg-indigo-700 hover:bg-indigo-600 disabled:bg-[#1a1f2c] disabled:text-slate-500 text-white transition-colors"
                              >
                                {isGeneratingPatch ? (
                                  <Loader2 className="w-3 h-3 animate-spin" />
                                ) : (
                                  <Wrench className="w-3 h-3" />
                                )}
                                <span>
                                  {isGeneratingPatch ? "Generating Patch..." : "Generate Fix"}
                                </span>
                              </button>
                            )}
                          </div>
                        );
                      })()}

                      {/* Phase 6 MVP: Test Generation, Review & Validation */}
                      {(() => {
                        const existingPatch = patchesByFinding[f.finding_id];
                        const existingTest = testProposalsByFinding[f.finding_id];
                        const isGeneratingTest = testLoadingFindingId === f.finding_id;
                        const testBlocked =
                          policy?.outcome === "BLOCK" || policy?.hard_block;

                        return (
                          <div
                            className="pt-2 border-t border-[#23293a] flex items-center justify-between gap-2"
                            data-testid={`test-controls-${f.finding_id}`}
                          >
                            {existingTest ? (
                              <div className="flex items-center gap-2 flex-1 justify-between">
                                <span className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-[#152222] text-emerald-300 border border-[#24443d]">
                                  Tests: {existingTest.status}
                                </span>
                                <div className="flex items-center gap-1.5">
                                  <button
                                    type="button"
                                    onClick={() => onOpenTestReview(existingTest)}
                                    data-testid={`review-tests-btn-${f.finding_id}`}
                                    className="inline-flex items-center gap-1 px-2.5 py-1 rounded text-[11px] font-medium bg-emerald-700 hover:bg-emerald-600 text-white"
                                  >
                                    <Eye className="w-3 h-3" />
                                    Review Tests
                                  </button>
                                  {existingTest.status === "APPLIED" && (
                                    <button
                                      type="button"
                                      onClick={() =>
                                        onRunValidation(
                                          f.finding_id,
                                          existingPatch?.patch_id,
                                          existingTest.test_proposal_id
                                        )
                                      }
                                      data-testid={`run-validation-btn-${f.finding_id}`}
                                      className="inline-flex items-center gap-1 px-2.5 py-1 rounded text-[11px] font-medium bg-sky-700 hover:bg-sky-600 text-white"
                                    >
                                      <Play className="w-3 h-3" />
                                      Validate
                                    </button>
                                  )}
                                </div>
                              </div>
                            ) : (
                              <button
                                type="button"
                                disabled={isGeneratingTest || Boolean(testBlocked)}
                                title={
                                  testBlocked
                                    ? "Blocked findings cannot generate tests"
                                    : "Generate deterministic pytest unit tests"
                                }
                                onClick={() =>
                                  onGenerateTests(f.finding_id, existingPatch?.patch_id)
                                }
                                data-testid={`generate-tests-btn-${f.finding_id}`}
                                className="w-full inline-flex items-center justify-center gap-1.5 px-2.5 py-1.5 rounded text-[11px] font-medium bg-emerald-800 hover:bg-emerald-700 disabled:bg-[#1a1f2c] disabled:text-slate-500 text-white transition-colors"
                              >
                                {isGeneratingTest ? (
                                  <Loader2 className="w-3 h-3 animate-spin" />
                                ) : (
                                  <FlaskConical className="w-3 h-3" />
                                )}
                                <span>
                                  {isGeneratingTest ? "Generating Tests..." : "Generate Tests"}
                                </span>
                              </button>
                            )}
                          </div>
                        );
                      })()}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )}

        {/* Rejected Findings Accordion */}
        {rejected.length > 0 && (
          <div className="pt-2 border-t border-[#232836] space-y-2">
            <button
              type="button"
              onClick={() => setShowRejected((prev) => !prev)}
              className="w-full flex items-center justify-between text-[10px] font-mono text-slate-500 hover:text-slate-400 py-1"
            >
              <span>Rejected by Reviewer ({rejected.length})</span>
              {showRejected ? <EyeOff className="w-3 h-3" /> : <Eye className="w-3 h-3" />}
            </button>

            {showRejected && (
              <div className="space-y-1.5">
                {rejected.map((rf) => (
                  <div
                    key={rf.finding_id}
                    className="p-2 rounded border border-[#232633] bg-[#0f1219] text-[11px] space-y-1 opacity-70"
                  >
                    <div className="flex items-center justify-between text-slate-400">
                      <span className="font-medium line-through">{rf.title}</span>
                      <span className="text-[9px] font-mono text-rose-400">REJECTED</span>
                    </div>
                    <p className="text-[10px] text-slate-500 font-mono">
                      Reason: {rf.reviewer_notes || "Unverified evidence or invalid reasoning."}
                    </p>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
