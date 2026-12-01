import {
  AlertCircle,
  ChevronDown,
  ChevronUp,
  FlaskConical,
  ScrollText,
  Terminal,
  Trash2,
} from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { ApiClientError, IdeApiClient } from "../../services/apiClient";
import type {
  AnalysisRunResponse,
  BottomPanelTab,
  CommitGateReport,
  OutputLogEntry,
  PatchProposal,
  ProjectMetadata,
  TestProposal,
  ValidationRun,
} from "../../types/ide";
import { formatTime } from "../../utils/formatters";

interface TerminalEntry {
  id: string;
  command: string;
  cwd: string;
  exitCode: number;
  stdout: string;
  stderr: string;
  durationMs: number;
}

interface BottomPanelProps {
  api: IdeApiClient;
  project: ProjectMetadata | null;
  outputLogs: OutputLogEntry[];
  onClearOutput: () => void;
  collapsed: boolean;
  onToggleCollapse: () => void;
  activeTab: BottomPanelTab;
  onSelectTab: (tab: BottomPanelTab) => void;
  // Phase 6 MVP props
  currentRun: AnalysisRunResponse | null;
  patchesByFinding: Record<string, PatchProposal>;
  testProposalsByFinding: Record<string, TestProposal>;
  validationRuns: ValidationRun[];
  validationLoading: boolean;
  commitGateReport: CommitGateReport | null;
  gateLoading: boolean;
  onRunValidation: (findingId: string, patchId?: string, testProposalId?: string) => void;
  onEvaluateGate: (runId: string) => void;
}

