interface StatusDotProps {
  tone: "ok" | "warn" | "error" | "muted";
  label: string;
}

const TONE_MAP: Record<StatusDotProps["tone"], string> = {
  ok: "bg-[var(--status-ok)]",
  warn: "bg-[var(--status-warn)]",
  error: "bg-[var(--status-error)]",
  muted: "bg-[var(--text-muted)]",
};

export function StatusDot({ tone, label }: StatusDotProps) {
  return (
    <span className="inline-flex items-center gap-1.5 text-[12px] text-[var(--text-secondary)]">
      <span aria-hidden="true" className={`inline-block h-2 w-2 rounded-full ${TONE_MAP[tone]}`} />
      <span>{label}</span>
    </span>
  );
}
