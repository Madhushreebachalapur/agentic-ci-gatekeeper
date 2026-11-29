import {
  Bug,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Eye,
  EyeOff,
  FileCode,
  Play,
  ShieldAlert,
} from "lucide-react";
import { useState } from "react";
import type { AnalysisRunResponse, FindingSeverity } from "../../types/ide";
import { AnalysisSummary } from "./AnalysisSummary";

interface FindingsPanelProps {
  currentRun: AnalysisRunResponse | null;
  loading: boolean;
  onRunAnalysis: () => void;
  onRevealLine: (filePath: string, line: number) => void;
}

const SEVERITY_COLORS: Record<FindingSeverity, { bg: string; text: string; border: string }> = {
  Critical: { bg: "bg-rose-950/70", text: "text-rose-300", border: "border-rose-700/60" },
  High: { bg: "bg-orange-950/70", text: "text-orange-300", border: "border-orange-700/60" },
  Medium: { bg: "bg-amber-950/70", text: "text-amber-300", border: "border-amber-700/60" },
  Low: { bg: "bg-sky-950/70", text: "text-sky-300", border: "border-sky-700/60" },
  Informational: { bg: "bg-slate-800/70", text: "text-slate-300", border: "border-slate-700" },
};

export function FindingsPanel({
  currentRun,
  loading,
  onRunAnalysis,
  onRevealLine,
}: FindingsPanelProps) {
  const [expandedId, setExpandedId] = useState<string | null>(null);
  const [showRejected, setShowRejected] = useState(false);

  const findings = currentRun?.findings ?? [];
  const rejected = currentRun?.rejected_findings ?? [];

  const toggleExpand = (id: string) => {
    setExpandedId((prev) => (prev === id ? null : id));
  };

  return (
    <div className="h-full flex flex-col bg-[#11141c] text-slate-200 min-w-0" data-testid="findings-panel">
      {/* Header */}
      <div className="px-3 py-2 border-b border-[#232836] flex items-center justify-between shrink-0 bg-[#151821]">
        <div className="flex items-center gap-1.5">
          <Bug className="w-4 h-4 text-rose-400" />
          <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-300">
            Logic Findings
          </span>
          {findings.length > 0 && (
            <span className="px-1.5 py-0.2 rounded text-[10px] font-mono bg-rose-950/70 text-rose-300 border border-rose-800/60">
              {findings.length}
            </span>
          )}
        </div>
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

      <div className="flex-1 overflow-y-auto p-2.5 space-y-3">
        {/* Metrics Summary */}
        <AnalysisSummary
          summary={currentRun?.summary ?? null}
          providerUnconfigured={currentRun?.provider_unconfigured}
        />

        {/* Empty / Unanalyzed State */}
        {!currentRun && !loading && (
          <div className="text-center py-8 px-4 space-y-2 border border-dashed border-[#262c3b] rounded">
            <ShieldAlert className="w-6 h-6 text-slate-500 mx-auto" />
            <div className="text-xs font-medium text-slate-300">No Analysis Run Yet</div>
            <p className="text-[11px] text-slate-500 max-w-[240px] mx-auto leading-relaxed">
              Select an analysis scope above and click <strong>Analyze Changes</strong> to run the multi-agent detection pipeline.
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
              The Logic Analysis Agent and independent Reviewer inspected the selected scope and found no verified defects.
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
              Accepted Defects ({findings.length})
            </div>
            {findings.map((f) => {
              const sev = SEVERITY_COLORS[f.severity] || SEVERITY_COLORS.Medium;
              const isExpanded = expandedId === f.finding_id;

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

                    <div className="min-w-0 flex-1 space-y-1">
                      <div className="flex items-center justify-between gap-1.5">
                        <span className="text-xs font-medium text-slate-100 truncate">
                          {f.title}
                        </span>
                        <div className="flex items-center gap-1 shrink-0">
                          <span
                            className={`px-1.5 py-0.5 rounded text-[9px] font-mono border ${sev.bg} ${sev.text} ${sev.border}`}
                          >
                            {f.severity}
                          </span>
                          <span className="px-1.5 py-0.5 rounded text-[9px] font-mono bg-[#1b2230] text-slate-300 border border-[#2b354a]">
                            {f.confidence}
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
                        <span className="text-[10px] text-slate-500 font-mono">
                          {f.category}
                        </span>
                      </div>
                    </div>
                  </div>

                  {/* Expanded Body */}
                  {isExpanded && (
                    <div className="px-3 pb-3 pt-1 border-t border-[#1d2333] space-y-2 text-xs">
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
                          Description:
                        </div>
                        <p className="text-[11px] text-slate-300 leading-relaxed">
                          {f.description}
                        </p>
                      </div>

                      <div className="space-y-1">
                        <div className="text-[10px] uppercase font-mono text-slate-500">
                          Why it is a bug:
                        </div>
                        <p className="text-[11px] text-rose-300 leading-relaxed">
                          {f.why_it_is_a_bug}
                        </p>
                      </div>

                      {f.expected_behavior && (
                        <div className="grid grid-cols-2 gap-2 text-[11px] pt-1 border-t border-[#1e2330]">
                          <div>
                            <span className="text-slate-500 block text-[10px] uppercase font-mono">Expected:</span>
                            <span className="text-emerald-300">{f.expected_behavior}</span>
                          </div>
                          <div>
                            <span className="text-slate-500 block text-[10px] uppercase font-mono">Actual:</span>
                            <span className="text-rose-300">{f.actual_behavior}</span>
                          </div>
                        </div>
                      )}

                      {f.reviewer_notes && (
                        <div className="pt-1 border-t border-[#1e2330] space-y-0.5">
                          <div className="text-[10px] uppercase font-mono text-slate-500">
                            Reviewer Verdict: <strong className="text-emerald-400">{f.review_status ?? "confirmed"}</strong>
                          </div>
                          <p className="text-[10px] text-slate-400 font-mono">
                            {f.reviewer_notes}
                          </p>
                        </div>
                      )}

                      {f.suggested_fix_description && (
                        <div className="pt-1 border-t border-[#1e2330] space-y-0.5">
                          <div className="text-[10px] uppercase font-mono text-slate-500">
                            Suggested Fix (Informational only):
                          </div>
                          <p className="text-[11px] text-sky-200">
                            {f.suggested_fix_description}
                          </p>
                        </div>
                      )}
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
