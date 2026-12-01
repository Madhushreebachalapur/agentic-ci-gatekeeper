import Editor from "@monaco-editor/react";
import {
  AlertTriangle,
  CheckCircle2,
  FlaskConical,
  Loader2,
  Play,
  ShieldCheck,
  X,
  XCircle,
} from "lucide-react";
import { useState } from "react";
import type { IdeSettings, TestProposal } from "../../types/ide";

interface TestReviewModalProps {
  proposal: TestProposal | null;
  settings: IdeSettings;
  isDirtyInEditor: boolean;
  actionLoading: boolean;
  feedback: { type: "success" | "error"; message: string } | null;
  onClose: () => void;
  onApprove: (id: string, comment: string) => void;
  onReject: (id: string, comment: string) => void;
  onApply: (id: string) => void;
}

export function TestReviewModal({
  proposal,
  settings,
  isDirtyInEditor,
  actionLoading,
  feedback,
  onClose,
  onApprove,
  onReject,
  onApply,
}: TestReviewModalProps) {
  const [comment, setComment] = useState("");

  if (!proposal) return null;

  const canApprove =
    !actionLoading &&
    (proposal.status === "PENDING_REVIEW" || proposal.status === "GENERATED");
  const canReject =
    !actionLoading &&
    (proposal.status === "PENDING_REVIEW" ||
      proposal.status === "GENERATED" ||
      proposal.status === "APPROVED");
  const canApply =
    !actionLoading && proposal.status === "APPROVED" && !isDirtyInEditor;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4"
      data-testid="test-review-modal"
    >
      <div className="w-full max-w-5xl h-[85vh] flex flex-col rounded-lg border border-[#2a3142] bg-[#131722] text-slate-200 shadow-2xl overflow-hidden">
        {/* Header */}
        <div className="px-4 py-3 border-b border-[#242a38] bg-[#171c28] flex items-center justify-between gap-3 shrink-0">
          <div className="min-w-0 flex items-center gap-2.5">
            <FlaskConical className="w-4 h-4 text-emerald-400 shrink-0" />
            <div className="min-w-0">
              <div className="flex items-center gap-2 flex-wrap">
                <span className="text-xs font-semibold text-slate-100">
                  Test Proposal: {proposal.target_test_file}
                </span>
                <span
                  data-testid="test-modal-status"
                  className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-[#1b2232] text-amber-300 border border-[#2e384f]"
                >
                  {proposal.status}
                </span>
                <span className="text-[10px] font-mono text-slate-400">
                  {proposal.test_cases.length} test(s) | {proposal.model}
                </span>
              </div>
              <div className="text-[10px] font-mono text-slate-400 mt-0.5">
                AST Scan:{" "}
                {proposal.validation_results.valid ? "Passed" : "Failed"} |
                Target Symbol:{" "}
                {proposal.validation_results.exercises_target_symbol
                  ? "Referenced"
                  : "Missing"}
              </div>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1 rounded hover:bg-[#232938] text-slate-400 hover:text-slate-200"
            aria-label="Close test review"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Feedback & Warnings */}
        <div className="px-4 pt-2.5 space-y-1.5 shrink-0">
          {feedback && (
            <div
              className={`px-3 py-1.5 rounded border text-xs flex items-center gap-2 ${
                feedback.type === "success"
                  ? "bg-emerald-950/50 border-emerald-700/60 text-emerald-300"
                  : "bg-rose-950/50 border-rose-700/60 text-rose-300"
              }`}
            >
              {feedback.type === "success" ? (
                <CheckCircle2 className="w-3.5 h-3.5 shrink-0" />
              ) : (
                <AlertTriangle className="w-3.5 h-3.5 shrink-0" />
              )}
              <span>{feedback.message}</span>
            </div>
          )}

          {isDirtyInEditor && proposal.status !== "APPLIED" && (
            <div className="px-3 py-1.5 rounded border border-amber-700/60 bg-amber-950/40 text-amber-200 text-xs">
              Target test file has unsaved edits in the IDE. Save or discard before applying.
            </div>
          )}
        </div>

        {/* Test Cases & Intents */}
        {proposal.test_cases.length > 0 && (
          <div className="px-4 pt-2 flex flex-wrap gap-1.5 shrink-0">
            {proposal.test_cases.map((tc) => (
              <span
                key={tc.name}
                title={tc.description}
                className="text-[10px] font-mono px-2 py-0.5 rounded bg-[#182032] border border-[#2a3650] text-slate-300"
              >
                {tc.name} <span className="text-sky-400">({tc.intent})</span>
              </span>
            ))}
          </div>
        )}

        {/* Monaco Editor Preview */}
        <div className="flex-1 min-h-0 m-4 mb-2 rounded border border-[#242b3c] overflow-hidden bg-[#0e1118]">
          <Editor
            height="100%"
            language="python"
            value={proposal.test_code}
            theme="vs-dark"
            options={{
              readOnly: true,
              fontSize: settings.fontSize,
              minimap: { enabled: false },
              scrollBeyondLastLine: false,
            }}
          />
        </div>

        {/* Heuristic Disclaimer */}
        <div className="px-4 py-1.5 text-[10px] text-slate-400 border-t border-[#222836] bg-[#10141e] shrink-0">
          {proposal.coverage_notes && (
            <div className="text-slate-300 mb-0.5">{proposal.coverage_notes}</div>
          )}
          <div className="text-slate-500">
            {proposal.validation_results.heuristic_disclaimer}
          </div>
        </div>

        {/* Footer Actions */}
        <div className="px-4 py-3 border-t border-[#242a38] bg-[#161b27] flex flex-wrap items-center justify-between gap-2 shrink-0">
          <input
            type="text"
            value={comment}
            disabled={!canApprove && !canReject}
            onChange={(e) => setComment(e.target.value)}
            placeholder="Optional test review comment..."
            className="flex-1 min-w-[200px] px-2.5 py-1.5 rounded bg-[#0c0f16] border border-[#283044] text-xs text-slate-200 placeholder:text-slate-600 focus:outline-none focus:border-sky-500 disabled:opacity-50"
          />
          <div className="flex items-center gap-2">
            <button
              type="button"
              disabled={!canApprove}
              onClick={() => onApprove(proposal.test_proposal_id, comment)}
              data-testid="approve-test-btn"
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded text-xs font-medium bg-emerald-700 hover:bg-emerald-600 disabled:bg-[#1b202d] disabled:text-slate-500 text-white"
            >
              <ShieldCheck className="w-3.5 h-3.5" />
              Approve Tests
            </button>
            <button
              type="button"
              disabled={!canReject}
              onClick={() => onReject(proposal.test_proposal_id, comment)}
              data-testid="reject-test-btn"
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded text-xs font-medium bg-rose-700 hover:bg-rose-600 disabled:bg-[#1b202d] disabled:text-slate-500 text-white"
            >
              <XCircle className="w-3.5 h-3.5" />
              Reject Tests
            </button>
            <button
              type="button"
              disabled={!canApply}
              onClick={() => onApply(proposal.test_proposal_id)}
              data-testid="apply-test-btn"
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded text-xs font-medium bg-sky-600 hover:bg-sky-500 disabled:bg-[#1b202d] disabled:text-slate-500 text-white"
            >
              {actionLoading ? (
                <Loader2 className="w-3.5 h-3.5 animate-spin" />
              ) : (
                <Play className="w-3.5 h-3.5" />
              )}
              Apply Approved Tests
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
