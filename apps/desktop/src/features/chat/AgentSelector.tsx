import { useAppStore } from "../../stores/appStore";
import type { Agent, AgentCategory } from "../../types/api";
import { CATEGORY_LABELS } from "../agents/AgentBuilderForm";

export function AgentSelector({ members }: { members?: string[] | null }) {
  const agents = useAppStore((s) => s.agents);
  const selectedAgentId = useAppStore((s) => s.selectedAgentId);
  const setSelectedAgentId = useAppStore((s) => s.setSelectedAgentId);

  const enabledAgents = agents.filter((a) => a.enabled && (!members || members.includes(a.id)));
  const grouped = new Map<AgentCategory, Agent[]>();
  for (const agent of enabledAgents) {
    const list = grouped.get(agent.category) ?? [];
    list.push(agent);
    grouped.set(agent.category, list);
  }

  return (
    <div className="flex items-center gap-2">
      <label htmlFor="chat-agent-select" className="sr-only">
        Active agent
      </label>
      <select
        id="chat-agent-select"
        aria-label="Active agent"
        value={selectedAgentId ?? ""}
        onChange={(e) => setSelectedAgentId(e.target.value || null)}
        className="max-w-[220px] rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2.5 py-1.5 text-[12px] text-[var(--text-primary)]"
      >
        {!members && <option value="">Direct Model (No Agent)</option>}
        {Array.from(grouped.entries()).map(([cat, list]) => (
          <optgroup key={cat} label={CATEGORY_LABELS[cat] ?? cat}>
            {list.map((agent) => (
              <option key={agent.id} value={agent.id}>
                {agent.display_name} ({agent.role})
              </option>
            ))}
          </optgroup>
        ))}
      </select>
    </div>
  );
}
