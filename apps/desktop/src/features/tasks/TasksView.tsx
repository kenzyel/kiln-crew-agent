import { useCallback, useEffect, useMemo, useState } from "react";
import { StateBlock } from "../../components/StateBlock";
import { StatusDot } from "../../components/StatusDot";
import { apiClient } from "../../lib/apiClient";
import { useAppStore } from "../../stores/appStore";
import type { WorkflowDetail, WorkflowSummary } from "../../types/api";

type FilterStatus = "all" | "active" | "paused" | "completed" | "failed" | "cancelled";

function statusTone(status: string): "ok" | "warn" | "error" | "muted" {
  if (status === "completed") return "ok";
  if (status === "failed" || status === "blocked") return "error";
  if (status === "running" || status === "planning" || status === "paused" || status === "queued") {
    return "warn";
  }
  return "muted";
}

export function TasksView() {
  const selectedProjectId = useAppStore((s) => s.selectedProjectId);
  const workflowsById = useAppStore((s) => s.workflowsById);
  const upsertWorkflow = useAppStore((s) => s.upsertWorkflow);
  const selectedWorkflowId = useAppStore((s) => s.selectedWorkflowId);
  const setSelectedWorkflowId = useAppStore((s) => s.setSelectedWorkflowId);
  const selectedTaskId = useAppStore((s) => s.selectedTaskId);
  const setSelectedTaskId = useAppStore((s) => s.setSelectedTaskId);

  const [summaries, setSummaries] = useState<WorkflowSummary[]>([]);
  const [loadingList, setLoadingList] = useState(true);
  const [listError, setListError] = useState<string | null>(null);
  const [filterStatus, setFilterStatus] = useState<FilterStatus>("all");
  const [loadingDetail, setLoadingDetail] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);

  const loadList = useCallback(async () => {
    setLoadingList(true);
    setListError(null);
    try {
      const items = await apiClient.listWorkflows({ project_id: selectedProjectId });
      setSummaries(items);
      const currentSelected = useAppStore.getState().selectedWorkflowId;
      if (!currentSelected && items.length > 0) {
        setSelectedWorkflowId(items[0].id);
      }
    } catch (err) {
      setListError(err instanceof Error ? err.message : "Failed to load workflows.");
    } finally {
      setLoadingList(false);
    }
  }, [selectedProjectId, setSelectedWorkflowId]);

  const loadDetail = useCallback(
    async (wfId: string) => {
      setLoadingDetail(true);
      setActionError(null);
      try {
        const detail = await apiClient.getWorkflow(wfId);
        upsertWorkflow(detail);
      } catch (err) {
        setActionError(err instanceof Error ? err.message : "Failed to load workflow details.");
      } finally {
        setLoadingDetail(false);
      }
    },
    [upsertWorkflow],
  );

  useEffect(() => {
    void loadList();
  }, [loadList]);

  useEffect(() => {
    if (selectedWorkflowId) {
      void loadDetail(selectedWorkflowId);
    }
  }, [selectedWorkflowId, loadDetail]);

  const filteredSummaries = useMemo(() => {
    if (filterStatus === "all") return summaries;
    if (filterStatus === "active") {
      return summaries.filter((w) => w.status === "planning" || w.status === "running");
    }
    return summaries.filter((w) => w.status === filterStatus);
  }, [summaries, filterStatus]);

  const activeDetail: WorkflowDetail | undefined = selectedWorkflowId
    ? workflowsById[selectedWorkflowId]
    : undefined;

  const taskKeyById = useMemo(() => {
    const map: Record<string, string> = {};
    for (const t of activeDetail?.tasks ?? []) {
      map[t.id] = t.task_key;
    }
    return map;
  }, [activeDetail]);

  const runWorkflowAction = async (fn: () => Promise<WorkflowDetail>) => {
    setActionError(null);
    try {
      const updated = await fn();
      upsertWorkflow(updated);
      setSummaries((prev) =>
        prev.map((s) => (s.id === updated.id ? { ...s, status: updated.status, task_counts: updated.task_counts } : s)),
      );
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Workflow action failed.");
    }
  };

  return (
    <div className="flex h-full w-full flex-col overflow-hidden lg:flex-row">
      <div className="flex max-h-[220px] shrink-0 flex-col border-b border-[var(--border-subtle)] bg-[var(--bg-surface)]/70 lg:max-h-none lg:w-[280px] lg:border-r lg:border-b-0">
        <div className="flex flex-col gap-2.5 border-b border-[var(--border-subtle)] p-3">
          <div className="flex items-center justify-between gap-2">
            <h1 className="text-[14px] font-semibold text-[var(--text-primary)]">Tasks & Workflows</h1>
            <button
              type="button"
              onClick={() => void loadList()}
              className="rounded-[4px] border border-[var(--border-subtle)] px-2 py-0.5 text-[11px] text-[var(--text-secondary)] hover:border-[var(--accent-ember)]"
            >
              Refresh
            </button>
          </div>
          <div className="flex flex-wrap gap-1">
            {(["all", "active", "paused", "completed", "failed", "cancelled"] as FilterStatus[]).map(
              (st) => (
                <button
                  key={st}
                  type="button"
                  onClick={() => setFilterStatus(st)}
                  className={`rounded-[4px] px-2 py-0.5 text-[11px] capitalize ${
                    filterStatus === st
                      ? "bg-[var(--accent-ember)] font-semibold text-[#121110]"
                      : "border border-[var(--border-subtle)] text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                  }`}
                >
                  {st}
                </button>
              ),
            )}
          </div>
        </div>

        <div className="flex-1 overflow-y-auto p-2">
          {loadingList ? (
            <StateBlock kind="loading" title="Loading workflows..." />
          ) : listError ? (
            <StateBlock
              kind="error"
              title="Could not load workflows"
              description={listError}
              actionLabel="Retry"
              onAction={() => void loadList()}
            />
          ) : filteredSummaries.length === 0 ? (
            <StateBlock
              kind="empty"
              title="No workflows yet"
              description="Use @all or mention multiple agents in Chat to start a coordinated task graph."
            />
          ) : (
            <ul className="flex flex-col gap-1.5">
              {filteredSummaries.map((wf) => {
                const selected = wf.id === selectedWorkflowId;
                const liveWf = workflowsById[wf.id];
                const displayStatus = liveWf?.status ?? wf.status;
                const counts = liveWf?.task_counts ?? wf.task_counts;
                return (
                  <li key={wf.id}>
                    <button
                      type="button"
                      onClick={() => {
                        setSelectedWorkflowId(wf.id);
                        setSelectedTaskId(null);
                      }}
                      className={`relative flex w-full flex-col gap-1 rounded-[6px] border p-2.5 text-left ${
                        selected
                          ? "border-[var(--accent-ember)]/60 bg-[var(--bg-elevated)]"
                          : "border-[var(--border-subtle)] bg-[var(--bg-canvas)] hover:bg-[var(--bg-elevated)]/60"
                      }`}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <span className="truncate text-[12.5px] font-medium text-[var(--text-primary)]">
                          {wf.title}
                        </span>
                        <StatusDot tone={statusTone(displayStatus)} label={displayStatus} />
                      </div>
                      <div className="flex items-center justify-between font-mono text-[11px] text-[var(--text-muted)]">
                        <span>{wf.mode === "manager_orchestrated" ? "@all Manager" : "Direct @mentions"}</span>
                        <span>
                          {counts.completed ?? 0}/{counts.total ?? 0} tasks
                        </span>
                      </div>
                    </button>
                  </li>
                );
              })}
            </ul>
          )}
        </div>
      </div>

      <section className="min-w-0 flex-1 overflow-y-auto bg-[var(--bg-canvas)] p-5">
        {!selectedWorkflowId ? (
          <StateBlock
            kind="empty"
            title="Select a workflow"
            description="Choose a workflow on the left to inspect its task dependency graph, acceptance criteria, and agent-to-agent messages."
          />
        ) : loadingDetail && !activeDetail ? (
          <StateBlock kind="loading" title="Loading workflow details..." />
        ) : !activeDetail ? (
          <StateBlock
            kind="error"
            title="Workflow unavailable"
            description={actionError ?? "Could not load selected workflow."}
            actionLabel="Retry"
            onAction={() => void loadDetail(selectedWorkflowId)}
          />
        ) : (
          <div className="mx-auto flex max-w-4xl flex-col gap-5">
            <header className="flex flex-wrap items-start justify-between gap-3 border-b border-[var(--border-subtle)] pb-4">
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-2">
                  <h2 className="text-[18px] font-semibold text-[var(--text-primary)]">
                    {activeDetail.title}
                  </h2>
                  <StatusDot tone={statusTone(activeDetail.status)} label={activeDetail.status} />
                </div>
                <p className="mt-1 text-[13px] text-[var(--text-secondary)]">{activeDetail.goal}</p>
                <div className="mt-2 flex flex-wrap gap-3 font-mono text-[11.5px] text-[var(--text-muted)]">
                  <span>Mode: {activeDetail.mode}</span>
                  <span>
                    Step {activeDetail.current_step}/{activeDetail.max_steps}
                  </span>
                  {activeDetail.latest_checkpoint && (
                    <span>
                      Checkpoint: #{activeDetail.latest_checkpoint.step_number} (
                      {activeDetail.latest_checkpoint.node_name})
                    </span>
                  )}
                </div>
              </div>
              <div className="flex flex-wrap items-center gap-2">
                {(activeDetail.status === "planning" || activeDetail.status === "running") && (
                  <button
                    type="button"
                    onClick={() => void runWorkflowAction(() => apiClient.pauseWorkflow(activeDetail.id))}
                    className="rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-3 py-1.5 text-[12px] font-medium text-[var(--text-primary)] hover:border-[var(--accent-ember)]"
                  >
                    Pause
                  </button>
                )}
                {activeDetail.status === "paused" && (
                  <button
                    type="button"
                    onClick={() => void runWorkflowAction(() => apiClient.resumeWorkflow(activeDetail.id))}
                    className="rounded-[6px] bg-[var(--accent-ember)] px-3 py-1.5 text-[12px] font-semibold text-[#121110] hover:bg-[var(--accent-ember-hover)]"
                  >
                    Resume
                  </button>
                )}
                {["planning", "running", "paused"].includes(activeDetail.status) && (
                  <button
                    type="button"
                    onClick={() => void runWorkflowAction(() => apiClient.cancelWorkflow(activeDetail.id))}
                    className="rounded-[6px] border border-[var(--status-error)]/40 bg-[var(--status-error)]/10 px-3 py-1.5 text-[12px] font-medium text-[var(--status-error)]"
                  >
                    Cancel Workflow
                  </button>
                )}
              </div>
            </header>

            {activeDetail.error && (
              <div
                role="alert"
                className="rounded-[6px] border border-[var(--status-error)]/40 bg-[var(--status-error)]/10 px-3 py-2 text-[12px] text-[var(--status-error)]"
              >
                {activeDetail.error}
              </div>
            )}

            {actionError && (
              <div
                role="alert"
                className="rounded-[6px] border border-[var(--status-error)]/40 bg-[var(--status-error)]/10 px-3 py-2 text-[12px] text-[var(--status-error)]"
              >
                {actionError}
              </div>
            )}

            <section className="flex flex-col gap-3">
              <h3 className="text-[13px] font-semibold text-[var(--text-secondary)]">
                Task Graph ({activeDetail.tasks.length})
              </h3>
              {activeDetail.tasks.length === 0 ? (
                <div className="rounded-[8px] border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 text-[12.5px] text-[var(--text-muted)]">
                  {activeDetail.status === "planning" || activeDetail.status === "running"
                    ? "Manager is decomposing tasks..."
                    : activeDetail.status === "failed"
                      ? "Workflow failed before tasks were created."
                      : activeDetail.status === "cancelled"
                        ? "Workflow was cancelled before tasks were created."
                        : "No tasks created yet."}
                </div>
              ) : (
                <div className="flex flex-col gap-2.5">
                  {activeDetail.tasks.map((task) => {
                    const highlighted = selectedTaskId === task.id;
                    const depLabels = task.depends_on_task_ids.map((id) => taskKeyById[id] ?? id);
                    const allDepsCompleted = task.depends_on_task_ids.every(
                      (depId) =>
                        activeDetail.tasks.find((other) => other.id === depId)?.status ===
                        "completed",
                    );
                    const canCancel = ["draft", "ready", "queued", "running", "waiting_dependency"].includes(
                      task.status,
                    );
                    const canRetry =
                      (task.status === "failed" || task.status === "cancelled") &&
                      allDepsCompleted &&
                      activeDetail.status !== "running" &&
                      activeDetail.status !== "planning";
                    return (
                      <article
                        key={task.id}
                        className={`rounded-[8px] border p-4 ${
                          highlighted
                            ? "border-[var(--accent-ember)] bg-[var(--bg-elevated)]"
                            : "border-[var(--border-subtle)] bg-[var(--bg-surface)]"
                        }`}
                      >
                        <div className="flex flex-wrap items-start justify-between gap-2">
                          <div>
                            <div className="flex flex-wrap items-center gap-2">
                              <span className="rounded-[4px] border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-1.5 py-0.5 font-mono text-[11px] text-[var(--accent-ember-text)]">
                                {task.task_key}
                              </span>
                              <span className="text-[14px] font-semibold text-[var(--text-primary)]">
                                {task.title}
                              </span>
                              <StatusDot tone={statusTone(task.status)} label={task.status} />
                            </div>
                            <div className="mt-1 flex flex-wrap gap-3 text-[12px] text-[var(--text-secondary)]">
                              <span>
                                Agent: {task.assigned_agent_name ?? "Unassigned"}
                                {task.assigned_agent_role ? ` (${task.assigned_agent_role})` : ""}
                              </span>
                              {depLabels.length > 0 && (
                                <span className="font-mono text-[11.5px] text-[var(--text-muted)]">
                                  Depends on: {depLabels.join(", ")}
                                </span>
                              )}
                              {task.retry_count > 0 && (
                                <span className="font-mono text-[11.5px] text-[var(--status-warn)]">
                                  Retries: {task.retry_count}/{task.retry_limit}
                                </span>
                              )}
                            </div>
                          </div>
                          <div className="flex items-center gap-1.5">
                            {canCancel && (
                              <button
                                type="button"
                                onClick={() =>
                                  void runWorkflowAction(() =>
                                    apiClient.cancelTask(activeDetail.id, task.id),
                                  )
                                }
                                className="rounded-[4px] border border-[var(--status-error)]/40 px-2 py-1 text-[11px] text-[var(--status-error)]"
                              >
                                Cancel Task
                              </button>
                            )}
                            {canRetry && (
                              <button
                                type="button"
                                onClick={() =>
                                  void runWorkflowAction(() =>
                                    apiClient.retryTask(activeDetail.id, task.id),
                                  )
                                }
                                className="rounded-[4px] bg-[var(--accent-ember)] px-2.5 py-1 text-[11px] font-semibold text-[#121110]"
                              >
                                Retry Task
                              </button>
                            )}
                          </div>
                        </div>

                        <p className="mt-2 text-[13px] text-[var(--text-secondary)]">
                          {task.description}
                        </p>

                        {task.acceptance_criteria.length > 0 && (
                          <div className="mt-2.5">
                            <div className="text-[11.5px] font-medium text-[var(--text-muted)]">
                              Acceptance Criteria
                            </div>
                            <ul className="mt-1 list-disc pl-5 text-[12px] text-[var(--text-secondary)]">
                              {task.acceptance_criteria.map((c, idx) => (
                                <li key={idx}>{c}</li>
                              ))}
                            </ul>
                          </div>
                        )}

                        {task.output_summary && (
                          <div className="mt-3 rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-2.5 text-[12.5px] text-[var(--text-primary)]">
                            <div className="mb-1 flex items-center justify-between text-[11px] text-[var(--text-muted)]">
                              <span>Output Summary</span>
                              <span className="font-mono">unverified_text_only</span>
                            </div>
                            <p className="whitespace-pre-wrap">{task.output_summary}</p>
                          </div>
                        )}

                        {task.error && (
                          <div className="mt-2 rounded-[6px] border border-[var(--status-error)]/30 bg-[var(--status-error)]/10 px-2.5 py-1.5 text-[12px] text-[var(--status-error)]">
                            {task.error}
                          </div>
                        )}
                      </article>
                    );
                  })}
                </div>
              )}
            </section>

            <section className="flex flex-col gap-2.5">
              <h3 className="text-[13px] font-semibold text-[var(--text-secondary)]">
                Agent-to-Agent Log ({activeDetail.agent_messages.length})
              </h3>
              {activeDetail.agent_messages.length === 0 ? (
                <div className="rounded-[8px] border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 text-[12.5px] text-[var(--text-muted)]">
                  No agent messages recorded yet.
                </div>
              ) : (
                <ul className="flex flex-col gap-2">
                  {activeDetail.agent_messages.map((am) => (
                    <li
                      key={am.id}
                      className="rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-3 text-[12px]"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="font-medium text-[var(--text-primary)]">
                          {am.sender_agent_name ?? "Orchestrator"} -&gt; {am.recipient_label}
                        </span>
                        <span className="rounded-[4px] border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-1.5 py-0.5 font-mono text-[10.5px] text-[var(--accent-ember-text)]">
                          {am.message_type}
                        </span>
                      </div>
                      <pre className="mt-1.5 overflow-x-auto font-mono text-[11.5px] text-[var(--text-secondary)]">
                        {JSON.stringify(am.payload, null, 2)}
                      </pre>
                    </li>
                  ))}
                </ul>
              )}
            </section>
          </div>
        )}
      </section>
    </div>
  );
}
