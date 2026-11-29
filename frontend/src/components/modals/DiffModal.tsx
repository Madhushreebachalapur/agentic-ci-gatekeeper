import { GitCompare, Loader2, X } from "lucide-react";
import type { GitDiffResponse } from "../../types/ide";

interface DiffModalProps {
  open: boolean;
  loading: boolean;
  error: string | null;
  data: GitDiffResponse | null;
  onClose: () => void;
}

export function DiffModal({
  open,
  loading,
  error,
  data,
  onClose,
}: DiffModalProps) {
  if (!open) return null;

  return (
    <div
      className="fixed inset-0 z-50 bg-black/70 flex items-center justify-center p-4"
      data-testid="diff-modal"
    >
      <div className="w-full max-w-4xl bg-[#151821] border border-[#2d3548] rounded-md shadow-2xl flex flex-col max-h-[85vh]">
        <div className="px-4 py-2.5 border-b border-[#272d3b] flex items-center justify-between">
          <div className="flex items-center gap-2 text-xs font-mono text-slate-200">
            <GitCompare className="w-4 h-4 text-sky-400" />
            <span>
              Read-Only Diff{data?.path ? `: ${data.path}` : ""}
            </span>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1 rounded hover:bg-[#232836] text-slate-400 hover:text-slate-200"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="flex-1 overflow-auto p-3 bg-[#0f1117] font-mono text-xs">
          {loading ? (
            <div className="flex items-center gap-2 text-slate-400 p-4">
              <Loader2 className="w-4 h-4 animate-spin" />
              Loading Git diff...
            </div>
          ) : error ? (
            <div className="p-3 rounded bg-rose-950/50 border border-rose-800/60 text-rose-200">
              {error}
            </div>
          ) : data && !data.has_diff ? (
            <div className="text-slate-400 p-3">
              {data.message || "No diff output available."}
            </div>
          ) : (
            <div className="space-y-0.5">
              {(data?.diff ?? "").split("\n").map((line, i) => {
                const cls = line.startsWith("+") && !line.startsWith("+++")
                  ? "text-emerald-300 bg-emerald-950/30"
                  : line.startsWith("-") && !line.startsWith("---")
                    ? "text-rose-300 bg-rose-950/30"
                    : line.startsWith("@@")
                      ? "text-sky-300 bg-sky-950/20"
                      : "text-slate-400";
                return (
                  <div key={i} className={`px-2 whitespace-pre-wrap break-all ${cls}`}>
                    {line || " "}
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

