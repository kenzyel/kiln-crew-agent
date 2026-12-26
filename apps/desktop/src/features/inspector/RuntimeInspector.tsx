import { useCallback, useEffect, useState } from "react";
import { StatusDot } from "../../components/StatusDot";
import { apiClient } from "../../lib/apiClient";
import { useAppStore } from "../../stores/appStore";

function displayMetric(value: number | null | undefined, suffix = ""): string {
  if (value === null || value === undefined) return "Unavailable";
  return `${value}${suffix}`;
}

export function RuntimeInspector() {
  const runtimeStatus = useAppStore((s) => s.runtimeStatus);
  const setRuntimeStatus = useAppStore((s) => s.setRuntimeStatus);
  const selectedConversationId = useAppStore((s) => s.selectedConversationId);
  const usageByConversation = useAppStore((s) => s.usageByConversation);
  const workflowsById = useAppStore((s) => s.workflowsById);
  const activeWorkflowIdByConversation = useAppStore((s) => s.activeWorkflowIdByConversation);
  const upsertWorkflow = useAppStore((s) => s.upsertWorkflow);
  const setActiveView = useAppStore((s) => s.setActiveView);
  const setSelectedWorkflowId = useAppStore((s) => s.setSelectedWorkflowId);
  const setSelectedProjectId = useAppStore((s) => s.setSelectedProjectId);
  const pendingApprovals = useAppStore((s) => s.pendingApprovals);
  const setPendingApprovals = useAppStore((s) => s.setPendingApprovals);
  const bumpApprovalsVersion = useAppStore((s) => s.bumpApprovalsVersion);

  const [pollError, setPollError] = useState<string | null>(null);
  const [wfActionError, setWfActionError] = useState<string | null>(null);
  const [approvalError, setApprovalError] = useState<string | null>(null);
  const [busyApprovalId, setBusyApprovalId] = useState<string | null>(null);
  const [cloudSpendText, setCloudSpendText] = useState<string>("Unavailable");

  const fetchRuntime = useCallback(async () => {
    try {
      const status = await apiClient.getRuntimeStatus();
      setRuntimeStatus(status);
      setPollError(null);
    } catch (err) {
      setPollError(err instanceof Error ? err.message : "Backend unreachable");
    }
    if (typeof apiClient.listApprovals === "function") {
      try {
        const pending = await apiClient.listApprovals({ status: "pending" });
        setPendingApprovals(pending);
      } catch {
        // Isolated from runtime health polling
      }
    }
    if (typeof apiClient.getUsageSummary === "function") {
      try {
        const sum = await apiClient.getUsageSummary();
        const spend = `$${sum.current_month_cloud_spend_usd.toFixed(4)}`;
        const cap =
          sum.monthly_budget_usd !== null ? ` / $${sum.monthly_budget_usd.toFixed(2)}` : "";
        setCloudSpendText(`${spend}${cap}`);
      } catch {
        setCloudSpendText("Unavailable");
      }
    }
  }, [setRuntimeStatus, setPendingApprovals]);

  useEffect(() => {
    void fetchRuntime();
    const timer = window.setInterval(() => {
      void fetchRuntime();
    }, 3000);
    return () => window.clearInterval(timer);
  }, [fetchRuntime]);

  useEffect(() => {
    setWfActionError(null);
  }, [selectedConversationId]);

  const usage = selectedConversationId ? usageByConversation[selectedConversationId] : undefined;
  const activeWfId = selectedConversationId
    ? activeWorkflowIdByConversation[selectedConversationId]
    : undefined;
  const activeWf = activeWfId ? workflowsById[activeWfId] : undefined;

  const handleWfAction = async (action: "pause" | "resume" | "cancel") => {
    if (!activeWf) return;
    setWfActionError(null);
    try {
      const updated =
        action === "pause"
          ? await apiClient.pauseWorkflow(activeWf.id)
          : action === "resume"
            ? await apiClient.resumeWorkflow(activeWf.id)
            : await apiClient.cancelWorkflow(activeWf.id);
      upsertWorkflow(updated);
    } catch (err) {
      setWfActionError(err instanceof Error ? err.message : "Workflow action failed.");
    }
  };

  const handleApprovalDecision = async (approvalId: string, decision: "approve" | "reject") => {
    if (busyApprovalId) return;
    setBusyApprovalId(approvalId);
    setApprovalError(null);
    try {
      if (decision === "approve") {
        await apiClient.approveToolAction(approvalId);
      } else {
        await apiClient.rejectToolAction(approvalId);
      }
      bumpApprovalsVersion();
      const pending = await apiClient.listApprovals({ status: "pending" });
      setPendingApprovals(pending);
    } catch (err) {
      setApprovalError(err instanceof Error ? err.message : "Approval decision failed.");
    } finally {
      setBusyApprovalId(null);
    }
  };

  return (
    <div className="flex flex-col gap-5 p-4">
      <div className="flex items-center justify-between border-b border-[var(--border-subtle)] pb-2.5">
        <h2 className="text-[13px] font-semibold text-[var(--text-primary)]">Runtime Inspector</h2>
        <button
          type="button"
          onClick={() => void fetchRuntime()}
          className="rounded-[4px] border border-[var(--border-subtle)] px-2 py-0.5 text-[11px] text-[var(--text-secondary)] hover:border-[var(--accent-ember)]"
        >
          Refresh
        </button>
      </div>

      {pollError ? (
        <div role="alert" className="rounded-[6px] border border-[var(--status-error)]/40 bg-[var(--status-error)]/10 p-3 text-[12px] text-[var(--status-error)]">
          {pollError}
        </div>
      ) : (
        <>
          <section className="flex flex-col gap-2">
            <h3 className="text-[12px] font-medium text-[var(--text-secondary)]">Runtime Health</h3>
            <div className="flex flex-col gap-1.5 rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3">
              <StatusDot
                tone={runtimeStatus?.db_ok ? "ok" : "muted"}
                label={runtimeStatus ? (runtimeStatus.db_ok ? "SQLite WAL ready" : "DB error") : "Checking DB..."}
              />
              <StatusDot
                tone={
                  runtimeStatus === null
                    ? "muted"
                    : runtimeStatus.ollama.connected
                      ? "ok"
                      : "error"
                }
                label={
                  runtimeStatus === null
                    ? "Checking Ollama..."
                    : runtimeStatus.ollama.connected
                      ? "Ollama connected"
                      : "Ollama offline"
                }
              />
            </div>
          </section>

          {pendingApprovals.length > 0 && (
            <section className="flex flex-col gap-2">
              <div className="flex items-center justify-between">
                <h3 className="text-[12px] font-medium text-[var(--status-warn)]">
                  Pending Approvals ({pendingApprovals.length})
                </h3>
                <button
                  type="button"
                  onClick={() => setActiveView("workspace")}
                  className="text-[11px] text-[var(--accent-ember-text)] hover:underline"
                >
                  Open Workspace
                </button>
              </div>
              {approvalError && (
                <div role="alert" className="text-[11px] text-[var(--status-error)]">
                  {approvalError}
                </div>
              )}
              <div className="flex flex-col gap-2">
                {pendingApprovals.slice(0, 4).map((ap) => {
                  const isHighRisk = ap.risk_level === "high";
                  return (
                    <div
                      key={ap.id}
                      className="flex flex-col gap-1.5 rounded-[6px] border border-[var(--status-warn)]/40 bg-[var(--bg-canvas)] p-2.5 text-[11.5px]"
                    >
                      <div className="font-medium text-[var(--text-primary)]">{ap.summary}</div>
                      <div className="font-mono text-[10.5px] text-[var(--text-muted)]">
                        {ap.action_type} ({ap.risk_level})
                      </div>
                      {ap.preview_text && (
                        <pre className="max-h-[64px] overflow-hidden rounded-[4px] border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-1.5 font-mono text-[10.5px] text-[var(--text-secondary)]">
                          {ap.preview_text.slice(0, 180)}
                        </pre>
                      )}
                      <div className="flex flex-wrap items-center gap-1.5">
                        {isHighRisk ? (
                          <button
                            type="button"
                            onClick={() => {
                              if (ap.project_id) setSelectedProjectId(ap.project_id);
                              setActiveView("workspace");
                            }}
                            className="rounded-[4px] bg-[var(--accent-ember)] px-2 py-0.5 text-[11px] font-semibold text-[#121110]"
                          >
                            Review in Workspace
                          </button>
                        ) : (
                          <button
                            type="button"
                            disabled={busyApprovalId === ap.id}
                            onClick={() => void handleApprovalDecision(ap.id, "approve")}
                            className="rounded-[4px] bg-[var(--accent-ember)] px-2 py-0.5 text-[11px] font-semibold text-[#121110] disabled:opacity-40"
                          >
                            Approve
                          </button>
                        )}
                        <button
                          type="button"
                          disabled={busyApprovalId === ap.id}
                          onClick={() => void handleApprovalDecision(ap.id, "reject")}
                          className="rounded-[4px] border border-[var(--status-error)]/40 px-2 py-0.5 text-[11px] text-[var(--status-error)] disabled:opacity-40"
                        >
                          Reject
                        </button>
                      </div>
                    </div>
                  );
                })}
                {pendingApprovals.length > 4 && (
                  <div className="font-mono text-[11px] text-[var(--text-muted)]">
                    +{pendingApprovals.length - 4} more in Workspace
                  </div>
                )}
              </div>
            </section>
          )}

          {activeWf && (
            <section className="flex flex-col gap-2">
              <div className="flex items-center justify-between">
                <h3 className="text-[12px] font-medium text-[var(--text-secondary)]">
                  Active Workflow
                </h3>
                <button
                  type="button"
                  onClick={() => {
                    setSelectedWorkflowId(activeWf.id);
                    setActiveView("tasks");
                  }}
                  className="text-[11px] text-[var(--accent-ember-text)] hover:underline"
                >
                  Open Tasks
                </button>
              </div>
              <div className="flex flex-col gap-2 rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 text-[12px]">
                <div className="flex items-center justify-between gap-2">
                  <span className="truncate font-medium text-[var(--text-primary)]">
                    {activeWf.title}
                  </span>
                  <span className="shrink-0 rounded-[4px] border border-[var(--border-subtle)] px-1.5 py-0.5 font-mono text-[10.5px] text-[var(--accent-ember-text)]">
                    {activeWf.status}
                  </span>
                </div>
                <div className="font-mono text-[11px] text-[var(--text-muted)]">
                  {activeWf.task_counts.completed ?? 0}/{activeWf.task_counts.total ?? activeWf.tasks.length} tasks completed
                </div>
                {(activeWf.status === "planning" ||
                  activeWf.status === "running" ||
                  activeWf.status === "paused") && (
                  <div className="flex flex-wrap gap-1.5">
                    {(activeWf.status === "planning" || activeWf.status === "running") && (
                      <button
                        type="button"
                        onClick={() => void handleWfAction("pause")}
                        className="rounded-[4px] border border-[var(--border-subtle)] px-2 py-0.5 text-[11px] text-[var(--text-primary)] hover:border-[var(--accent-ember)]"
                      >
                        Pause
                      </button>
                    )}
                    {activeWf.status === "paused" && (
                      <button
                        type="button"
                        onClick={() => void handleWfAction("resume")}
                        className="rounded-[4px] bg-[var(--accent-ember)] px-2 py-0.5 text-[11px] font-semibold text-[#121110]"
                      >
                        Resume
                      </button>
                    )}
                    <button
                      type="button"
                      onClick={() => void handleWfAction("cancel")}
                      className="rounded-[4px] border border-[var(--status-error)]/40 px-2 py-0.5 text-[11px] text-[var(--status-error)]"
                    >
                      Cancel
                    </button>
                  </div>
                )}
                {activeWf.error && (
                  <div role="alert" className="text-[11px] text-[var(--status-error)]">
                    {activeWf.error}
                  </div>
                )}
                {wfActionError && (
                  <div role="alert" className="text-[11px] text-[var(--status-error)]">
                    {wfActionError}
                  </div>
                )}
                {activeWf.tasks.length > 0 && (
                  <ul className="flex flex-col gap-1 border-t border-[var(--border-subtle)] pt-2">
                    {activeWf.tasks.slice(0, 6).map((t) => (
                      <li key={t.id} className="flex items-center justify-between gap-2 text-[11.5px]">
                        <span className="truncate text-[var(--text-secondary)]">
                          <span className="font-mono text-[var(--text-muted)]">{t.task_key}</span>{" "}
                          {t.title}
                        </span>
                        <span className="shrink-0 font-mono text-[10.5px] text-[var(--text-muted)]">
                          {t.status}
                        </span>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            </section>
          )}

          <section className="flex flex-col gap-2">
            <h3 className="text-[12px] font-medium text-[var(--text-secondary)]">
              Local Inference Queue
            </h3>
            <div className="flex flex-col gap-1.5 rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 font-mono text-[12px]">
              <div className="flex justify-between">
                <span className="text-[var(--text-muted)]">Concurrency cap</span>
                <span>{runtimeStatus?.scheduler.max_local_concurrency ?? 1}</span>
              </div>
              <div className="flex justify-between">
                <span className="text-[var(--text-muted)]">Queued jobs</span>
                <span>{runtimeStatus?.scheduler.queued_jobs.length ?? 0}</span>
              </div>
              {runtimeStatus?.scheduler.active_job ? (
                <div className="mt-1 border-t border-[var(--border-subtle)] pt-2">
                  {runtimeStatus.scheduler.active_job.agent_name && (
                    <div className="text-[var(--text-primary)]">
                      Agent: {runtimeStatus.scheduler.active_job.agent_name}
                    </div>
                  )}
                  <div className="text-[var(--accent-ember-text)]">
                    Active: {runtimeStatus.scheduler.active_job.model_name}
                  </div>
                  <div className="text-[11px] text-[var(--text-muted)]">
                    Elapsed: {runtimeStatus.scheduler.active_job.elapsed_ms} ms
                  </div>
                </div>
              ) : (
                <div className="text-[var(--text-muted)]">Idle</div>
              )}
            </div>
          </section>

          <section className="flex flex-col gap-2">
            <h3 className="text-[12px] font-medium text-[var(--text-secondary)]">
              Conversation Usage
            </h3>
            <div className="flex flex-col gap-1.5 rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 font-mono text-[12px]">
              <div className="flex justify-between">
                <span className="text-[var(--text-muted)]">Requests</span>
                <span>{usage?.totals.request_count ?? 0}</span>
              </div>
              <div className="flex justify-between">
                <span className="text-[var(--text-muted)]">Input tokens</span>
                <span>{displayMetric(usage?.totals.input_tokens)}</span>
              </div>
              <div className="flex justify-between">
                <span className="text-[var(--text-muted)]">Output tokens</span>
                <span>{displayMetric(usage?.totals.output_tokens)}</span>
              </div>
              <div className="flex justify-between">
                <span className="text-[var(--text-muted)]">Total latency</span>
                <span>{displayMetric(usage?.totals.latency_ms, " ms")}</span>
              </div>
              <div className="flex justify-between border-t border-[var(--border-subtle)] pt-1.5">
                <span className="text-[var(--text-muted)]">Cloud spend</span>
                <span>{cloudSpendText}</span>
              </div>
            </div>
          </section>
        </>
      )}
    </div>
  );
}
