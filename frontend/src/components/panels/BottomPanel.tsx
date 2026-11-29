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
  BottomPanelTab,
  OutputLogEntry,
  ProjectMetadata,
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
              className="h-full p-4 text-xs text-slate-400 flex flex-col justify-center items-center text-center"
              data-testid="tests-empty-state"
            >
              <FlaskConical className="w-5 h-5 text-slate-600 mb-1.5" />
              <div className="text-slate-300 font-medium">No test runs yet</div>
              <p className="text-slate-500 mt-0.5 max-w-md">
                Automated unit test generation and validation loops will be wired
                in Phases 5–6. Use the sandboxed Terminal to run existing{" "}
                <span className="font-mono text-slate-300">pytest</span> suites manually.
              </p>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

