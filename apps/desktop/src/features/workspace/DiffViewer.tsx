import { useState } from "react";

interface DiffViewerProps {
  diff: string;
  title?: string;
}

export function DiffViewer({ diff, title = "Unified Diff" }: DiffViewerProps) {
  const [copied, setCopied] = useState(false);

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(diff);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    } catch {
      setCopied(false);
    }
  };

  if (!diff.trim()) {
    return (
      <div className="rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3 text-[12px] text-[var(--text-muted)]">
        No diff changes to display.
      </div>
    );
  }

  const lines = diff.split(/\r?\n/);

  return (
    <div className="overflow-hidden rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-canvas)]">
      <div className="flex items-center justify-between border-b border-[var(--border-subtle)] bg-[var(--bg-elevated)] px-3 py-1.5">
        <span className="font-mono text-[11px] text-[var(--text-secondary)]">{title}</span>
        <button
          type="button"
          onClick={() => void handleCopy()}
          className="rounded-[4px] border border-[var(--border-subtle)] px-2 py-0.5 text-[11px] text-[var(--text-secondary)] hover:border-[var(--accent-ember)] hover:text-[var(--text-primary)]"
        >
          {copied ? "Copied" : "Copy"}
        </button>
      </div>
      <pre className="max-h-[300px] overflow-auto p-2 font-mono text-[12px] leading-relaxed">
        {lines.map((line, idx) => {
          let cls = "text-[var(--text-secondary)]";
          if (line.startsWith("+") && !line.startsWith("+++")) {
            cls = "bg-emerald-500/15 text-emerald-300";
          } else if (line.startsWith("-") && !line.startsWith("---")) {
            cls = "bg-red-500/15 text-red-300";
          } else if (line.startsWith("@@")) {
            cls = "text-[var(--accent-ember-text)]";
          }
          return (
            <div key={idx} className={`px-1.5 ${cls}`}>
              {line || " "}
            </div>
          );
        })}
      </pre>
    </div>
  );
}
