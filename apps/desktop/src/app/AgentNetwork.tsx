import { useState } from "react";
import type { AgentMessageItem } from "../types/api";

export function AgentNetwork({ events }: { events: AgentMessageItem[] }) {
  const [selected, setSelected] = useState("");
  const labels = new Map<string, string>();
  const edges = new Map<string, { from: string; to: string; count: number }>();
  const messages = events.map((event) => {
    const from = event.sender_agent_id ?? "system";
    const to = event.recipient_agent_id ?? "recipient:" + event.recipient_label;
    labels.set(from, event.sender_agent_name ?? "Sistem");
    labels.set(to, event.recipient_label);
    const key = JSON.stringify([from, to]);
    edges.set(key, { from, to, count: (edges.get(key)?.count ?? 0) + 1 });
    return { event, from, to };
  });
  if (!events.length) return <p>Belum ada hubungan tercatat.</p>;
  const radius = Math.max(145, labels.size * 24);
  const center = radius + 80;
  const nodes = [...labels].map(([id, label], index) => {
    const angle = (index * 2 * Math.PI) / labels.size - Math.PI / 2;
    return {
      id,
      label,
      x: center + radius * Math.cos(angle),
      y: center + radius * Math.sin(angle),
    };
  });
  const byId = new Map(nodes.map((node) => [node.id, node]));
  const active = labels.has(selected) ? selected : "";
  return (
    <>
      <div
        style={{
          overflow: "auto",
          borderRadius: 14,
          border: "1px solid var(--b)",
        }}
      >
        <div
          style={{
            position: "relative",
            margin: "auto",
            width: center * 2,
            height: center * 2,
          }}
        >
          <svg aria-hidden="true" width={center * 2} height={center * 2}>
            {[...edges].map(([id, edge]) => {
              const start = byId.get(edge.from)!;
              const end = byId.get(edge.to)!;
              const focus = !active || [edge.from, edge.to].includes(active);
              return (
                <line
                  key={id}
                  x1={start.x}
                  y1={start.y}
                  x2={end.x}
                  y2={end.y}
                  stroke="var(--accent-ember)"
                  strokeWidth={Math.min(7, 1 + Math.log2(edge.count))}
                  opacity={focus ? 0.9 : 0.12}
                />
              );
            })}
          </svg>
          {nodes.map((node) => (
            <button
              key={node.id}
              type="button"
              title={node.label}
              aria-pressed={active === node.id}
              onClick={() => setSelected(active === node.id ? "" : node.id)}
              className="absolute w-32 -translate-x-1/2 -translate-y-1/2 truncate"
              style={{
                position: "absolute",
                transform: "translate(-50%,-50%)",
                maxWidth: 145,
                overflow: "hidden",
                textOverflow: "ellipsis",
                whiteSpace: "nowrap",
                top: node.y,
                left: node.x,
              }}
            >
              {node.label}
            </button>
          ))}
        </div>
      </div>
      <h2>{active ? labels.get(active) : "Semua pesan"}</h2>
      <ol>
        {messages
          .filter(({ from, to }) => !active || from === active || to === active)
          .map(({ event, from, to }) => (
            <li
              key={event.id}
              className="border-b border-[var(--border-subtle)] py-2"
            >
              <time>{new Date(event.created_at).toLocaleString()}</time> ·{" "}
              {labels.get(from)} → {labels.get(to)} · {event.message_type}
            </li>
          ))}
      </ol>
    </>
  );
}
