import { go, useRouteNumber } from "../../app/prism/Studio";
import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type FormEvent,
} from "react";
import { StateBlock } from "../../components/StateBlock";
import { StatusDot } from "../../components/StatusDot";
import { apiClient } from "../../lib/apiClient";
import { useAppStore } from "../../stores/appStore";
import type {
  DetectedTestRunner,
  FileChangeRecord,
  GitStatus,
  SearchMatch,
  TestRunResult,
  ToolApproval,
  ToolCall,
  TreeNode,
} from "../../types/api";
import { CodeEditor } from "./CodeEditor";
import { DiffViewer } from "./DiffViewer";

type SidebarTab = "files" | "search";
type WorkbenchTab = "approvals" | "terminal" | "tests" | "git" | "history";

function FileTreeList({
  nodes,
  activePath,
  onSelectFile,
  depth = 0,
}: {
  nodes: TreeNode[];
  activePath: string | null;
  onSelectFile: (relPath: string) => void;
  depth?: number;
}) {
  const [expanded, setExpanded] = useState<Record<string, boolean>>({});

  return (
    <ul className="flex flex-col gap-0.5">
      {nodes.map((node) => {
        if (node.kind === "dir") {
          const isOpen = expanded[node.relative_path] ?? depth < 1;
          return (
            <li key={node.relative_path}>
              <button
                type="button"
                aria-expanded={isOpen}
                onClick={() =>
                  setExpanded((prev) => ({
                    ...prev,
                    [node.relative_path]: !isOpen,
                  }))
                }
                style={{ paddingLeft: `${8 + depth * 12}px` }}
                className="flex min-h-[28px] w-full items-center gap-1.5 rounded-[4px] pr-2 text-left text-[12px] text-[var(--text-secondary)] hover:bg-[var(--bg-elevated)]/60 hover:text-[var(--text-primary)]"
              >
                <span
                  aria-hidden="true"
                  className="font-mono text-[10px] text-[var(--text-muted)]"
                >
                  {isOpen ? "v" : ">"}
                </span>
                <span className="truncate font-medium">{node.name}</span>
              </button>
              {isOpen && node.children && node.children.length > 0 && (
                <FileTreeList
                  nodes={node.children}
                  activePath={activePath}
                  onSelectFile={onSelectFile}
                  depth={depth + 1}
                />
              )}
            </li>
          );
        }

        const isSelected = activePath === node.relative_path;
        return (
          <li key={node.relative_path}>
            <button
              type="button"
              aria-current={isSelected ? "true" : undefined}
              onClick={() => onSelectFile(node.relative_path)}
              style={{ paddingLeft: `${20 + depth * 12}px` }}
              className={`flex min-h-[28px] w-full items-center justify-between gap-2 rounded-[4px] pr-2 text-left font-mono text-[12px] ${
                isSelected
                  ? "bg-[var(--bg-elevated)] text-[var(--accent-ember-text)]"
                  : "text-[var(--text-secondary)] hover:bg-[var(--bg-elevated)]/60 hover:text-[var(--text-primary)]"
              }`}
            >
              <span className="truncate">{node.name}</span>
            </button>
          </li>
        );
      })}
    </ul>
  );
}

