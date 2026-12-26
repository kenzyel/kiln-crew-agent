import type { Agent } from "../../types/api";

export interface MentionOption {
  id: string;
  insertText: string;
  label: string;
  sublabel: string;
  avatar: string;
}

interface MentionPopoverProps {
  query: string;
  agents: Agent[];
  activeIndex: number;
  onSelect: (option: MentionOption) => void;
  onHoverIndex: (index: number) => void;
}

export function buildMentionOptions(query: string, agents: Agent[]): MentionOption[] {
  const q = query.trim().toLowerCase();
  const options: MentionOption[] = [];

  if (!q || "all".startsWith(q) || "team".startsWith(q) || "manager".startsWith(q)) {
    options.push({
      id: "__all__",
      insertText: "@all",
      label: "@all",
      sublabel: "Team orchestration via Manager",
      avatar: "ALL",
    });
  }

  const enabled = agents.filter((a) => a.enabled);
  for (const agent of enabled) {
    if (
      !q ||
      agent.name.toLowerCase().includes(q) ||
      agent.display_name.toLowerCase().includes(q) ||
      agent.role.toLowerCase().includes(q)
    ) {
      options.push({
        id: agent.id,
        insertText: `@${agent.name}`,
        label: `@${agent.name}`,
        sublabel: `${agent.display_name} (${agent.role})`,
        avatar: agent.avatar_key,
      });
    }
  }

  return options.slice(0, 8);
}

export function MentionPopover({
  query,
  agents,
  activeIndex,
  onSelect,
  onHoverIndex,
}: MentionPopoverProps) {
  const options = buildMentionOptions(query, agents);
  if (options.length === 0) return null;

  return (
    <div
      role="listbox"
      aria-label="Mention agent suggestions"
      className="mb-2 max-h-[220px] overflow-y-auto rounded-[8px] border border-[var(--border-subtle)] bg-[var(--bg-elevated)] p-1 shadow-lg"
    >
      {options.map((opt, idx) => {
        const selected = idx === activeIndex;
        return (
          <button
            key={opt.id}
            type="button"
            role="option"
            aria-selected={selected}
            onMouseEnter={() => onHoverIndex(idx)}
            onMouseDown={(e) => {
              e.preventDefault();
              onSelect(opt);
            }}
            className={`flex min-h-[36px] w-full items-center gap-2.5 rounded-[6px] px-2.5 py-1.5 text-left text-[12.5px] ${
              selected
                ? "bg-[var(--bg-canvas)] text-[var(--text-primary)]"
                : "text-[var(--text-secondary)] hover:bg-[var(--bg-canvas)]/70"
            }`}
          >
            <span className="flex h-5 min-w-[26px] items-center justify-center rounded-[4px] border border-[var(--accent-ember)]/40 bg-[var(--bg-surface)] px-1 font-mono text-[10px] font-semibold text-[var(--accent-ember-text)]">
              {opt.avatar}
            </span>
            <span className="font-mono text-[12px] font-medium text-[var(--text-primary)]">
              {opt.label}
            </span>
            <span className="truncate text-[11.5px] text-[var(--text-muted)]">
              {opt.sublabel}
            </span>
          </button>
        );
      })}
    </div>
  );
}
