import { DiffEditor } from "@monaco-editor/react";
import {
  AlertTriangle,
  CheckCircle2,
  FileWarning,
  Loader2,
  Play,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  X,
  XCircle,
} from "lucide-react";
import { useState } from "react";
import type { IdeSettings, PatchProposal } from "../../types/ide";

interface PatchReviewModalProps {
  patch: PatchProposal | null;
  settings: IdeSettings;
  isDirtyInEditor: boolean;
  actionLoading: boolean;
  feedback: { type: "success" | "error"; message: string } | null;
  onClose: () => void;
  onApprove: (patchId: string, comment: string) => void;
  onReject: (patchId: string, comment: string) => void;
  onApply: (patchId: string) => void;
  onRegenerate: (findingId: string) => void;
}

function guessLanguage(filePath: string): string {
  const lower = filePath.toLowerCase();
  if (lower.endsWith(".py")) return "python";
  if (lower.endsWith(".ts") || lower.endsWith(".tsx")) return "typescript";
  if (lower.endsWith(".js") || lower.endsWith(".jsx")) return "javascript";
  if (lower.endsWith(".json")) return "json";
  if (lower.endsWith(".md")) return "markdown";
  return "plaintext";
}

export function PatchReviewModal({
  patch,
  settings,
  isDirtyInEditor,
  actionLoading,
  feedback,
  onClose,
  onApprove,
  onReject,
  onApply,
  onRegenerate,
}: PatchReviewModalProps) {
  const [comment, setComment] = useState("");

  if (!patch) return null;

  const canApprove =
    !actionLoading &&
    (patch.status === "PENDING_REVIEW" || patch.status === "GENERATED");
  const canReject =
    !actionLoading &&
    (patch.status === "PENDING_REVIEW" ||
      patch.status === "GENERATED" ||
      patch.status === "APPROVED");
  const canApply =
    !actionLoading && patch.status === "APPROVED" && !isDirtyInEditor;

  const applyDisabledReason =
    patch.status !== "APPROVED"
      ? `Requires explicit Patch Approval first (current status: ${patch.status})`
      : isDirtyInEditor
        ? "Target file has unsaved edits in the editor. Save or discard them before applying."
        : "Atomically apply this approved patch to disk";

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 p-4"
      data-testid="patch-review-modal"
    >
      <div className="w-full max-w-5xl h-[86vh] flex flex-col rounded-lg border border-[#2a3142] bg-[#131722] text-slate-200 shadow-2xl overflow-hidden">
        {/* Header */}
        <div className="px-4 py-3 border-b border-[#242a38] bg-[#171c28] flex items-center justify-between gap-3 shrink-0">
          <div className="min-w-0 flex items-center gap-2.5">
            <ShieldCheck className="w-4 h-4 text-sky-400 shrink-0" />
            <div className="min-w-0">
              <div className="flex items-center gap-2 flex-wrap">
                <span className="text-xs font-semibold text-slate-100">
                  Patch Review: {patch.file_path}
                </span>
                {patch.affected_symbol && (
                  <span className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-[#1f2636] text-sky-300 border border-[#2c354a]">
                    {patch.affected_symbol}
                  </span>
                )}
                <span
                  data-testid="patch-modal-status"
                  className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-[#1b2232] text-amber-300 border border-[#2e384f]"
                >
                  {patch.status}
                </span>
                <span className="text-[10px] font-mono text-emerald-400">
                  +{patch.lines_added}
                </span>
                <span className="text-[10px] font-mono text-rose-400">
                  -{patch.lines_removed}
                </span>
              </div>
              <div className="text-[10px] font-mono text-slate-400 mt-0.5">
                Risk: {patch.risk_level} ({patch.risk_score}/100) | Policy:{" "}
                {patch.policy_outcome} | Model: {patch.model || "n/a"} (
                {patch.prompt_version})
              </div>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1 rounded hover:bg-[#232938] text-slate-400 hover:text-slate-200"
            aria-label="Close patch review"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Banners & Feedback */}
        <div className="px-4 pt-2.5 space-y-2 shrink-0">
          {feedback && (
            <div
              data-testid="patch-modal-feedback"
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

          {isDirtyInEditor && patch.status !== "APPLIED" && (
            <div className="px-3 py-1.5 rounded border border-amber-700/60 bg-amber-950/40 text-amber-200 text-xs flex items-center gap-2">
              <FileWarning className="w-3.5 h-3.5 shrink-0 text-amber-400" />
              <span>
                Target file has unsaved changes in the IDE editor. Save or
                discard editor changes before applying this patch.
              </span>
            </div>
          )}

          {patch.status === "STALE" && (
            <div className="px-3 py-1.5 rounded border border-rose-700/60 bg-rose-950/40 text-rose-200 text-xs flex items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <ShieldAlert className="w-3.5 h-3.5 shrink-0 text-rose-400" />
                <span>
                  {patch.stale_reason ||
                    "File changed on disk since patch generation. Patch is STALE."}
                </span>
              </div>
              <button
                type="button"
                disabled={actionLoading}
                onClick={() => onRegenerate(patch.finding_id)}
                data-testid="regenerate-stale-patch-btn"
                className="inline-flex items-center gap-1 px-2 py-1 rounded text-[11px] font-medium bg-sky-700 hover:bg-sky-600 text-white shrink-0"
              >
                <RefreshCw className="w-3 h-3" />
                Regenerate
              </button>
            </div>
          )}
        </div>

        {/* Monaco Diff Editor */}
        <div className="flex-1 min-h-0 m-4 mb-2 rounded border border-[#242b3c] overflow-hidden bg-[#0e1118]">
          <DiffEditor
            height="100%"
            language={guessLanguage(patch.file_path)}
            original={patch.original_code}
            modified={patch.proposed_code}
            theme="vs-dark"
            options={{
              readOnly: true,
              renderSideBySide: true,
              fontSize: settings.fontSize,
              minimap: { enabled: false },
              scrollBeyondLastLine: false,
            }}
          />
        </div>

        {/* Explanation & Validation Metadata */}
        <div className="px-4 py-2 border-t border-[#222836] bg-[#10141e] grid grid-cols-1 md:grid-cols-3 gap-3 text-[11px] shrink-0 max-h-36 overflow-y-auto">
          <div>
            <div className="text-[10px] font-mono uppercase text-slate-500">
              What Was Wrong
            </div>
            <p className="text-slate-300 leading-snug mt-0.5">
              {patch.explanation || "N/A"}
            </p>
          </div>
          <div>
            <div className="text-[10px] font-mono uppercase text-slate-500">
              Fix Rationale
            </div>
            <p className="text-slate-300 leading-snug mt-0.5">
              {patch.fix_rationale || "N/A"}
            </p>
          </div>
          <div>
            <div className="text-[10px] font-mono uppercase text-slate-500">
              Side Effects & Validation
            </div>
            <p className="text-slate-300 leading-snug mt-0.5">
              {patch.side_effects || "None identified"}
            </p>
            <div className="text-[10px] font-mono text-slate-400 mt-1">
              AST Syntax:{" "}
              {patch.validation_results.syntax_checked ? "Passed" : "N/A"} |
              Safety Recheck:{" "}
              {patch.validation_results.safety_rechecked ? "Passed" : "N/A"}
            </div>
          </div>
        </div>

        {/* Footer Actions: Separate Approve / Reject / Apply */}
        <div className="px-4 py-3 border-t border-[#242a38] bg-[#161b27] flex flex-wrap items-center justify-between gap-2 shrink-0">
          <input
            type="text"
            value={comment}
            disabled={!canApprove && !canReject}
            onChange={(e) => setComment(e.target.value)}
            placeholder="Optional patch review comment..."
            className="flex-1 min-w-[200px] px-2.5 py-1.5 rounded bg-[#0c0f16] border border-[#283044] text-xs text-slate-200 placeholder:text-slate-600 focus:outline-none focus:border-sky-500 disabled:opacity-50"
          />

          <div className="flex items-center gap-2">
            <button
              type="button"
              disabled={!canApprove}
              onClick={() => onApprove(patch.patch_id, comment)}
              data-testid="approve-patch-btn"
              title="Approve patch (does NOT apply to disk)"
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded text-xs font-medium bg-emerald-700 hover:bg-emerald-600 disabled:bg-[#1b202d] disabled:text-slate-500 text-white transition-colors"
            >
              <ShieldCheck className="w-3.5 h-3.5" />
              Approve Patch
            </button>

            <button
              type="button"
              disabled={!canReject}
              onClick={() => onReject(patch.patch_id, comment)}
              data-testid="reject-patch-btn"
              title="Reject this patch proposal"
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded text-xs font-medium bg-rose-700 hover:bg-rose-600 disabled:bg-[#1b202d] disabled:text-slate-500 text-white transition-colors"
            >
              <XCircle className="w-3.5 h-3.5" />
              Reject Patch
            </button>

            <button
              type="button"
              disabled={!canApply}
              onClick={() => onApply(patch.patch_id)}
              data-testid="apply-patch-btn"
              title={applyDisabledReason}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded text-xs font-medium bg-sky-600 hover:bg-sky-500 disabled:bg-[#1b202d] disabled:text-slate-500 text-white transition-colors"
            >
              {actionLoading ? (
                <Loader2 className="w-3.5 h-3.5 animate-spin" />
              ) : (
                <Play className="w-3.5 h-3.5" />
              )}
              Apply Approved Patch
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