export function WorkspaceView() {
  const projects = useAppStore((s) => s.projects);
  const setProjects = useAppStore((s) => s.setProjects);
  const selectedProjectId = useAppStore((s) => s.selectedProjectId);
  const setSelectedProjectId = useAppStore((s) => s.setSelectedProjectId);
  const setActiveView = useAppStore((s) => s.setActiveView);
  const approvalsVersion = useAppStore((s) => s.approvalsVersion);
  const bumpApprovalsVersion = useAppStore((s) => s.bumpApprovalsVersion);
  const setPendingApprovals = useAppStore((s) => s.setPendingApprovals);

  const [sidebarTab, setSidebarTab] = useState<SidebarTab>("files");
  const [workbenchTab, setWorkbenchTab] = useState<WorkbenchTab>("approvals");
  const page = useRouteNumber() || 3;
  const [files, setFiles] = useState([3, 18, 19, 20].includes(page));
  useEffect(() => setFiles([3, 18, 19, 20].includes(page)), [page]);
  useEffect(
    () =>
      setWorkbenchTab(
        page === 19
          ? "terminal"
          : page === 20
            ? "tests"
            : page === 59
              ? "git"
              : "approvals",
      ),
    [page],
  );

  const [tree, setTree] = useState<TreeNode[]>([]);
  const [loadingTree, setLoadingTree] = useState(false);
  const [treeError, setTreeError] = useState<string | null>(null);

  const [searchQuery, setSearchQuery] = useState("");
  const [searchResults, setSearchResults] = useState<SearchMatch[]>([]);
  const [searching, setSearching] = useState(false);

  const [openFilePath, setOpenFilePath] = useState<string | null>(null);
  const [fileContent, setFileContent] = useState("");
  const [savedContent, setSavedContent] = useState("");
  const [fileSha, setFileSha] = useState<string | null>(null);
  const [loadingFile, setLoadingFile] = useState(false);
  const [savingFile, setSavingFile] = useState(false);
  const [editorError, setEditorError] = useState<string | null>(null);
  const [editorNotice, setEditorNotice] = useState<string | null>(null);

  const openFilePathRef = useRef<string | null>(null);
  const isDirtyRef = useRef(false);
  useEffect(() => {
    openFilePathRef.current = openFilePath;
    isDirtyRef.current = openFilePath !== null && fileContent !== savedContent;
  }, [openFilePath, fileContent, savedContent]);

  useEffect(() => {
    const onBeforeUnload = (e: BeforeUnloadEvent) => {
      if (isDirtyRef.current) {
        e.preventDefault();
        e.returnValue = "";
      }
    };
    window.addEventListener("beforeunload", onBeforeUnload);
    return () => window.removeEventListener("beforeunload", onBeforeUnload);
  }, []);

  const [approvals, setApprovals] = useState<ToolApproval[]>([]);
  const [toolCalls, setToolCalls] = useState<ToolCall[]>([]);
  const [terminalCmd, setTerminalCmd] = useState("");
  const [workbenchError, setWorkbenchError] = useState<string | null>(null);
  const [busyApprovalId, setBusyApprovalId] = useState<string | null>(null);

  const [runners, setRunners] = useState<DetectedTestRunner[]>([]);
  const [runningTestId, setRunningTestId] = useState<string | null>(null);
  const [lastTestResult, setLastTestResult] = useState<TestRunResult | null>(
    null,
  );

  const [gitStatus, setGitStatus] = useState<GitStatus | null>(null);
  const [gitDiffText, setGitDiffText] = useState("");
  const [checkpointMsg, setCheckpointMsg] = useState("");
  const [fileChanges, setFileChanges] = useState<FileChangeRecord[]>([]);
  const [selectedChangeId, setSelectedChangeId] = useState<string | null>(null);

  useEffect(() => {
    void (async () => {
      try {
        const list = await apiClient.listProjects();
        setProjects(list);
        if (!useAppStore.getState().selectedProjectId && list.length > 0) {
          setSelectedProjectId(list[0].id);
        }
      } catch {
        // handled by empty/error state
      }
    })();
  }, [setProjects, setSelectedProjectId]);

  const activeProjectId = selectedProjectId ?? projects[0]?.id ?? null;

  const refreshTree = useCallback(async (projId: string) => {
    setLoadingTree(true);
    setTreeError(null);
    try {
      const nodes = await apiClient.getProjectFileTree(projId);
      setTree(nodes);
    } catch (err) {
      setTreeError(
        err instanceof Error ? err.message : "Failed to load file tree.",
      );
    } finally {
      setLoadingTree(false);
    }
  }, []);

  const refreshWorkbench = useCallback(
    async (projId: string) => {
      try {
        const [apList, callList, gitSt, detRunners, changes] =
          await Promise.all([
            apiClient.listApprovals({ project_id: projId }),
            apiClient.listToolCalls({ project_id: projId }),
            apiClient.getGitStatus(projId),
            apiClient.detectProjectTests(projId),
            apiClient.listFileChanges(projId),
          ]);
        setApprovals(apList);
        setPendingApprovals(apList.filter((a) => a.status === "pending"));
        setToolCalls(callList);
        setGitStatus(gitSt);
        setRunners(detRunners);
        setFileChanges(changes);
        setWorkbenchError(null);
      } catch (err) {
        setWorkbenchError(
          err instanceof Error
            ? err.message
            : "Failed to load workspace tools.",
        );
      }
    },
    [setPendingApprovals],
  );

  useEffect(() => {
    if (!activeProjectId) return;
    setOpenFilePath(null);
    setFileContent("");
    setSavedContent("");
    setFileSha(null);
    setGitDiffText("");
    setLastTestResult(null);
    setSelectedChangeId(null);
    void refreshTree(activeProjectId);
    void refreshWorkbench(activeProjectId);
  }, [activeProjectId, refreshTree, refreshWorkbench]);

  useEffect(() => {
    if (!activeProjectId || approvalsVersion === 0) return;
    void refreshWorkbench(activeProjectId);
    const currentPath = openFilePathRef.current;
    if (currentPath && !isDirtyRef.current) {
      void (async () => {
        try {
          const loaded = await apiClient.readProjectFile(
            activeProjectId,
            currentPath,
          );
          if (openFilePathRef.current === currentPath && !isDirtyRef.current) {
            setFileContent(loaded.content);
            setSavedContent(loaded.content);
            setFileSha(loaded.sha256);
          }
        } catch {
          // file may have been deleted
        }
      })();
    }
  }, [approvalsVersion, activeProjectId, refreshWorkbench]);

  const handleOpenFile = async (relPath: string) => {
    if (!activeProjectId) return;
    if (
      isDirtyRef.current &&
      openFilePathRef.current !== relPath &&
      !window.confirm(
        "You have unsaved changes. Discard them and open another file?",
      )
    ) {
      return;
    }
    setLoadingFile(true);
    setEditorError(null);
    setEditorNotice(null);
    try {
      const res = await apiClient.readProjectFile(activeProjectId, relPath);
      setOpenFilePath(res.relative_path);
      if (page !== 3) go(3);
      setFileContent(res.content);
      setSavedContent(res.content);
      setFileSha(res.sha256);
    } catch (err) {
      setEditorError(
        err instanceof Error ? err.message : "Failed to open file.",
      );
    } finally {
      setLoadingFile(false);
    }
  };

  const handleSaveFile = async () => {
    if (!activeProjectId || !openFilePath || savingFile) return;
    setSavingFile(true);
    setEditorError(null);
    setEditorNotice(null);
    try {
      const res = await apiClient.saveProjectFile(activeProjectId, {
        path: openFilePath,
        content: fileContent,
        expected_sha256: fileSha,
      });
      setFileSha(res.sha256);
      setSavedContent(fileContent);
      setEditorNotice(
        `Saved ${res.relative_path} (${res.bytes_written} bytes).`,
      );
      void refreshWorkbench(activeProjectId);
    } catch (err) {
      setEditorError(
        err instanceof Error ? err.message : "Failed to save file.",
      );
    } finally {
      setSavingFile(false);
    }
  };

  const handleProposePatch = async () => {
    if (!activeProjectId || !openFilePath) return;
    setEditorError(null);
    setEditorNotice(null);
    try {
      await apiClient.proposePatch(activeProjectId, {
        path: openFilePath,
        change_type: "modify",
        new_content: fileContent,
        expected_sha256: fileSha,
        summary: `Patch ${openFilePath}`,
      });
      setEditorNotice(
        `Proposed patch for ${openFilePath}. Review in Approvals tab.`,
      );
      setWorkbenchTab("approvals");
      bumpApprovalsVersion();
      await refreshWorkbench(activeProjectId);
    } catch (err) {
      setEditorError(
        err instanceof Error ? err.message : "Failed to propose patch.",
      );
    }
  };

  const handleSearch = async (e: FormEvent) => {
    e.preventDefault();
    if (!activeProjectId || !searchQuery.trim()) return;
    setSearching(true);
    setTreeError(null);
    try {
      const res = await apiClient.searchProjectFiles(
        activeProjectId,
        searchQuery.trim(),
      );
      setSearchResults(res);
    } catch (err) {
      setTreeError(err instanceof Error ? err.message : "Search failed.");
    } finally {
      setSearching(false);
    }
  };

  const handleProposeTerminal = async (e: FormEvent) => {
    e.preventDefault();
    if (!activeProjectId || !terminalCmd.trim()) return;
    setWorkbenchError(null);
    try {
      await apiClient.proposeTerminalCommand(
        activeProjectId,
        terminalCmd.trim(),
      );
      setTerminalCmd("");
      setWorkbenchTab("approvals");
      go(29);
      bumpApprovalsVersion();
      await refreshWorkbench(activeProjectId);
    } catch (err) {
      setWorkbenchError(
        err instanceof Error ? err.message : "Command rejected.",
      );
    }
  };

  const handleDecision = async (
    approvalId: string,
    decision: "approve" | "reject",
  ) => {
    if (!activeProjectId) return;
    setBusyApprovalId(approvalId);
    setWorkbenchError(null);
    try {
      if (decision === "approve") {
        await apiClient.approveToolAction(approvalId);
      } else {
        await apiClient.rejectToolAction(approvalId);
      }
      bumpApprovalsVersion();
      await refreshTree(activeProjectId);
    } catch (err) {
      setWorkbenchError(
        err instanceof Error ? err.message : "Approval decision failed.",
      );
    } finally {
      setBusyApprovalId(null);
    }
  };

  const handleCancelToolCall = async (toolCallId: string) => {
    if (!activeProjectId) return;
    setWorkbenchError(null);
    try {
      await apiClient.cancelToolCall(toolCallId);
      await refreshWorkbench(activeProjectId);
    } catch (err) {
      setWorkbenchError(
        err instanceof Error ? err.message : "Failed to stop command.",
      );
    }
  };

  const handleRunTests = async (runnerId: string) => {
    if (!activeProjectId) return;
    setRunningTestId(runnerId);
    setWorkbenchError(null);
    try {
      const res = await apiClient.runProjectTests(activeProjectId, runnerId);
      setLastTestResult(res);
      await refreshWorkbench(activeProjectId);
    } catch (err) {
      setWorkbenchError(
        err instanceof Error ? err.message : "Test execution failed.",
      );
    } finally {
      setRunningTestId(null);
    }
  };

  const handleGitDiff = async (relPath?: string) => {
    if (!activeProjectId) return;
    setWorkbenchError(null);
    try {
      const res = await apiClient.getGitDiff(activeProjectId, relPath);
      setGitDiffText(res.diff);
    } catch (err) {
      setWorkbenchError(
        err instanceof Error ? err.message : "Failed to load Git diff.",
      );
    }
  };

  const handleProposeCheckpoint = async (e: FormEvent) => {
    e.preventDefault();
    if (!activeProjectId || !checkpointMsg.trim()) return;
    setWorkbenchError(null);
    try {
      await apiClient.proposeGitCheckpoint(
        activeProjectId,
        checkpointMsg.trim(),
      );
      setCheckpointMsg("");
      setWorkbenchTab("approvals");
      go(18);
      bumpApprovalsVersion();
      await refreshWorkbench(activeProjectId);
    } catch (err) {
      setWorkbenchError(
        err instanceof Error
          ? err.message
          : "Failed to propose Git checkpoint.",
      );
    }
  };

  if (projects.length === 0) {
    return (
      <div className="p-6">
        <StateBlock
          kind="empty"
          title="Belum ada proyek"
          description="Buka folder proyek untuk mengedit kode, meninjau patch, dan menjalankan tes."
          actionLabel="Buka proyek"
          onAction={() => setActiveView("projects")}
        />
      </div>
    );
  }

  const isDirty = openFilePath !== null && fileContent !== savedContent;
  const leave = (destination: number) => {
    if (!isDirty || window.confirm("Tinggalkan perubahan yang belum disimpan?"))
      go(destination);
  };
  const pendingCount = approvals.filter((a) => a.status === "pending").length;

  return (
    <div
      className="prism-workbench flex h-full w-full min-w-0 flex-col overflow-hidden"
      data-screen={page}
      data-files={files}
      data-pending={approvals.some((a) => a.status === "pending")}
      data-editor={page === 3 && workbenchTab !== "history"}
    >
      <header className="flex flex-wrap items-center justify-between gap-2 border-b border-[var(--border-subtle)] bg-[var(--bg-surface)] px-4 py-2.5">
        <div className="flex flex-wrap items-center gap-2.5">
          <h1 className="text-[14px] font-semibold text-[var(--text-primary)]">
            {page === 18
              ? "Tinjau patch"
              : page === 19
                ? "Terminal"
                : page === 20
                  ? "Hasil tes"
                  : page === 29
                    ? "Izin perintah"
                    : page === 59
                      ? "Git & commit"
                      : "Ruang kode"}
          </h1>
          <label htmlFor="workspace-project-select" className="sr-only">
            Active project
          </label>
          <select
            id="workspace-project-select"
            value={activeProjectId ?? ""}
            onChange={(e) => {
              if (
                isDirtyRef.current &&
                !window.confirm(
                  "You have unsaved changes. Discard them and switch projects?",
                )
              ) {
                return;
              }
              setSelectedProjectId(e.target.value || null);
            }}
            className="rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1 text-[12px] text-[var(--text-primary)]"
          >
            {projects.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
          </select>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            aria-expanded={files}
            onClick={() => setFiles(!files)}
          >
            Berkas
          </button>
          <button
            type="button"
            onClick={() => {
              if (
                !isDirty ||
                window.confirm("Tinggalkan perubahan yang belum disimpan?")
              )
                go(0);
            }}
          >
            Chat
          </button>
          {openFilePath && (
            <>
              <span className="truncate font-mono text-[12px] text-[var(--text-secondary)]">
                {openFilePath}
                {isDirty ? " *" : ""}
              </span>
              <button
                type="button"
                disabled={!isDirty || savingFile}
                onClick={() => void handleSaveFile()}
                className="rounded-[6px] bg-[var(--accent-ember)] px-2.5 py-1 text-[12px] font-semibold text-[#121110] disabled:opacity-40"
              >
                {savingFile ? "Saving..." : "Save"}
              </button>
              <button
                type="button"
                disabled={!isDirty}
                onClick={() => void handleProposePatch()}
                className="rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1 text-[12px] text-[var(--text-primary)] hover:border-[var(--accent-ember)] disabled:opacity-40"
              >
                Usulkan patch
              </button>
            </>
          )}
        </div>
      </header>

      <div className="flex min-h-0 flex-1 flex-col overflow-hidden lg:flex-row">
        <aside
          hidden={!files}
          className="flex max-h-[200px] shrink-0 flex-col border-b border-[var(--border-subtle)] bg-[var(--bg-surface)]/70 lg:max-h-none lg:w-[240px] lg:border-r lg:border-b-0"
        >
          <div className="file-heading">
            <h2>{projects.find((p) => p.id === activeProjectId)?.name}</h2>
            {gitStatus?.branch && <small>⑂ {gitStatus.branch}</small>}
          </div>
          <div className="flex items-center gap-1 border-b border-[var(--border-subtle)] p-2">
            <button
              type="button"
              onClick={() => setSidebarTab("files")}
              className={`rounded-[4px] px-2.5 py-1 text-[11.5px] font-medium ${
                sidebarTab === "files"
                  ? "bg-[var(--bg-elevated)] text-[var(--text-primary)]"
                  : "text-[var(--text-secondary)]"
              }`}
            >
              Files
            </button>
            <button
              type="button"
              onClick={() => setSidebarTab("search")}
              className={`rounded-[4px] px-2.5 py-1 text-[11.5px] font-medium ${
                sidebarTab === "search"
                  ? "bg-[var(--bg-elevated)] text-[var(--text-primary)]"
                  : "text-[var(--text-secondary)]"
              }`}
            >
              Search
            </button>
          </div>

          <div className="flex-1 overflow-y-auto p-2">
            {sidebarTab === "files" ? (
              loadingTree ? (
                <div className="p-2 text-[12px] text-[var(--text-muted)]">
                  Loading files...
                </div>
              ) : treeError ? (
                <StateBlock
                  kind="error"
                  title="Tree error"
                  description={treeError}
                  actionLabel="Retry"
                  onAction={() =>
                    activeProjectId && void refreshTree(activeProjectId)
                  }
                />
              ) : tree.length === 0 ? (
                <div className="p-2 text-[12px] text-[var(--text-muted)]">
                  Project directory is empty.
                </div>
              ) : (
                <FileTreeList
                  nodes={tree}
                  activePath={openFilePath}
                  onSelectFile={(p) => void handleOpenFile(p)}
                />
              )
            ) : (
              <div className="flex flex-col gap-2">
                <form
                  onSubmit={(e) => void handleSearch(e)}
                  className="flex gap-1.5"
                >
                  <label htmlFor="workspace-search-input" className="sr-only">
                    Search project files
                  </label>
                  <input
                    id="workspace-search-input"
                    type="text"
                    value={searchQuery}
                    onChange={(e) => setSearchQuery(e.target.value)}
                    placeholder="Search text..."
                    className="min-w-0 flex-1 rounded-[4px] border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1 text-[12px] text-[var(--text-primary)]"
                  />
                  <button
                    type="submit"
                    disabled={searching}
                    className="rounded-[4px] bg-[var(--accent-ember)] px-2 py-1 text-[11px] font-semibold text-[#121110]"
                  >
                    Find
                  </button>
                </form>
                <ul className="flex flex-col gap-1">
                  {searchResults.map((m, idx) => (
                    <li key={`${m.relative_path}-${m.line_number}-${idx}`}>
                      <button
                        type="button"
                        onClick={() => void handleOpenFile(m.relative_path)}
                        className="w-full rounded-[4px] border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-1.5 text-left hover:border-[var(--accent-ember)]"
                      >
                        <div className="truncate font-mono text-[11px] text-[var(--accent-ember-text)]">
                          {m.relative_path}:{m.line_number}
                        </div>
                        <div className="truncate font-mono text-[11px] text-[var(--text-secondary)]">
                          {m.line_text}
                        </div>
                      </button>
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </div>
          <div className="project-shortcuts">
            <button onClick={() => leave(27)}>Ringkasan proyek</button>
            <button onClick={() => leave(0)}>Percakapan</button>
          </div>
        </aside>

        <div className="work-pane flex min-h-0 min-w-0 flex-1 flex-col overflow-hidden">
          <div className="min-h-0 flex-1 overflow-auto p-3">
            {editorError && (
              <div
                role="alert"
                className="mb-2 rounded-[6px] border border-[var(--status-error)]/40 bg-[var(--status-error)]/10 px-3 py-1.5 text-[12px] text-[var(--status-error)]"
              >
                {editorError}
              </div>
            )}
            {editorNotice && (
              <div
                role="status"
                className="mb-2 rounded-[6px] border border-[var(--accent-ember)]/40 bg-[var(--bg-surface)] px-3 py-1.5 text-[12px] text-[var(--accent-ember-text)]"
              >
                {editorNotice}
              </div>
            )}
            {loadingFile ? (
              <StateBlock kind="loading" title="Opening file..." />
            ) : !openFilePath ? (
              <StateBlock
                kind="empty"
                title="Pilih berkas untuk diedit"
                description="Buka berkas dari panel Berkas. Simpan perubahan langsung atau ajukan patch untuk ditinjau."
              />
            ) : (
              <CodeEditor
                filePath={openFilePath}
                value={fileContent}
                onChange={setFileContent}
                onSave={() => void handleSaveFile()}
              />
            )}
          </div>

          <section className="flex max-h-[45%] min-h-[210px] shrink-0 flex-col border-t border-[var(--border-subtle)] bg-[var(--bg-surface)]">
            <div
              role="tablist"
              aria-label="Workspace tools"
              className="flex flex-wrap items-center gap-1 border-b border-[var(--border-subtle)] px-3 py-1.5"
            >
              <button
                type="button"
                role="tab"
                aria-selected={page === 3 && workbenchTab !== "history"}
                onClick={() => {
                  setWorkbenchTab("approvals");
                  go(3);
                }}
              >
                Ruang kode
              </button>
              {(
                [
                  {
                    id: "approvals",
                    label: `Tinjau patch${pendingCount ? ` (${pendingCount})` : ""}`,
                  },
                  { id: "terminal", label: "Terminal" },
                  { id: "tests", label: "Hasil tes" },
                  { id: "git", label: "Git" },
                  { id: "history", label: "Riwayat" },
                ] as Array<{ id: WorkbenchTab; label: string }>
              ).map((tab) => (
                <button
                  key={tab.id}
                  type="button"
                  role="tab"
                  aria-selected={
                    workbenchTab === tab.id &&
                    (page !== 3 || tab.id === "history")
                  }
                  onClick={() => {
                    setWorkbenchTab(tab.id);
                    if (tab.id !== "history")
                      go(
                        { approvals: 18, terminal: 19, tests: 20, git: 59 }[
                          tab.id
                        ],
                      );
                  }}
                  className={`rounded-[4px] px-2.5 py-1 text-[11.5px] font-medium ${
                    workbenchTab === tab.id
                      ? "bg-[var(--bg-elevated)] text-[var(--accent-ember-text)]"
                      : "text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                  }`}
                >
                  {tab.label}
                </button>
              ))}
            </div>

            <div className="flex-1 overflow-y-auto p-3">
              {workbenchError && (
                <div
                  role="alert"
                  className="mb-2 rounded-[6px] border border-[var(--status-error)]/40 bg-[var(--status-error)]/10 px-3 py-1.5 text-[12px] text-[var(--status-error)]"
                >
                  {workbenchError}
                </div>
              )}

              {workbenchTab === "approvals" && (
                <div className="flex flex-col gap-2.5">
                  {approvals.length === 0 ? (
                    <div className="text-[12px] text-[var(--text-muted)]">
                      Belum ada permintaan izin. Usulan perubahan berkas,
                      perintah dan checkpoint Git akan muncul di sini.
                    </div>
                  ) : (
                    approvals.map((ap) => (
                      <article
                        key={ap.id}
                        className="flex flex-col gap-2 rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3"
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="flex flex-wrap items-center gap-2">
                            <span className="text-[12.5px] font-semibold text-[var(--text-primary)]">
                              {ap.summary}
                            </span>
                            <span className="rounded-[4px] border border-[var(--border-subtle)] px-1.5 py-0.5 font-mono text-[10.5px] text-[var(--text-muted)]">
                              {ap.action_type} / {ap.risk_level}
                            </span>
                            <StatusDot
                              tone={
                                ap.status === "approved"
                                  ? "ok"
                                  : ap.status === "rejected"
                                    ? "error"
                                    : "warn"
                              }
                              label={ap.status}
                            />
                          </div>
                          {ap.status === "pending" && (
                            <div className="flex items-center gap-1.5">
                              <button
                                type="button"
                                disabled={busyApprovalId === ap.id}
                                onClick={() =>
                                  void handleDecision(ap.id, "approve")
                                }
                                className="rounded-[4px] bg-[var(--accent-ember)] px-2.5 py-1 text-[11.5px] font-semibold text-[#121110] disabled:opacity-40"
                              >
                                Approve
                              </button>
                              <button
                                type="button"
                                disabled={busyApprovalId === ap.id}
                                onClick={() =>
                                  void handleDecision(ap.id, "reject")
                                }
                                className="rounded-[4px] border border-[var(--status-error)]/40 px-2.5 py-1 text-[11.5px] text-[var(--status-error)] disabled:opacity-40"
                              >
                                Reject
                              </button>
                            </div>
                          )}
                        </div>
                        {ap.action_type === "file_write" ||
                        ap.action_type === "file_delete" ? (
                          <DiffViewer
                            diff={ap.preview_text}
                            title={ap.summary}
                          />
                        ) : (
                          <pre className="overflow-x-auto rounded-[4px] border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-2 font-mono text-[11.5px] text-[var(--text-secondary)]">
                            {ap.preview_text}
                          </pre>
                        )}
                      </article>
                    ))
                  )}
                </div>
              )}

              {workbenchTab === "terminal" && (
                <div className="flex flex-col gap-3">
                  <div className="ps-preview">
                    <code>
                      PS{" "}
                      {
                        projects.find((p) => p.id === activeProjectId)
                          ?.root_path
                      }
                      &gt; {terminalCmd}
                    </code>
                    <p>Perintah memerlukan persetujuan sebelum dijalankan.</p>
                  </div>
                  <form
                    onSubmit={(e) => void handleProposeTerminal(e)}
                    className="flex flex-wrap gap-2"
                  >
                    <label htmlFor="terminal-command-input" className="sr-only">
                      Terminal command
                    </label>
                    <input
                      id="terminal-command-input"
                      type="text"
                      value={terminalCmd}
                      onChange={(e) => setTerminalCmd(e.target.value)}
                      placeholder="Enter command (e.g. git status, python --version)..."
                      className="min-w-0 flex-1 rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1.5 font-mono text-[12px] text-[var(--text-primary)]"
                    />
                    <button
                      type="submit"
                      disabled={!terminalCmd.trim()}
                      className="rounded-[6px] bg-[var(--accent-ember)] px-3 py-1.5 text-[12px] font-semibold text-[#121110] disabled:opacity-40"
                    >
                      Propose Command
                    </button>
                  </form>
                  <div className="flex flex-col gap-2">
                    {toolCalls
                      .filter((tc) => tc.tool_name === "terminal_exec")
                      .slice(0, 8)
                      .map((tc) => {
                        const out = tc.output as {
                          stdout?: string;
                          stderr?: string;
                        } | null;
                        return (
                          <div
                            key={tc.id}
                            className="rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-2.5 text-[12px]"
                          >
                            <div className="flex flex-wrap items-center justify-between gap-2">
                              <span className="font-mono text-[11.5px] text-[var(--text-primary)]">
                                {String(tc.input.command ?? tc.tool_name)}
                              </span>
                              <div className="flex items-center gap-2">
                                <span className="font-mono text-[11px] text-[var(--text-muted)]">
                                  {tc.status}
                                  {tc.exit_code !== null
                                    ? ` (exit ${tc.exit_code})`
                                    : ""}
                                </span>
                                {tc.status === "running" && (
                                  <button
                                    type="button"
                                    onClick={() =>
                                      void handleCancelToolCall(tc.id)
                                    }
                                    className="rounded-[4px] border border-[var(--status-error)]/40 px-2 py-0.5 text-[11px] text-[var(--status-error)]"
                                  >
                                    Stop
                                  </button>
                                )}
                              </div>
                            </div>
                            {(out?.stdout || out?.stderr) && (
                              <pre className="mt-1.5 max-h-[140px] overflow-auto font-mono text-[11.5px] text-[var(--text-secondary)]">
                                {[out.stdout, out.stderr]
                                  .filter(Boolean)
                                  .join("\n")}
                              </pre>
                            )}
                          </div>
                        );
                      })}
                  </div>
                </div>
              )}

              {workbenchTab === "tests" && (
                <div className="flex flex-col gap-3">
                  {runners.length === 0 ? (
                    <div className="text-[12px] text-[var(--text-muted)]">
                      Tidak ditemukan konfigurasi pytest, npm test atau cargo
                      test.
                    </div>
                  ) : (
                    <div className="flex flex-col gap-2">
                      {runners.map((r) => (
                        <div
                          key={r.id}
                          className="flex flex-wrap items-center justify-between gap-2 rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-2.5"
                        >
                          <div>
                            <div className="text-[12.5px] font-medium text-[var(--text-primary)]">
                              {r.label}
                            </div>
                            <div className="font-mono text-[11px] text-[var(--text-muted)]">
                              {r.command}
                            </div>
                          </div>
                          <button
                            type="button"
                            disabled={runningTestId !== null}
                            onClick={() => void handleRunTests(r.id)}
                            className="rounded-[6px] bg-[var(--accent-ember)] px-3 py-1 text-[12px] font-semibold text-[#121110] disabled:opacity-40"
                          >
                            {runningTestId === r.id
                              ? "Running..."
                              : "Run Tests"}
                          </button>
                        </div>
                      ))}
                    </div>
                  )}
                  {lastTestResult && (
                    <div className="rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 text-[12px]">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <StatusDot
                          tone={
                            lastTestResult.status === "passed" ? "ok" : "error"
                          }
                          label={`Tests ${lastTestResult.status} (exit ${lastTestResult.exit_code ?? "N/A"})`}
                        />
                        <span className="font-mono text-[11px] text-[var(--text-muted)]">
                          {lastTestResult.duration_ms} ms
                        </span>
                      </div>
                      <pre className="mt-2 max-h-[160px] overflow-auto font-mono text-[11.5px] text-[var(--text-secondary)]">
                        {[lastTestResult.stdout, lastTestResult.stderr]
                          .filter(Boolean)
                          .join("\n") || "(no output)"}
                      </pre>
                    </div>
                  )}
                </div>
              )}

              {workbenchTab === "git" && (
                <div className="flex flex-col gap-3">
                  {!gitStatus || !gitStatus.is_git_repo ? (
                    <div className="text-[12px] text-[var(--text-muted)]">
                      Folder proyek ini belum memiliki repositori Git.
                    </div>
                  ) : (
                    <>
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex items-center gap-2 font-mono text-[12px]">
                          <span className="text-[var(--accent-ember-text)]">
                            Branch: {gitStatus.branch ?? "detached"}
                          </span>
                          <span className="text-[var(--text-muted)]">
                            (
                            {gitStatus.is_clean
                              ? "clean"
                              : `${gitStatus.changed_files.length} changed`}
                            )
                          </span>
                        </div>
                        <button
                          type="button"
                          onClick={() => void handleGitDiff()}
                          className="rounded-[4px] border border-[var(--border-subtle)] px-2 py-0.5 text-[11px] text-[var(--text-secondary)] hover:border-[var(--accent-ember)]"
                        >
                          View All Diff
                        </button>
                      </div>

                      {!gitStatus.is_clean && (
                        <form
                          onSubmit={(e) => void handleProposeCheckpoint(e)}
                          className="flex flex-wrap gap-2"
                        >
                          <label
                            htmlFor="git-checkpoint-input"
                            className="sr-only"
                          >
                            Checkpoint label
                          </label>
                          <input
                            id="git-checkpoint-input"
                            type="text"
                            value={checkpointMsg}
                            onChange={(e) => setCheckpointMsg(e.target.value)}
                            placeholder="Checkpoint label..."
                            className="min-w-0 flex-1 rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1 text-[12px] text-[var(--text-primary)]"
                          />
                          <button
                            type="submit"
                            disabled={!checkpointMsg.trim()}
                            className="rounded-[6px] bg-[var(--accent-ember)] px-3 py-1 text-[12px] font-semibold text-[#121110] disabled:opacity-40"
                          >
                            Propose Checkpoint
                          </button>
                        </form>
                      )}

                      {gitStatus.changed_files.length > 0 && (
                        <ul className="flex flex-col gap-1">
                          {gitStatus.changed_files.map((f) => (
                            <li key={`${f.status}-${f.path}`}>
                              <button
                                type="button"
                                onClick={() => void handleGitDiff(f.path)}
                                className="flex w-full items-center gap-2 rounded-[4px] border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2.5 py-1 text-left font-mono text-[11.5px] hover:border-[var(--accent-ember)]"
                              >
                                <span className="text-[var(--accent-ember-text)]">
                                  {f.status}
                                </span>
                                <span className="truncate text-[var(--text-primary)]">
                                  {f.path}
                                </span>
                              </button>
                            </li>
                          ))}
                        </ul>
                      )}

                      {gitDiffText && (
                        <DiffViewer diff={gitDiffText} title="Git Diff" />
                      )}
                    </>
                  )}
                </div>
              )}

              {workbenchTab === "history" && (
                <div className="flex flex-col gap-2">
                  {fileChanges.length === 0 ? (
                    <div className="text-[12px] text-[var(--text-muted)]">
                      No recorded file changes yet.
                    </div>
                  ) : (
                    fileChanges.map((fc) => (
                      <div
                        key={fc.id}
                        className="rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-2.5 text-[12px]"
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <span className="font-mono text-[var(--text-primary)]">
                            {fc.relative_path}
                          </span>
                          <div className="flex items-center gap-2">
                            <span className="font-mono text-[11px] text-[var(--text-muted)]">
                              {fc.change_type} ({fc.source})
                            </span>
                            {fc.diff_text && (
                              <button
                                type="button"
                                onClick={() =>
                                  setSelectedChangeId((cur) =>
                                    cur === fc.id ? null : fc.id,
                                  )
                                }
                                className="rounded-[4px] border border-[var(--border-subtle)] px-2 py-0.5 text-[11px] text-[var(--text-secondary)]"
                              >
                                Diff
                              </button>
                            )}
                          </div>
                        </div>
                      </div>
                    ))
                  )}
                  {selectedChangeId && (
                    <DiffViewer
                      diff={
                        fileChanges.find((fc) => fc.id === selectedChangeId)
                          ?.diff_text ?? ""
                      }
                      title="Recorded File Change"
                    />
                  )}
                </div>
              )}
            </div>
          </section>
          {page === 3 && workbenchTab !== "history" && !pendingCount && (
            <div className="code-actions">
              {openFilePath && (
                <button
                  onClick={async () => {
                    try {
                      await navigator.clipboard.writeText(fileContent);
                      setEditorNotice("Kode disalin.");
                    } catch {
                      setEditorError("Tidak dapat menyalin kode.");
                    }
                  }}
                >
                  Salin
                </button>
              )}
              <span>Terminal</span>
              <button onClick={() => go(19)}>Buka</button>
            </div>
          )}
        </div>
      </div>
      {[3, 18, 19, 20].includes(page) && (
        <WorkspaceActivity
          leave={leave}
          project={activeProjectId}
          file={openFilePath}
          pending={pendingCount}
        />
      )}
    </div>
  );
}
function WorkspaceActivity({
  leave,
  project,
  file,
  pending,
}: {
  leave: (id: number) => void;
  project: string | null;
  file: string | null;
  pending: number;
}) {
  const id = useAppStore((s) => s.selectedConversationId);
  const selected = useAppStore((s) =>
    s.conversations.find((g) => g.id === id && g.project_id === project),
  );
  const run = useAppStore(
    (s) => s.workflowsById[s.activeWorkflowIdByConversation[id ?? ""] ?? ""],
  );
  const active = run?.project_id === project ? run : undefined;
  const usage = useAppStore((s) => s.usageByConversation[id ?? ""]?.totals);
  const limit = active?.max_steps ?? selected?.step_limit ?? 12;
  return (
    <aside className="prism-activity workspace-activity">
      <div className="activity-title">
        <h2>Aktivitas</h2>
        {active && (
          <button onClick={() => leave(4)}>RUN {active.id.slice(0, 5)}</button>
        )}
      </div>
      {active?.tasks.map((t) => (
        <div className="task-line" data-state={t.status} key={t.id}>
          <small>{t.status}</small>
          <b>{t.assigned_agent_name ?? "Agen"}</b>
          <p>{t.title}</p>
        </div>
      ))}
      {!active && <p>Belum ada proses aktif.</p>}
      <button onClick={() => leave(4)}>Alur kerja →</button>
      <hr />
      <h2>Anggaran grup</h2>
      <progress max={limit} value={active?.current_step ?? 0} />
      <p>
        {active?.current_step ?? 0} / {limit} langkah
      </p>
      {selected && (
        <p>
          {(usage?.input_tokens ?? 0) + (usage?.output_tokens ?? 0)} token
          tercatat
        </p>
      )}
      <hr />
      <h2>Artefak</h2>
      {file && <p style={{ overflowWrap: "anywhere" }}>{file}</p>}
      {pending > 0 && (
        <button onClick={() => go(18)}>{pending} permintaan izin</button>
      )}
      {!file && !pending && <p>Belum ada artefak.</p>}
    </aside>
  );
}
