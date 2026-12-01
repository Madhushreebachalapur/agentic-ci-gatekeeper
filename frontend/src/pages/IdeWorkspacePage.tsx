import {
  Bot,
  Braces,
  Bug,
  Files,
  FolderSearch,
  GitBranch,
  PackageOpen,
} from "lucide-react";
import { useMemo, useState } from "react";
import { AgentsPanel } from "../components/agents/AgentsPanel";
import { FindingsPanel } from "../components/findings/FindingsPanel";
import { PatchReviewModal } from "../components/findings/PatchReviewModal";
import { TestReviewModal } from "../components/findings/TestReviewModal";
import { ContextPackViewer } from "../components/context/ContextPackViewer";
import { FunctionExplorerPanel } from "../components/context/FunctionExplorerPanel";
import { RepositoryContextPanel } from "../components/context/RepositoryContextPanel";
import { EditorArea } from "../components/editor/EditorArea";
import { GitChangesPanel } from "../components/explorer/GitChangesPanel";
import { ProjectExplorer } from "../components/explorer/ProjectExplorer";
import { TopBar } from "../components/layout/TopBar";
import { DiffModal } from "../components/modals/DiffModal";
import { OpenProjectModal } from "../components/modals/OpenProjectModal";
import { SettingsModal } from "../components/modals/SettingsModal";
import { BottomPanel } from "../components/panels/BottomPanel";
import { useIdeWorkspace } from "../hooks/useIdeWorkspace";
import type {
  BottomPanelTab,
  GitFileChange,
  RightPanelTab,
  SidebarTab,
} from "../types/ide";

