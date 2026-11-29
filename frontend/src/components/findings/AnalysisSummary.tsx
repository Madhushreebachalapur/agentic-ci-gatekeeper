import { Clock, Cpu, FileCode, CheckCircle2, XCircle, AlertTriangle } from "lucide-react";
import type { AnalysisSummary as SummaryType } from "../../types/ide";

interface AnalysisSummaryProps {
  summary: SummaryType | null;
  providerUnconfigured?: boolean;
}

export function AnalysisSummary({ summary, providerUnconfigured }: AnalysisSummaryProps) {
  if (providerUnconfigured) {
    return (
      <div className="p-3 bg-amber-950/30 border border-amber-800/50 rounded text-xs text-amber-200 flex items-start gap-2">
        <AlertTriangle className="w-4 h-4 text-amber-400 shrink-0 mt-0.5" />
        <div>
          <div className="font-semibold">AI Analysis Unavailable</div>
          <div className="text-slate-400 text-[11px] mt-0.5">
            Provider not configured. Set <code className="text-amber-300">OPENAI_API_KEY</code> in{" "}
            <code className="text-amber-300">backend/.env</code> to enable live logic bug analysis.
          </div>
        </div>
      </div>
    );
  }

  if (!summary) return null;

  return (
    <div className="p-2.5 bg-[#12151e] border border-[#232938] rounded space-y-2 text-xs">
      <div className="flex items-center justify-between">
        <span className="font-semibold text-slate-300 uppercase tracking-wider text-[10px]">
          Analysis Metrics
        </span>
        <span
          className={`px-1.5 py-0.5 rounded text-[10px] font-mono border ${
            summary.status === "completed"
              ? "bg-emerald-950/60 text-emerald-300 border-emerald-800/60"
              : summary.status === "failed"
              ? "bg-rose-950/60 text-rose-300 border-rose-800/60"
              : "bg-sky-950/60 text-sky-300 border-sky-800/60"
          }`}
        >
          {summary.status.toUpperCase()}
        </span>
      </div>

      <div className="grid grid-cols-2 gap-2 text-[11px] font-mono text-slate-400">
        <div className="flex items-center gap-1.5">
          <FileCode className="w-3 h-3 text-sky-400" />
          <span>Files: <strong className="text-slate-200">{summary.files_analyzed}</strong></span>
        </div>
        <div className="flex items-center gap-1.5">
          <Clock className="w-3 h-3 text-amber-400" />
          <span>Duration: <strong className="text-slate-200">{summary.duration_ms ?? 0}ms</strong></span>
        </div>
        <div className="flex items-center gap-1.5">
          <CheckCircle2 className="w-3 h-3 text-emerald-400" />
          <span>Accepted: <strong className="text-emerald-300">{summary.findings_accepted}</strong></span>
        </div>
        <div className="flex items-center gap-1.5">
          <XCircle className="w-3 h-3 text-rose-400" />
          <span>Rejected: <strong className="text-rose-300">{summary.findings_rejected}</strong></span>
        </div>
      </div>

      <div className="pt-1 border-t border-[#1e2330] flex items-center justify-between text-[10px] text-slate-500 font-mono">
        <div className="flex items-center gap-1">
          <Cpu className="w-3 h-3 text-slate-400" />
          <span>{summary.provider || "unconfigured"} ({summary.model || "default"})</span>
        </div>
        <span>Items: {summary.context_items_retrieved}</span>
      </div>
    </div>
  );
}

