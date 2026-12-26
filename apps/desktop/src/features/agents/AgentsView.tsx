import {pages,useRouteNumber} from "../../app/prism/Studio";
import { useCallback, useEffect, useState } from "react";
import { Modal } from "../../components/Modal";
import { StateBlock } from "../../components/StateBlock";
import { StatusDot } from "../../components/StatusDot";
import { apiClient } from "../../lib/apiClient";
import { useAppStore } from "../../stores/appStore";
import type { Agent, AgentRun } from "../../types/api";
import { AgentBuilderForm, CATEGORY_LABELS } from "./AgentBuilderForm";
import { AgentRunsList } from "./AgentRunsList";
import { AgentTestPanel } from "./AgentTestPanel";

type DetailTab = "builder" | "test" | "runs";

export function AgentsView() {
  const agents = useAppStore((s) => s.agents);
  const setAgents = useAppStore((s) => s.setAgents);
  const modelsState = useAppStore((s) => s.modelsState);
  const selectedModel = useAppStore((s) => s.selectedModel);

  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const [categoryFilter, setCategoryFilter] = useState("");
  const [enabledFilter, setEnabledFilter] = useState<"all" | "enabled" | "disabled">("all");
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [activeTab, setActiveTab] = useState<DetailTab>("builder");
  const [createOpen, setCreateOpen] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);
  const page=useRouteNumber();
  useEffect(()=>{setActiveTab(page===31?"test":page===58?"runs":"builder");setCreateOpen((page===15&&!sessionStorage.getItem("kiln.edit"))||page===53);sessionStorage.removeItem("kiln.edit")},[page]);

  const [runs, setRuns] = useState<AgentRun[]>([]);
  const [loadingRuns, setLoadingRuns] = useState(false);
  const [runsError, setRunsError] = useState<string | null>(null);

  const loadAgents = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      // Keep edits completed while the registry request was in flight.
      const snapshot = useAppStore.getState().agents;
      const list = await apiClient.listAgents();
      if (useAppStore.getState().agents !== snapshot) return;
      const safeList = Array.isArray(list) ? list : [];
      setAgents(safeList);
      const requested=sessionStorage.getItem("kiln.detail");
      setSelectedId((prev) => prev ?? safeList.find(a=>a.id===requested)?.id ?? safeList[0]?.id ?? null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load agents.");
    } finally {
      setLoading(false);
    }
  }, [setAgents]);

  const loadRuns = useCallback(async (agentId: string) => {
    setLoadingRuns(true);
    setRunsError(null);
    try {
      const list = await apiClient.listAgentRuns(agentId);
      setRuns(list);
    } catch (err) {
      setRunsError(err instanceof Error ? err.message : "Failed to load run history.");
    } finally {
      setLoadingRuns(false);
    }
  }, []);

  useEffect(() => {
    void loadAgents();
  }, [loadAgents]);

  useEffect(() => {
    if (selectedId) {
      void loadRuns(selectedId);
    }
  }, [selectedId, loadRuns]);

  const filtered = agents.filter((a) => {
    if (categoryFilter && a.category !== categoryFilter) return false;
    if (enabledFilter === "enabled" && !a.enabled) return false;
    if (enabledFilter === "disabled" && a.enabled) return false;
    if (search.trim()) {
      const q = search.trim().toLowerCase();
      return (
        a.display_name.toLowerCase().includes(q) ||
        a.name.toLowerCase().includes(q) ||
        a.role.toLowerCase().includes(q)
      );
    }
    return true;
  });

  const selectedAgent = agents.find((a) => a.id === selectedId) ?? filtered[0] ?? null;
  const availableModels = (modelsState?.models ?? []).map((m) => m.name);

  const replaceAgentInStore = (updated: Agent) => {
    setAgents(useAppStore.getState().agents.map((a) => (a.id === updated.id ? updated : a)));
  };

  const handleToggleEnabled = async (agent: Agent) => {
    setActionError(null);
    try {
      const updated = await apiClient.updateAgent(agent.id, { enabled: !agent.enabled });
      replaceAgentInStore(updated);
      if (!updated.enabled && useAppStore.getState().selectedAgentId === updated.id) {
        useAppStore.getState().setSelectedAgentId(null);
      }
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Failed to toggle agent.");
    }
  };

  const handleDuplicate = async (agent: Agent) => {
    setActionError(null);
    try {
      const copy = await apiClient.duplicateAgent(agent.id);
      setAgents([...useAppStore.getState().agents, copy]);
      setSelectedId(copy.id);
      setActiveTab("builder");
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Failed to duplicate agent.");
    }
  };

  const handleReset = async (agent: Agent) => {
    setActionError(null);
    try {
      const restored = await apiClient.resetAgent(agent.id);
      replaceAgentInStore(restored);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Failed to reset built-in agent.");
    }
  };

  const handleDelete = async (agent: Agent) => {
    setActionError(null);
    try {
      await apiClient.deleteAgent(agent.id);
      if (useAppStore.getState().selectedAgentId === agent.id) {
        useAppStore.getState().setSelectedAgentId(null);
      }
      const next = useAppStore.getState().agents.filter((a) => a.id !== agent.id);
      setAgents(next);
      setSelectedId(next[0]?.id ?? null);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Failed to delete agent.");
    }
  };

  return (
    <section className="flex h-full w-full flex-col overflow-hidden p-5">
      <header className="mb-4 flex flex-wrap items-center justify-between gap-3 border-b border-[var(--border-subtle)] pb-4">
        <div>
          <h1 className="text-[18px] font-semibold text-[var(--text-primary)]">{page?pages[page]?.title:"Agents"}</h1>
          <p className="mt-0.5 text-[13px] text-[var(--text-secondary)]">
            Kelola instruksi, izin, model, dan riwayat setiap agen.
          </p>
        </div>
        <button
          type="button"
          onClick={() => setCreateOpen(true)}
          className="min-h-[38px] rounded-[6px] bg-[var(--accent-ember)] px-4 py-1.5 text-[13px] font-semibold text-[#121110] hover:bg-[var(--accent-ember-hover)]"
        >
          New Agent
        </button>
      </header>

      {loading && agents.length === 0 ? (
        <StateBlock kind="loading" title="Loading agent registry..." />
      ) : error ? (
        <StateBlock
          kind="error"
          title="Could not load agents"
          description={error}
          actionLabel="Retry"
          onAction={() => void loadAgents()}
        />
      ) : (
        <div className="flex min-h-0 flex-1 flex-col gap-4 lg:flex-row">
          <div className="flex w-full shrink-0 flex-col gap-2.5 lg:w-[300px]">
            <div className="flex flex-col gap-2">
              <label htmlFor="agent-search" className="sr-only">
                Search agents
              </label>
              <input
                id="agent-search"
                type="search"
                value={search}
                onChange={(e) => setSearch(e.target.value)}
                placeholder="Search by name or role..."
                className="w-full rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-3 py-1.5 text-[13px] text-[var(--text-primary)]"
              />
              <div className="flex gap-2">
                <label htmlFor="agent-cat-filter" className="sr-only">
                  Filter category
                </label>
                <select
                  id="agent-cat-filter"
                  value={categoryFilter}
                  onChange={(e) => setCategoryFilter(e.target.value)}
                  className="flex-1 rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-1.5 text-[12px] text-[var(--text-secondary)]"
                >
                  <option value="">All Categories ({agents.length})</option>
                  {Object.entries(CATEGORY_LABELS).map(([val, label]) => (
                    <option key={val} value={val}>
                      {label}
                    </option>
                  ))}
                </select>
                <label htmlFor="agent-enabled-filter" className="sr-only">
                  Filter status
                </label>
                <select
                  id="agent-enabled-filter"
                  value={enabledFilter}
                  onChange={(e) =>
                    setEnabledFilter(e.target.value as "all" | "enabled" | "disabled")
                  }
                  className="rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-1.5 text-[12px] text-[var(--text-secondary)]"
                >
                  <option value="all">All</option>
                  <option value="enabled">Enabled</option>
                  <option value="disabled">Disabled</option>
                </select>
              </div>
            </div>

            <div className="flex-1 overflow-y-auto rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-1.5">
              {filtered.length === 0 ? (
                <div className="p-4 text-[12.5px] text-[var(--text-muted)]">
                  No agents match the current filter.
                </div>
              ) : (
                <ul className="flex flex-col gap-1">
                  {filtered.map((agent) => {
                    const active = selectedAgent?.id === agent.id;
                    return (
                      <li key={agent.id} className="flex items-center gap-1.5">
                        <button
                          type="button"
                          onClick={() => setSelectedId(agent.id)}
                          className={`relative flex min-h-[44px] flex-1 items-center gap-2.5 rounded-[6px] px-2.5 py-1.5 text-left ${
                            active
                              ? "bg-[var(--bg-elevated)] text-[var(--text-primary)]"
                              : "text-[var(--text-secondary)] hover:bg-[var(--bg-elevated)]/60"
                          }`}
                        >
                          {active && (
                            <span
                              aria-hidden="true"
                              className="absolute left-0 top-1.5 bottom-1.5 w-[2px] rounded-r bg-[var(--accent-ember)]"
                            />
                          )}
                          <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-[5px] border border-[var(--border-subtle)] bg-[var(--bg-canvas)] font-mono text-[11px] font-semibold text-[var(--accent-ember-text)]">
                            {agent.avatar_key}
                          </span>
                          <span className="min-w-0 flex-1">
                            <span className="block truncate text-[13px] font-medium text-[var(--text-primary)]">
                              {agent.display_name}
                            </span>
                            <span className="block truncate text-[11px] text-[var(--text-muted)]">
                              {agent.role}
                            </span>
                          </span>
                        </button>
                        <button
                          type="button"
                          aria-label={`${agent.enabled ? "Disable" : "Enable"} ${agent.display_name}`}
                          onClick={() => void handleToggleEnabled(agent)}
                          className={`rounded-[4px] border px-2 py-1 text-[11px] font-medium ${
                            agent.enabled
                              ? "border-[var(--status-ok)]/40 text-[var(--status-ok)]"
                              : "border-[var(--border-subtle)] text-[var(--text-muted)]"
                          }`}
                        >
                          {agent.enabled ? "On" : "Off"}
                        </button>
                      </li>
                    );
                  })}
                </ul>
              )}
            </div>
          </div>

          <div className="min-w-0 flex-1 overflow-y-auto rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5">
            {!selectedAgent ? (
              <StateBlock
                kind="empty"
                title="Select an agent"
                description="Pick an agent from the list to inspect or edit its configuration."
              />
            ) : (
              <div className="flex flex-col gap-4">
                <div className="flex flex-wrap items-start justify-between gap-3 border-b border-[var(--border-subtle)] pb-3">
                  <div>
                    <div className="flex flex-wrap items-center gap-2">
                      <h2 className="text-[16px] font-semibold text-[var(--text-primary)]">
                        {selectedAgent.display_name}
                      </h2>
                      <span className="rounded-[4px] border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-1.5 py-0.5 font-mono text-[11px] text-[var(--text-secondary)]">
                        {selectedAgent.is_builtin ? "Built-in" : "Custom"}
                      </span>
                      <span className="font-mono text-[11px] text-[var(--text-muted)]">
                        v{selectedAgent.prompt_version}
                      </span>
                    </div>
                    <div className="mt-1 flex items-center gap-3 text-[12px] text-[var(--text-secondary)]">
                      <span className="font-mono">@{selectedAgent.name}</span>
                      <StatusDot
                        tone={selectedAgent.enabled ? "ok" : "muted"}
                        label={selectedAgent.enabled ? selectedAgent.live_status : "disabled"}
                      />
                    </div>
                  </div>
                  <div className="flex flex-wrap gap-2">
                    <button
                      type="button"
                      onClick={() => void handleDuplicate(selectedAgent)}
                      className="rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-elevated)] px-3 py-1.5 text-[12px] text-[var(--text-primary)] hover:border-[var(--accent-ember)]"
                    >
                      Duplicate
                    </button>
                    {selectedAgent.is_builtin ? (
                      <button
                        type="button"
                        onClick={() => void handleReset(selectedAgent)}
                        className="rounded-[6px] border border-[var(--border-subtle)] px-3 py-1.5 text-[12px] text-[var(--text-secondary)] hover:border-[var(--accent-ember)] hover:text-[var(--text-primary)]"
                      >
                        Reset to Default
                      </button>
                    ) : (
                      <button
                        type="button"
                        onClick={() => void handleDelete(selectedAgent)}
                        className="rounded-[6px] border border-[var(--border-subtle)] px-3 py-1.5 text-[12px] text-[var(--status-error)] hover:border-[var(--status-error)]"
                      >
                        Delete
                      </button>
                    )}
                  </div>
                </div>

                {actionError && (
                  <p role="alert" className="text-[12.5px] text-[var(--status-error)]">
                    {actionError}
                  </p>
                )}

                <div role="tablist" className="flex gap-1 border-b border-[var(--border-subtle)]">
                  {(
                    [
                      ["builder", "Configuration"],
                      ["test", "Test Prompt"],
                      ["runs", `Run History (${selectedAgent.total_runs})`],
                    ] as const
                  ).map(([id, label]) => (
                    <button
                      key={id}
                      type="button"
                      role="tab"
                      aria-selected={activeTab === id}
                      onClick={() => setActiveTab(id)}
                      className={`border-b-2 px-3 py-2 text-[13px] font-medium ${
                        activeTab === id
                          ? "border-[var(--accent-ember)] text-[var(--text-primary)]"
                          : "border-transparent text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
                      }`}
                    >
                      {label}
                    </button>
                  ))}
                </div>

                {activeTab === "builder" && (
                  <AgentBuilderForm
                    key={selectedAgent.id}
                    mode="edit"
                    agent={selectedAgent}
                    availableModels={availableModels}
                    onSubmit={async (payload) => {
                      const updated = await apiClient.updateAgent(selectedAgent.id, payload);
                      replaceAgentInStore(updated);
                    }}
                  />
                )}

                {activeTab === "test" && (
                  <AgentTestPanel
                    key={selectedAgent.id}
                    agent={selectedAgent}
                    defaultModel={selectedModel}
                    onRunComplete={() => {
                      void loadRuns(selectedAgent.id);
                      void loadAgents();
                    }}
                  />
                )}

                {activeTab === "runs" && (
                  <AgentRunsList
                    runs={runs}
                    loading={loadingRuns}
                    error={runsError}
                    onRetry={() => void loadRuns(selectedAgent.id)}
                  />
                )}
              </div>
            )}
          </div>
        </div>
      )}

      <Modal open={createOpen} title="Create Custom Agent" onClose={() => setCreateOpen(false)}>
        <AgentBuilderForm
          mode="create"
          availableModels={availableModels}
          onCancel={() => setCreateOpen(false)}
          onSubmit={async (payload) => {
            const created = await apiClient.createAgent({
              name: payload.name!,
              display_name: payload.display_name,
              category: payload.category,
              role: payload.role,
              description: payload.description,
              avatar_key: payload.avatar_key,
              system_prompt: payload.system_prompt,
              config: payload.config,
              model_preferences: payload.model_preferences,
            });
            setAgents([...useAppStore.getState().agents, created]);
            setSelectedId(created.id);
            setCreateOpen(false);
          }}
        />
      </Modal>
    </section>
  );
}