export function BottomPanel({
  api,
  project,
  outputLogs,
  onClearOutput,
  collapsed,
  onToggleCollapse,
  activeTab,
  onSelectTab,
  currentRun,
  patchesByFinding,
  testProposalsByFinding,
  validationRuns,
  validationLoading,
  commitGateReport,
  gateLoading,
  onRunValidation,
  onEvaluateGate,
}: BottomPanelProps) {
  const [commandInput, setCommandInput] = useState("");
  const [runningCmd, setRunningCmd] = useState(false);
  const [history, setHistory] = useState<string[]>([]);
  const [historyIdx, setHistoryIdx] = useState(-1);
  const [entries, setEntries] = useState<TerminalEntry[]>([]);
  const terminalEndRef = useRef<HTMLDivElement | null>(null);
  const outputEndRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (activeTab === "terminal") {
      terminalEndRef.current?.scrollIntoView({ behavior: "smooth" });
    }
  }, [entries, activeTab]);

  useEffect(() => {
    if (activeTab === "output") {
      outputEndRef.current?.scrollIntoView({ behavior: "smooth" });
    }
  }, [outputLogs, activeTab]);

  const runCommand = async (raw: string) => {
    const trimmed = raw.trim();
    if (!trimmed || runningCmd) return;

    if (trimmed === "clear") {
      setEntries([]);
      setCommandInput("");
      return;
    }

    setHistory((prev) => [trimmed, ...prev.slice(0, 49)]);
    setHistoryIdx(-1);
    setCommandInput("");
    setRunningCmd(true);

    try {
      const res = await api.executeTerminal(trimmed);
      setEntries((prev) => [
        ...prev,
        {
          id: `${Date.now()}-${Math.random()}`,
          command: res.command,
          cwd: res.cwd,
          exitCode: res.exit_code,
          stdout: res.stdout,
          stderr: res.stderr,
          durationMs: res.duration_ms,
        },
      ]);
    } catch (err) {
      const msg =
        err instanceof ApiClientError
          ? `[${err.code}] ${err.message}`
          : "Command execution failed.";
      setEntries((prev) => [
        ...prev,
        {
          id: `${Date.now()}-${Math.random()}`,
          command: trimmed,
          cwd: project?.root_path ?? "",
          exitCode: 1,
          stdout: "",
          stderr: msg,
          durationMs: 0,
        },
      ]);
    } finally {
      setRunningCmd(false);
    }
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === "Enter") {
      void runCommand(commandInput);
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      if (history.length > 0) {
        const nextIdx = Math.min(historyIdx + 1, history.length - 1);
        setHistoryIdx(nextIdx);
        setCommandInput(history[nextIdx]);
      }
    } else if (e.key === "ArrowDown") {
      e.preventDefault();
      if (historyIdx <= 0) {
        setHistoryIdx(-1);
        setCommandInput("");
      } else {
        const nextIdx = historyIdx - 1;
        setHistoryIdx(nextIdx);
        setCommandInput(history[nextIdx]);
      }
    }
  };

  const tabs: { id: BottomPanelTab; label: string; icon: typeof Terminal; badge?: number }[] = [
    { id: "terminal", label: "Terminal", icon: Terminal },
    { id: "problems", label: "Problems", icon: AlertCircle, badge: 0 },
    { id: "output", label: "Output", icon: ScrollText, badge: outputLogs.length },
    { id: "tests", label: "Tests", icon: FlaskConical },
  ];

  return (
    <div className="flex flex-col h-full bg-[#141720] border-t border-[#272d3b]">
      {/* Tab Strip */}
      <div className="h-8 px-2 bg-[#171b25] border-b border-[#232836] flex items-center justify-between shrink-0 select-none">
        <div className="flex items-center gap-1">
          {tabs.map((tab) => {
            const Icon = tab.icon;
            const active = activeTab === tab.id && !collapsed;
            return (
              <button
                key={tab.id}
                type="button"
                data-testid={`bottom-tab-${tab.id}`}
                onClick={() => {
                  onSelectTab(tab.id);
                  if (collapsed) onToggleCollapse();
                }}
                className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded text-[11px] font-medium transition-colors ${active
                  ? "bg-[#222836] text-slate-100"
                  : "text-slate-400 hover:text-slate-200 hover:bg-[#1c212e]"
                  }`}
              >
                <Icon className="w-3.5 h-3.5" />
                <span>{tab.label}</span>
                {typeof tab.badge === "number" && (
                  <span className="px-1 rounded bg-[#272e3f] text-[10px] text-slate-300 font-mono">
                    {tab.badge}
                  </span>
                )}
              </button>
            );
          })}
        </div>

        <div className="flex items-center gap-1">
          {!collapsed && activeTab === "output" && outputLogs.length > 0 && (
            <button
              type="button"
              onClick={onClearOutput}
              title="Clear Output log"
              className="p-1 rounded hover:bg-[#232836] text-slate-400 hover:text-slate-200"
            >
              <Trash2 className="w-3.5 h-3.5" />
            </button>
          )}
          {!collapsed && activeTab === "terminal" && entries.length > 0 && (
            <button
              type="button"
              onClick={() => setEntries([])}
              title="Clear terminal"
              className="p-1 rounded hover:bg-[#232836] text-slate-400 hover:text-slate-200"
            >
              <Trash2 className="w-3.5 h-3.5" />
            </button>
          )}
          <button
            type="button"
            onClick={onToggleCollapse}
            title={collapsed ? "Expand bottom panel" : "Collapse bottom panel"}
            data-testid="toggle-bottom-panel-btn"
            className="p-1 rounded hover:bg-[#232836] text-slate-400 hover:text-slate-200"
          >
            {collapsed ? (
              <ChevronUp className="w-3.5 h-3.5" />
            ) : (
              <ChevronDown className="w-3.5 h-3.5" />
            )}
          </button>
        </div>
      </div>

      {/* Panel Body */}
      {!collapsed && (
        <div className="flex-1 min-h-0 overflow-hidden">
          {activeTab === "terminal" && (
            <div className="h-full flex flex-col font-mono text-xs">
              <div className="flex-1 overflow-y-auto p-2.5 space-y-2">
                <div className="text-[11px] text-slate-400 border-b border-[#232836] pb-1.5">
                  Sandboxed Project Terminal (Phase 1 allowlist: pwd, ls, cat,
                  git status/branch/log/diff, ruff check, pytest, python/node
                  --version). Type <span className="text-sky-300">help</span> or{" "}
                  <span className="text-sky-300">clear</span>.
                </div>

                {!project && (
                  <div className="text-slate-500">
                    Open a project first to scope terminal commands to its root directory.
                  </div>
                )}

                {entries.map((entry) => (
                  <div key={entry.id} className="space-y-1">
                    <div className="flex items-center justify-between text-[11px]">
                      <span className="text-sky-300">
                        <span className="text-slate-500">$ </span>
                        {entry.command}
                      </span>
                      <span
                        className={`text-[10px] ${entry.exitCode === 0 ? "text-emerald-400" : "text-rose-400"
                          }`}
                      >
                        exit {entry.exitCode} ({entry.durationMs}ms)
                      </span>
                    </div>
                    {entry.stdout && (
                      <pre className="whitespace-pre-wrap break-words text-slate-200 bg-[#10131b] p-2 rounded border border-[#222735]">
                        {entry.stdout}
                      </pre>
                    )}
                    {entry.stderr && (
                      <pre className="whitespace-pre-wrap break-words text-rose-300 bg-rose-950/30 p-2 rounded border border-rose-900/50">
                        {entry.stderr}
                      </pre>
                    )}
                  </div>
                ))}
                <div ref={terminalEndRef} />
              </div>

              <div className="px-2.5 py-1.5 border-t border-[#232836] bg-[#11141c] flex items-center gap-2 shrink-0">
                <span className="text-sky-400 shrink-0">
                  {project ? `${project.name} $` : "$"}
                </span>
                <input
                  id="sandbox-terminal-input"
                  name="terminalCommand"
                  aria-label="Sandboxed terminal command"
                  type="text"
                  value={commandInput}
                  onChange={(e) => setCommandInput(e.target.value)}
                  onKeyDown={handleKeyDown}
                  disabled={!project || runningCmd}
                  placeholder={
                    project
                      ? "Enter sandboxed command (e.g. help, pwd, ls, git status)..."
                      : "Open a project to enable terminal"
                  }
                  data-testid="terminal-input"
                  className="flex-1 bg-transparent outline-none text-slate-100 placeholder:text-slate-600"
                />
              </div>
            </div>
          )}

          {activeTab === "problems" && (
            <div
              className="h-full p-4 text-xs text-slate-400 flex flex-col justify-center items-center text-center"
              data-testid="problems-empty-state"
            >
              <AlertCircle className="w-5 h-5 text-slate-600 mb-1.5" />
              <div className="text-slate-300 font-medium">No diagnostics yet</div>
              <p className="text-slate-500 mt-0.5 max-w-md">
                Static AST and multi-agent logic findings will appear here starting
                in Phase 2–3. No issues have been fabricated.
              </p>
            </div>
          )}

          {activeTab === "output" && (
            <div
              className="h-full overflow-y-auto p-2.5 font-mono text-[11px] space-y-1"
              data-testid="output-log-panel"
            >
              {outputLogs.length === 0 ? (
                <div className="text-slate-500 p-2">No IDE events recorded yet.</div>
              ) : (
                outputLogs.map((log) => (
                  <div key={log.id} className="flex items-start gap-2 leading-relaxed">
                    <span className="text-slate-600 shrink-0">
                      [{formatTime(log.timestamp)}]
                    </span>
                    <span
                      className={`uppercase w-12 shrink-0 ${log.level === "error"
                        ? "text-rose-400"
                        : log.level === "warn"
                          ? "text-amber-400"
                          : log.level === "success"
                            ? "text-emerald-400"
                            : "text-sky-400"
                        }`}
                    >
                      {log.level}
                    </span>
                    <span className="text-slate-400 shrink-0">[{log.source}]</span>
                    <span className="text-slate-200 break-all">{log.message}</span>
                  </div>
                ))
              )}
              <div ref={outputEndRef} />
            </div>
          )}

          {activeTab === "tests" && (
            <div
              className="h-full overflow-y-auto p-3 space-y-3 text-xs"
              data-testid="tests-validation-panel"
            >
              {/* Workflow Stepper */}
              {(() => {
                const hasFindings = (currentRun?.findings.length ?? 0) > 0;
                const patches = Object.values(patchesByFinding);
                const tests = Object.values(testProposalsByFinding);
                const hasAppliedPatch = patches.some((p) => p.status === "APPLIED");
                const appliedTest = tests.find((t) => t.status === "APPLIED");
                const latestVal = validationRuns[0] ?? null;
                const steps = [
                  { label: "Analyze", done: Boolean(currentRun) },
                  { label: "Finding", done: hasFindings },
                  { label: "Patch Applied", done: hasAppliedPatch },
                  { label: "Tests Applied", done: Boolean(appliedTest) },
                  { label: "Validated", done: latestVal?.outcome === "PASS" },
                  { label: "Gate", done: commitGateReport?.outcome === "READY" },
                ];
                return (
                  <div className="flex flex-wrap items-center justify-between gap-2 p-2 rounded bg-[#151924] border border-[#252c3e]">
                    <div className="flex items-center gap-1.5 flex-wrap">
                      {steps.map((st, idx) => (
                        <div key={st.label} className="flex items-center gap-1 text-[10px] font-mono">
                          <span
                            className={`px-1.5 py-0.5 rounded border ${
                              st.done
                                ? "bg-emerald-950/60 text-emerald-300 border-emerald-700/60"
                                : "bg-[#1a1f2d] text-slate-400 border-[#2b3346]"
                            }`}
                          >
                            {idx + 1}. {st.label}
                          </span>
                          {idx < steps.length - 1 && <span className="text-slate-600">→</span>}
                        </div>
                      ))}
                    </div>
                    <div className="flex items-center gap-1.5">
                      {appliedTest && (
                        <button
                          type="button"
                          disabled={validationLoading}
                          onClick={() =>
                            onRunValidation(
                              appliedTest.finding_id,
                              appliedTest.patch_id ?? undefined,
                              appliedTest.test_proposal_id
                            )
                          }
                          data-testid="rerun-validation-btn"
                          className="px-2 py-1 rounded text-[11px] font-medium bg-sky-700 hover:bg-sky-600 disabled:opacity-50 text-white"
                        >
                          {validationLoading ? "Running..." : latestVal ? "Rerun Validation" : "Run Validation"}
                        </button>
                      )}
                      {currentRun && (
                        <button
                          type="button"
                          disabled={gateLoading}
                          onClick={() => onEvaluateGate(currentRun.run_id)}
                          data-testid="evaluate-gate-btn"
                          className="px-2 py-1 rounded text-[11px] font-medium bg-indigo-700 hover:bg-indigo-600 disabled:opacity-50 text-white"
                        >
                          {gateLoading ? "Evaluating..." : "Evaluate Commit Gate"}
                        </button>
                      )}
                    </div>
                  </div>
                );
              })()}

              {/* Validation Results */}
              {validationRuns.length === 0 ? (
                <div className="p-3 rounded border border-[#232836] bg-[#11141c] text-slate-400">
                  No validation runs yet. Apply approved tests and click{" "}
                  <strong className="text-slate-200">Run Validation</strong> to execute pytest in an isolated temp copy.
                </div>
              ) : (
                validationRuns.slice(0, 3).map((v) => (
                  <div
                    key={v.validation_id}
                    data-testid={`validation-run-${v.validation_id}`}
                    className="p-2.5 rounded border border-[#262d3d] bg-[#121620] space-y-2"
                  >
                    <div className="flex items-center justify-between">
                      <div className="flex items-center gap-2">
                        <span
                          className={`text-[10px] font-mono px-1.5 py-0.5 rounded border ${
                            v.outcome === "PASS"
                              ? "bg-emerald-950/70 text-emerald-300 border-emerald-700"
                              : v.outcome === "INCONCLUSIVE"
                                ? "bg-amber-950/70 text-amber-300 border-amber-700"
                                : "bg-rose-950/70 text-rose-300 border-rose-700"
                          }`}
                        >
                          {v.outcome}
                        </span>
                        {v.post_patch_targeted && (
                          <span className="text-[11px] font-mono text-slate-300">
                            Targeted: {v.post_patch_targeted.passed}/{v.post_patch_targeted.collected} passed
                            {v.post_patch_targeted.failed > 0 ? `, ${v.post_patch_targeted.failed} failed` : ""}
                          </span>
                        )}
                        {v.post_patch_regression && (
                          <span className="text-[11px] font-mono text-slate-400">
                            | Regression: {v.post_patch_regression.passed}/{v.post_patch_regression.collected} passed
                          </span>
                        )}
                      </div>
                      <span className="text-[10px] font-mono text-slate-500">
                        post-patch only
                      </span>
                    </div>

                    {v.reasons.length > 0 && (
                      <div className="text-[11px] text-slate-300">{v.reasons.join(" ")}</div>
                    )}

                    {v.post_patch_targeted && v.post_patch_targeted.tests.length > 0 && (
                      <div className="space-y-1 pt-1 border-t border-[#1e2433]">
                        {v.post_patch_targeted.tests.map((tc) => (
                          <div
                            key={tc.nodeid}
                            className="flex items-center justify-between text-[11px] font-mono"
                          >
                            <span className="text-slate-300 truncate">{tc.nodeid}</span>
                            <span
                              className={
                                tc.outcome === "passed"
                                  ? "text-emerald-400"
                                  : tc.outcome === "skipped"
                                    ? "text-amber-400"
                                    : "text-rose-400"
                              }
                            >
                              {tc.outcome.toUpperCase()} ({tc.duration_seconds.toFixed(2)}s)
                            </span>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>
                ))
              )}

              {/* Commit Gate Report */}
              {commitGateReport && (
                <div
                  data-testid="commit-gate-report"
                  className="p-2.5 rounded border border-[#2a3347] bg-[#141925] space-y-2"
                >
                  <div className="flex items-center justify-between">
                    <span className="text-xs font-semibold text-slate-200">
                      Commit Gate Report
                    </span>
                    <span
                      data-testid="commit-gate-outcome"
                      className={`text-[10px] font-mono px-2 py-0.5 rounded border ${
                        commitGateReport.outcome === "READY"
                          ? "bg-emerald-950/70 text-emerald-300 border-emerald-700"
                          : commitGateReport.outcome === "READY_WITH_WARNINGS" ||
                              commitGateReport.outcome === "REQUIRES_HUMAN_REVIEW"
                            ? "bg-amber-950/70 text-amber-300 border-amber-700"
                            : "bg-rose-950/70 text-rose-300 border-rose-700"
                      }`}
                    >
                      {commitGateReport.outcome}
                    </span>
                  </div>
                  <div className="text-[11px] text-slate-300">{commitGateReport.summary}</div>
                  <div className="space-y-1 pt-1 border-t border-[#202738]">
                    {commitGateReport.checks.map((chk) => (
                      <div
                        key={chk.check_id}
                        className="flex items-start justify-between gap-2 text-[11px]"
                      >
                        <div>
                          <span className="font-mono text-slate-200">{chk.name}:</span>{" "}
                          <span className="text-slate-400">{chk.evidence}</span>
                        </div>
                        <span
                          className={`text-[10px] font-mono uppercase shrink-0 ${
                            chk.status === "pass"
                              ? "text-emerald-400"
                              : chk.status === "warn"
                                ? "text-amber-400"
                                : "text-rose-400"
                          }`}
                        >
                          {chk.status}
                        </span>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>
          )}
        </div>
      )}
    </div>
  );
}

