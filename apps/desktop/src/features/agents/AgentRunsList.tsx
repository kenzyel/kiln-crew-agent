import { StateBlock } from "../../components/StateBlock";
import { StatusDot } from "../../components/StatusDot";
import type { AgentRun } from "../../types/api";

interface AgentRunsListProps {
  runs: AgentRun[];
  loading: boolean;
  error: string | null;
  onRetry: () => void;
}

function statusTone(status: string): "ok" | "warn" | "error" | "muted" {
  if (status === "completed") return "ok";
  if (status === "queued" || status === "working" || status === "cancelled") return "warn";
  if (status === "failed") return "error";
  return "muted";
}

export function AgentRunsList({ runs, loading, error, onRetry }: AgentRunsListProps) {
  if (loading && runs.length === 0) {
    return <StateBlock kind="loading" title="Loading run history..." />;
  }
  if (error) {
    return (
      <StateBlock
        kind="error"
        title="Could not load run history"
        description={error}
        actionLabel="Retry"
        onAction={onRetry}
      />
    );
  }
  if (runs.length === 0) {
    return (
      <StateBlock
        kind="empty"
        title="No runs recorded yet"
        description="Invoke this agent in Chat or run a Test Prompt to see real execution history and token usage."
      />
    );
  }

  return (
    <div className="flex flex-col gap-2">
      {runs.map((run) => (
        <div
          key={run.id}
          className="rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3"
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <StatusDot tone={statusTone(run.status)} label={`${run.status} (${run.run_type})`} />
            <span className="font-mono text-[11px] text-[var(--text-muted)]">
              {new Date(run.created_at).toLocaleString()}
            </span>
          </div>
          <div className="mt-1.5 flex flex-wrap gap-3 font-mono text-[11.5px] text-[var(--text-secondary)]">
            <span>Model: {run.model_name ?? "Unavailable"}</span>
            <span>In: {run.input_tokens ?? "Unavailable"}</span>
            <span>Out: {run.output_tokens ?? "Unavailable"}</span>
            <span>Latency: {run.latency_ms !== null ? `${run.latency_ms} ms` : "Unavailable"}</span>
          </div>
          {run.error && typeof run.error.message === "string" && (
            <p className="mt-1.5 text-[12px] text-[var(--status-error)]">{run.error.message}</p>
          )}
        </div>
      ))}
    </div>
  );
}