export function IdeWorkspacePage() {
  const ide = useIdeWorkspace();

  const [sidebarTab, setSidebarTab] = useState<SidebarTab>("explorer");
  const [bottomTab, setBottomTab] = useState<BottomPanelTab>("terminal");
  const [bottomCollapsed, setBottomCollapsed] = useState(false);

  const [leftWidth, setLeftWidth] = useState(260);
  const [rightWidth, setRightWidth] = useState(340);
  const [bottomHeight, setBottomHeight] = useState(220);

  const [openProjectModalOpen, setOpenProjectModalOpen] = useState(false);
  const [settingsModalOpen, setSettingsModalOpen] = useState(false);

  const dirtyPaths = useMemo(
    () => new Set(ide.tabs.filter((t) => t.isDirty).map((t) => t.path)),
    [ide.tabs]
  );

  const gitFilesMap = useMemo(() => {
    const map = new Map<string, GitFileChange>();
    for (const file of ide.gitStatus?.files ?? []) {
      map.set(file.path, file);
    }
    return map;
  }, [ide.gitStatus]);

  const startHorizontalDrag = (
    side: "left" | "right",
    startEvent: React.MouseEvent
  ) => {
    startEvent.preventDefault();
    const startX = startEvent.clientX;
    const initial = side === "left" ? leftWidth : rightWidth;

    const onMove = (e: MouseEvent) => {
      const delta = e.clientX - startX;
      if (side === "left") {
        setLeftWidth(Math.min(460, Math.max(190, initial + delta)));
      } else {
        setRightWidth(Math.min(540, Math.max(260, initial - delta)));
      }
    };
    const onUp = () => {
      window.removeEventListener("mousemove", onMove);
      window.removeEventListener("mouseup", onUp);
    };
    window.addEventListener("mousemove", onMove);
    window.addEventListener("mouseup", onUp);
  };

  const startBottomDrag = (startEvent: React.MouseEvent) => {
    if (bottomCollapsed) return;
    startEvent.preventDefault();
    const startY = startEvent.clientY;
    const initial = bottomHeight;

    const onMove = (e: MouseEvent) => {
      const delta = startY - e.clientY;
      setBottomHeight(Math.min(440, Math.max(130, initial + delta)));
    };
    const onUp = () => {
      window.removeEventListener("mousemove", onMove);
      window.removeEventListener("mouseup", onUp);
    };
    window.addEventListener("mousemove", onMove);
    window.addEventListener("mouseup", onUp);
  };

  const gitChangeCount =
    ide.changeDetection?.all_changed_files.length ??
    ide.gitStatus?.files.length ??
    0;

  const rightTabs: { id: RightPanelTab; label: string; icon: typeof Bot }[] = [
    { id: "agents", label: "Agents", icon: Bot },
    { id: "findings", label: "Findings", icon: Bug },
    { id: "context", label: "Context", icon: FolderSearch },
    { id: "symbols", label: "Symbols", icon: Braces },
    { id: "pack", label: "Pack", icon: PackageOpen },
  ];

  return (
    <div className="h-screen w-screen flex flex-col bg-[#0f1117] text-slate-200 overflow-hidden">
      <TopBar
        project={ide.project}
        gitStatus={ide.gitStatus}
        connectionState={ide.connectionState}
        scope={ide.analysisScope}
        scopeFilesCount={
          ide.changeDetection ? ide.changeDetection.scope_files.length : null
        }
        scanning={ide.scanLoading}
        analyzing={ide.analysisLoading}
        onChangeScope={(scope) => void ide.changeScope(scope)}
        onScanContext={() => {
          ide.setRightPanelTab("context");
          void ide.runRepositoryScan(true);
        }}
        onAnalyzeChanges={() => void ide.runAnalysis()}
        onOpenProjectClick={() => setOpenProjectModalOpen(true)}
        onSettingsClick={() => setSettingsModalOpen(true)}
        onRetryConnection={() => void ide.bootstrap()}
      />

      {/* Main 3-Column IDE Workspace */}
      <div className="flex-1 flex min-h-0 overflow-hidden">
        {/* Left Sidebar */}
        <div
          style={{ width: `${leftWidth}px` }}
          className="shrink-0 flex flex-col bg-[#151821] border-r border-[#272d3b] min-h-0"
        >
          <div className="h-8 px-1.5 border-b border-[#232836] flex items-center gap-1 shrink-0 select-none">
            <button
              type="button"
              data-testid="sidebar-tab-explorer"
              onClick={() => setSidebarTab("explorer")}
              className={`flex-1 h-6 rounded text-[11px] font-medium inline-flex items-center justify-center gap-1.5 transition-colors ${sidebarTab === "explorer"
                ? "bg-[#222836] text-slate-100"
                : "text-slate-400 hover:text-slate-200"
                }`}
            >
              <Files className="w-3.5 h-3.5" />
              <span>Explorer</span>
            </button>
            <button
              type="button"
              data-testid="sidebar-tab-git"
              onClick={() => setSidebarTab("git")}
              className={`flex-1 h-6 rounded text-[11px] font-medium inline-flex items-center justify-center gap-1.5 transition-colors ${sidebarTab === "git"
                ? "bg-[#222836] text-slate-100"
                : "text-slate-400 hover:text-slate-200"
                }`}
            >
              <GitBranch className="w-3.5 h-3.5" />
              <span>Git</span>
              {gitChangeCount > 0 && (
                <span className="px-1 rounded bg-[#2d364a] text-[10px] font-mono text-sky-300">
                  {gitChangeCount}
                </span>
              )}
            </button>
          </div>

          <div className="flex-1 min-h-0">
            {sidebarTab === "explorer" ? (
              <ProjectExplorer
                project={ide.project}
                treeData={ide.treeData}
                loading={ide.treeLoading}
                error={ide.treeError}
                activeFilePath={ide.activeTabPath}
                dirtyPaths={dirtyPaths}
                gitFilesMap={gitFilesMap}
                onSelectFile={(path) => void ide.openFile(path)}
                onRefresh={() => {
                  void ide.refreshProjectTree();
                  void ide.refreshGitStatus();
                  void ide.refreshChangeDetection();
                }}
                onOpenProjectClick={() => setOpenProjectModalOpen(true)}
              />
            ) : (
              <GitChangesPanel
                project={ide.project}
                gitStatus={ide.gitStatus}
                changeDetection={ide.changeDetection}
                loading={ide.gitLoading || ide.changesLoading}
                error={ide.gitError}
                onRefresh={() => {
                  void ide.refreshGitStatus();
                  void ide.refreshChangeDetection();
                }}
                onOpenFile={(path) => void ide.openFile(path)}
                onViewDiff={(path, staged) => void ide.viewGitDiff(path, staged)}
                onBuildContextForFile={(path) =>
                  void ide.generateContextPack({
                    targetFile: path,
                    scopeOverride: "current_file",
                    switchToTab: true,
                  })
                }
              />
            )}
          </div>
        </div>

        {/* Left Resize Handle */}
        <div
          onMouseDown={(e) => startHorizontalDrag("left", e)}
          className="w-1 cursor-col-resize hover:bg-blue-500/60 transition-colors shrink-0"
          title="Resize explorer"
        />

        {/* Center Column: Monaco Editor + Collapsible Bottom Panel */}
        <div className="flex-1 flex flex-col min-w-0 min-h-0">
          <EditorArea
            project={ide.project}
            tabs={ide.tabs}
            activeTab={ide.activeTab}
            settings={ide.settings}
            editorError={ide.editorError}
            loadingPath={ide.fileLoadingPath}
            revealLineTarget={ide.revealLineTarget}
            onSelectTab={ide.setActiveTabPath}
            onCloseTab={(path) => ide.closeTab(path)}
            onChangeContent={ide.updateTabContent}
            onSaveTab={(path) => void ide.saveTab(path)}
            onDismissError={() => ide.setEditorError(null)}
            onOpenProjectClick={() => setOpenProjectModalOpen(true)}
          />

          {!bottomCollapsed && (
            <div
              onMouseDown={startBottomDrag}
              className="h-1 cursor-row-resize hover:bg-blue-500/60 transition-colors shrink-0"
              title="Resize bottom panel"
            />
          )}

          <div
            style={{ height: bottomCollapsed ? "33px" : `${bottomHeight}px` }}
            className="shrink-0 min-h-0"
          >
            <BottomPanel
              api={ide.api}
              project={ide.project}
              outputLogs={ide.outputLogs}
              onClearOutput={ide.clearOutputLogs}
              collapsed={bottomCollapsed}
              onToggleCollapse={() => setBottomCollapsed((c) => !c)}
              activeTab={bottomTab}
              onSelectTab={setBottomTab}
              currentRun={ide.analysisRun}
              patchesByFinding={ide.patchesByFinding}
              testProposalsByFinding={ide.testProposalsByFinding}
              validationRuns={ide.validationRuns}
              validationLoading={ide.validationLoading}
              commitGateReport={ide.commitGateReport}
              gateLoading={ide.gateLoading}
              onRunValidation={(findingId, patchId, testProposalId) => {
                setBottomCollapsed(false);
                setBottomTab("tests");
                void ide.runValidation(findingId, patchId, testProposalId);
              }}
              onEvaluateGate={(runId) => void ide.evaluateCommitGate(runId)}
            />
          </div>
        </div>

        {/* Right Resize Handle */}
        <div
          onMouseDown={(e) => startHorizontalDrag("right", e)}
          className="w-1 cursor-col-resize hover:bg-blue-500/60 transition-colors shrink-0"
          title="Resize right panel"
        />

        {/* Right Panel: Tabbed Agents / Repo Context / Function Explorer / Context Pack */}
        <div
          style={{ width: `${rightWidth}px` }}
          className="shrink-0 flex flex-col bg-[#151821] border-l border-[#272d3b] min-h-0"
        >
          <div className="h-8 px-1.5 border-b border-[#232836] flex items-center gap-1 shrink-0 select-none">
            {rightTabs.map((tab) => {
              const Icon = tab.icon;
              const active = ide.rightPanelTab === tab.id;
              return (
                <button
                  key={tab.id}
                  type="button"
                  data-testid={`right-tab-${tab.id}`}
                  onClick={() => ide.setRightPanelTab(tab.id)}
                  className={`flex-1 h-6 rounded text-[11px] font-medium inline-flex items-center justify-center gap-1 transition-colors ${active
                    ? "bg-[#222836] text-slate-100"
                    : "text-slate-400 hover:text-slate-200"
                    }`}
                >
                  <Icon className="w-3 h-3" />
                  <span>{tab.label}</span>
                </button>
              );
            })}
          </div>

          <div className="flex-1 min-h-0">
            {ide.rightPanelTab === "agents" && (
              <AgentsPanel agentStatus={ide.agentStatus} />
            )}

            {ide.rightPanelTab === "findings" && (
              <FindingsPanel
                currentRun={ide.analysisRun}
                loading={ide.analysisLoading}
                onRunAnalysis={() => void ide.runAnalysis()}
                onRevealLine={(path, line) => void ide.openFile(path, line)}
                onSubmitDecision={(findingId, decision, comment) =>
                  void ide.submitFindingDecision(findingId, decision, comment)
                }
                decisionLoadingId={ide.decisionLoadingId}
                decisionFeedback={ide.decisionFeedback}
                auditEntries={ide.auditEntries}
                auditLoading={ide.auditLoading}
                onRefreshAudit={(runId, findingId) =>
                  void ide.refreshAuditHistory(runId, findingId)
                }
                patchesByFinding={ide.patchesByFinding}
                patchLoadingFindingId={ide.patchLoadingFindingId}
                onGeneratePatch={(findingId, regenerate) =>
                  void ide.generatePatchForFinding(findingId, regenerate)
                }
                onOpenPatchReview={(patch) => ide.openPatchReview(patch)}
                testProposalsByFinding={ide.testProposalsByFinding}
                testLoadingFindingId={ide.testLoadingFindingId}
                onGenerateTests={(findingId, patchId) =>
                  void ide.generateTestsForFinding(findingId, patchId)
                }
                onOpenTestReview={(prop) => ide.openTestReview(prop)}
                onRunValidation={(findingId, patchId, testProposalId) => {
                  setBottomCollapsed(false);
                  setBottomTab("tests");
                  void ide.runValidation(findingId, patchId, testProposalId);
                }}
              />
            )}
            {ide.rightPanelTab === "context" && (
              <RepositoryContextPanel
                project={ide.project}
                summary={ide.repoSummary}
                loading={ide.scanLoading}
                error={ide.scanError}
                onRunScan={() => void ide.runRepositoryScan(true)}
                onOpenFile={(path) => void ide.openFile(path)}
              />
            )}
            {ide.rightPanelTab === "symbols" && (
              <FunctionExplorerPanel
                activeFilePath={ide.activeTabPath}
                structure={ide.fileStructure}
                structureLoading={ide.structureLoading}
                symbolDetail={ide.symbolDetail}
                detailLoading={ide.symbolDetailLoading}
                onSelectSymbol={(filePath, qname, line) =>
                  void ide.inspectSymbol(filePath, qname, line)
                }
                onBuildContextPack={(filePath, qname) =>
                  void ide.generateContextPack({
                    targetFile: filePath,
                    targetSymbol: qname,
                    scopeOverride: "current_file",
                    switchToTab: true,
                  })
                }
                onJumpToFileLine={(filePath, line) =>
                  void ide.openFile(filePath, line)
                }
              />
            )}
            {ide.rightPanelTab === "pack" && (
              <ContextPackViewer
                project={ide.project}
                scope={ide.analysisScope}
                activeFilePath={ide.activeTabPath}
                contextPack={ide.contextPack}
                loading={ide.packLoading}
                error={ide.packError}
                onBuildPack={() =>
                  void ide.generateContextPack({
                    targetFile: ide.activeTabPath,
                    targetSymbol:
                      ide.symbolDetail?.symbol.file_path === ide.activeTabPath
                        ? ide.symbolDetail.symbol.qualified_name
                        : null,
                    switchToTab: false,
                  })
                }
                onJumpToFileLine={(filePath, line) =>
                  void ide.openFile(filePath, line)
                }
              />
            )}
          </div>
        </div>
      </div>

      {/* Modals */}
      <OpenProjectModal
        open={openProjectModalOpen}
        api={ide.api}
        recentProjects={ide.recentProjects}
        onClose={() => setOpenProjectModalOpen(false)}
        onOpenProject={ide.openProject}
      />

      <SettingsModal
        open={settingsModalOpen}
        settings={ide.settings}
        onClose={() => setSettingsModalOpen(false)}
        onSave={ide.updateSettings}
      />

      <DiffModal
        open={ide.diffViewer.open}
        loading={ide.diffViewer.loading}
        error={ide.diffViewer.error}
        data={ide.diffViewer.data}
        onClose={ide.closeDiffViewer}
      />

      <PatchReviewModal
        patch={ide.activeReviewPatch}
        settings={ide.settings}
        isDirtyInEditor={
          ide.activeReviewPatch
            ? dirtyPaths.has(ide.activeReviewPatch.file_path)
            : false
        }
        actionLoading={ide.patchActionLoading}
        feedback={ide.patchFeedback}
        onClose={ide.closePatchReview}
        onApprove={(patchId, comment) => void ide.approvePatch(patchId, comment)}
        onReject={(patchId, comment) => void ide.rejectPatch(patchId, comment)}
        onApply={(patchId) => void ide.applyPatch(patchId)}
        onRegenerate={(findingId) =>
          void ide.generatePatchForFinding(findingId, true)
        }
      />

      <TestReviewModal
        proposal={ide.activeReviewTest}
        settings={ide.settings}
        isDirtyInEditor={
          ide.activeReviewTest
            ? dirtyPaths.has(ide.activeReviewTest.target_test_file)
            : false
        }
        actionLoading={ide.testActionLoading}
        feedback={ide.testFeedback}
        onClose={ide.closeTestReview}
        onApprove={(id, comment) => void ide.approveTestProposal(id, comment)}
        onReject={(id, comment) => void ide.rejectTestProposal(id, comment)}
        onApply={(id) => void ide.applyTestProposal(id)}
      />
    </div>
  );
}
