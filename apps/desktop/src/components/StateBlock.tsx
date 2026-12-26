import type { ReactNode } from "react";

interface StateBlockProps {
  kind: "loading" | "empty" | "error";
  title: string;
  description?: string;
  actionLabel?: string;
  onAction?: () => void;
  extra?: ReactNode;
}

export function StateBlock({
  kind,
  title,
  description,
  actionLabel,
  onAction,
  extra,
}: StateBlockProps) {
  const borderClass =
    kind === "error"
      ? "border-[var(--status-error)]/40 bg-[var(--status-error)]/5"
      : "border-[var(--border-subtle)] bg-[var(--bg-surface)]";

  return (
    <div
      role={kind === "error" ? "alert" : "status"}
      className={`rounded-lg border p-5 text-left ${borderClass}`}
    >
      <div className="flex items-center gap-2">
        {kind === "loading" && (
          <span
            aria-hidden="true"
            className="inline-block h-2.5 w-2.5 rounded-full bg-[var(--accent-ember)] animate-pulse"
          />
        )}
        <h3 className="text-[14px] font-semibold text-[var(--text-primary)]">{title}</h3>
      </div>
      {description && (
        <p className="mt-1.5 text-[13px] text-[var(--text-secondary)]">{description}</p>
      )}
      {extra && <div className="mt-3">{extra}</div>}
      {actionLabel && onAction && (
        <button
          type="button"
          onClick={onAction}
          className="mt-3 inline-flex min-h-[36px] items-center rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-elevated)] px-3 py-1.5 text-[13px] font-medium text-[var(--text-primary)] transition-colors duration-120 hover:border-[var(--accent-ember)]"
        >
          {actionLabel}
        </button>
      )}
    </div>
  );
}
