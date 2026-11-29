import { Lock, Settings, X } from "lucide-react";
import { useEffect, useState } from "react";
import type { IdeSettings } from "../../types/ide";
import { getDefaultSettings } from "../../utils/formatters";

interface SettingsModalProps {
  open: boolean;
  settings: IdeSettings;
  onClose: () => void;
  onSave: (next: IdeSettings) => void;
}

export function SettingsModal({
  open,
  settings,
  onClose,
  onSave,
}: SettingsModalProps) {
  const [draft, setDraft] = useState<IdeSettings>(settings);

  useEffect(() => {
    if (open) setDraft(settings);
  }, [open, settings]);

  if (!open) return null;

  return (
    <div
      className="fixed inset-0 z-50 bg-black/70 flex items-center justify-center p-4"
      data-testid="settings-modal"
    >
      <div className="w-full max-w-lg bg-[#151821] border border-[#2d3548] rounded-md shadow-2xl">
        <div className="px-4 py-3 border-b border-[#272d3b] flex items-center justify-between">
          <div className="flex items-center gap-2">
            <Settings className="w-4 h-4 text-blue-400" />
            <h2 className="text-sm font-semibold text-slate-100">IDE Settings</h2>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="p-1 rounded hover:bg-[#232836] text-slate-400 hover:text-slate-200"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="p-4 space-y-4 text-xs">
          <div className="space-y-1.5">
            <label className="block font-medium text-slate-300">
              Backend REST API URL
            </label>
            <input
              type="text"
              value={draft.apiBaseUrl}
              onChange={(e) =>
                setDraft({ ...draft, apiBaseUrl: e.target.value })
              }
              className="w-full px-3 py-1.5 rounded bg-[#0f1117] border border-[#2d3548] text-slate-100 font-mono"
            />
          </div>

          <div className="space-y-1.5">
            <label className="block font-medium text-slate-300">
              Backend WebSocket URL
            </label>
            <input
              type="text"
              value={draft.wsUrl}
              onChange={(e) => setDraft({ ...draft, wsUrl: e.target.value })}
              className="w-full px-3 py-1.5 rounded bg-[#0f1117] border border-[#2d3548] text-slate-100 font-mono"
            />
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div className="space-y-1.5">
              <label className="block font-medium text-slate-300">
                Editor Font Size
              </label>
              <input
                type="number"
                min={10}
                max={24}
                value={draft.fontSize}
                onChange={(e) =>
                  setDraft({
                    ...draft,
                    fontSize: Number(e.target.value) || 13,
                  })
                }
                className="w-full px-3 py-1.5 rounded bg-[#0f1117] border border-[#2d3548] text-slate-100 font-mono"
              />
            </div>

            <div className="space-y-1.5">
              <label className="block font-medium text-slate-300">
                Tab Size
              </label>
              <select
                value={draft.tabSize}
                onChange={(e) =>
                  setDraft({ ...draft, tabSize: Number(e.target.value) })
                }
                className="w-full px-3 py-1.5 rounded bg-[#0f1117] border border-[#2d3548] text-slate-100 font-mono"
              >
                <option value={2}>2 spaces</option>
                <option value={4}>4 spaces</option>
              </select>
            </div>
          </div>

          <div className="flex items-center justify-between pt-1">
            <label className="text-slate-300">Word Wrap</label>
            <input
              type="checkbox"
              checked={draft.wordWrap === "on"}
              onChange={(e) =>
                setDraft({
                  ...draft,
                  wordWrap: e.target.checked ? "on" : "off",
                })
              }
            />
          </div>

          <div className="flex items-center justify-between">
            <label className="text-slate-300">Editor Minimap</label>
            <input
              type="checkbox"
              checked={draft.minimap}
              onChange={(e) =>
                setDraft({ ...draft, minimap: e.target.checked })
              }
            />
          </div>

          <div className="p-2.5 rounded bg-[#10131b] border border-[#252b39] flex items-start gap-2 text-[11px] text-slate-400">
            <Lock className="w-3.5 h-3.5 text-amber-400 shrink-0 mt-0.5" />
            <span>
              AI provider credentials (Phase 2+) are configured strictly via
              server environment variables and are never stored or exposed in
              the browser.
            </span>
          </div>
        </div>

        <div className="px-4 py-3 border-t border-[#272d3b] flex items-center justify-between">
          <button
            type="button"
            onClick={() => setDraft(getDefaultSettings())}
            className="px-2.5 py-1.5 rounded text-xs text-slate-400 hover:text-slate-200 hover:bg-[#1f2430]"
          >
            Reset Defaults
          </button>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={onClose}
              className="px-3 py-1.5 rounded text-xs bg-[#1f2430] hover:bg-[#272d3b] text-slate-300"
            >
              Cancel
            </button>
            <button
              type="button"
              onClick={() => {
                onSave(draft);
                onClose();
              }}
              className="px-3 py-1.5 rounded text-xs bg-blue-600 hover:bg-blue-500 text-white font-medium"
            >
              Save Settings
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}

