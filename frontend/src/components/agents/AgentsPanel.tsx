import {
  AlertTriangle,
  Bot,
  Bug,
  CheckCircle2,
  FlaskConical,
  FolderSearch,
  GitPullRequestDraft,
  Loader2,
  Lock,
  ShieldAlert,
  Wrench,
} from "lucide-react";
import type { AgentSystemStatusResponse } from "../../types/ide";

interface AgentsPanelProps {
  agentStatus: AgentSystemStatusResponse | null;
}

const STAGE_ICONS: Record<string, typeof Bot> = {
  repository_context: FolderSearch,
  logic_analysis: Bug,
  code_correction: Wrench,
  unit_test_generation: FlaskConical,
  test_execution: CheckCircle2,
  risk_approval: ShieldAlert,
  commit_gate: GitPullRequestDraft,
};

export function AgentsPanel({ agentStatus }: AgentsPanelProps) {
  const stages = agentStatus?.stages ?? [];
  const repoStage = stages.find((s) => s.id === "repository_context");
  const isRunning =
    repoStage?.status === "scanning" || repoStage?.status === "analyzing";

  const statusBadge = (status: string) => {
    switch (status) {
      case "scanning":
      case "analyzing":
        return {
          text: status === "scanning" ? "Scanning" : "Analyzing",
          cls: "bg-sky-950/60 text-sky-300 border-sky-700/60",
        };
      case "completed":
        return {
          text: "Completed",
          cls: "bg-emerald-950/60 text-emerald-300 border-emerald-700/60",
        };
      case "failed":
        return {
          text: "Failed",
          cls: "bg-rose-950/60 text-rose-300 border-rose-700/60",
        };
      case "idle":
        return {
          text: "Idle",
          cls: "bg-[#1f2430] text-slate-300 border-[#2f3647]",
        };
      default:
        return {
          text: "Not implemented",
          cls: "bg-[#181c26] text-slate-500 border-[#262c3a]",
        };
    }
  };

  return (
    <aside
      className="h-full flex flex-col bg-[#151821] min-w-0"
      data-testid="agents-panel"
    >
      <div className="px-3 py-2 border-b border-[#232836] flex items-center justify-between shrink-0">
        <div className="flex items-center gap-1.5">
          <Bot className="w-4 h-4 text-sky-400" />
          <span className="text-[11px] font-semibold uppercase tracking-wider text-slate-300">
            AI Agents
          </span>
        </div>
        <span className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-[#1f2430] text-sky-300 border border-[#2c3344]">
          Phase 6 MVP
        </span>
      </div>

      {/* Honest Phase 6 MVP Banner */}
      <div className="m-2.5 p-2.5 rounded bg-[#191d27] border border-[#2b3243] space-y-1 shrink-0">
        <div className="flex items-center gap-1.5 text-xs font-medium text-sky-300">
          <FlaskConical className="w-3.5 h-3.5 shrink-0 text-emerald-400" />
          <span>Full Pipeline Active (Phase 6 MVP)</span>
        </div>
        <p className="text-[11px] text-slate-400 leading-relaxed">
          LLM Logic Analysis, Patch Generation & Unit Test Generation plus deterministic
          Risk/Policy, Isolated Pytest Execution, and Commit Gate are active.
        </p>
      </div>

      {/* Stage List */}
      <div className="flex-1 overflow-y-auto px-2.5 pb-3 space-y-1.5">
        {stages.map((stage, idx) => {
          const Icon = STAGE_ICONS[stage.id] ?? Bot;
          const badge = statusBadge(stage.status);
          const isRepoAgent = stage.id === "repository_context";

          const isImplementedStage =
            stage.id === "repository_context" ||
            stage.id === "logic_analysis" ||
            stage.id === "risk_approval" ||
            stage.id === "code_correction" ||
            stage.id === "unit_test_generation" ||
            stage.id === "test_execution" ||
            stage.id === "commit_gate";

          return (
            <div
              key={stage.id}
              data-testid={`agent-stage-${stage.id}`}
              className={`p-2 rounded border flex items-start gap-2 ${
                isRepoAgent
                  ? "bg-[#121723] border-[#2d384f]"
                  : "bg-[#11141c] border-[#232836]"
              }`}
            >
              <div className="mt-0.5 p-1 rounded bg-[#191d27] text-slate-400 border border-[#262c3b] shrink-0">
                {isRepoAgent && isRunning ? (
                  <Loader2 className="w-3.5 h-3.5 animate-spin text-sky-400" />
                ) : isRepoAgent && stage.status === "failed" ? (
                  <AlertTriangle className="w-3.5 h-3.5 text-rose-400" />
                ) : isImplementedStage ? (
                  <Icon className="w-3.5 h-3.5 text-sky-400" />
                ) : (
                  <Lock className="w-3.5 h-3.5 text-slate-500" />
                )}
              </div>

              <div className="min-w-0 flex-1 space-y-1">
                <div className="flex items-center justify-between gap-1.5">
                  <span className="text-xs font-medium text-slate-200 truncate">
                    {idx + 1}. {stage.name}
                  </span>
                  <span
                    data-testid={`agent-status-badge-${stage.id}`}
                    className={`text-[10px] font-mono px-1.5 py-0.5 rounded border shrink-0 ${badge.cls}`}
                  >
                    {badge.text}
                  </span>
                </div>

                <p className="text-[11px] text-slate-500 leading-snug">
                  {stage.description}
                </p>

                {isRepoAgent && stage.status_message && (
                  <div className="text-[10px] font-mono text-sky-300">
                    {stage.status_message}
                    {typeof stage.progress_percent === "number" &&
                    stage.progress_percent > 0
                      ? ` (${stage.progress_percent}%)`
                      : ""}
                  </div>
                )}

                {isRepoAgent &&
                  stage.status === "completed" &&
                  stage.stats &&
                  Object.keys(stage.stats).length > 0 && (
                    <div className="flex flex-wrap gap-1.5 pt-0.5 text-[10px] font-mono text-slate-400">
                      <span>files: {String(stage.stats.files_analyzed ?? 0)}</span>
                      <span>fn: {String(stage.stats.functions ?? 0)}</span>
                      <span>cls: {String(stage.stats.classes ?? 0)}</span>
                      <span>tests: {String(stage.stats.tests ?? 0)}</span>
                    </div>
                  )}
              </div>
            </div>
          );
        })}
      </div>
    </aside>
  );
}
