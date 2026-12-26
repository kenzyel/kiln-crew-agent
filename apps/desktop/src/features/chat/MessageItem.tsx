import { useState, type ReactNode } from "react";
import ReactMarkdown from "react-markdown";
import type { ChatMessage } from "../../types/api";

interface MessageItemProps {
  message: ChatMessage;
  isStreaming?: boolean;
  onRetry?: (assistantMessageId: string) => void;
  onOpenTask?: (workflowId: string, taskId: string | null) => void;
}

function CodeBlock({ children }: { children?: ReactNode }) {
  const [copied, setCopied] = useState(false);
  const codeText = String(children ?? "").replace(/\n$/, "");

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(codeText);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    } catch {
      setCopied(false);
    }
  };

  return (
    <div className="my-2 overflow-hidden rounded-[8px] border border-[var(--border-subtle)] bg-[var(--bg-canvas)]">
      <div className="flex items-center justify-between border-b border-[var(--border-subtle)] bg-[var(--bg-elevated)] px-3 py-1">
        <span className="font-mono text-[11px] text-[var(--text-muted)]">
          code
        </span>
        <button
          type="button"
          onClick={() => void handleCopy()}
          className="rounded-[4px] border border-[var(--border-subtle)] px-2 py-0.5 text-[11px] text-[var(--text-secondary)] hover:border-[var(--accent-ember)] hover:text-[var(--text-primary)]"
        >
          {copied ? "Copied" : "Copy"}
        </button>
      </div>
      <pre className="overflow-x-auto p-3 font-mono text-[12.5px] leading-relaxed text-[var(--text-primary)]">
        <code>{codeText}</code>
      </pre>
    </div>
  );
}

export function MessageItem({
  message,
  isStreaming = false,
  onRetry,
  onOpenTask,
}: MessageItemProps) {
  const isUser = message.sender_type === "user";
  const errorText =
    typeof message.metadata?.error === "string" ? message.metadata.error : null;
  const modelName =
    typeof message.metadata?.model_name === "string"
      ? message.metadata.model_name
      : null;
  const agentName =
    typeof message.metadata?.agent_name === "string"
      ? message.metadata.agent_name
      : null;
  const agentRole =
    typeof message.metadata?.agent_role === "string"
      ? message.metadata.agent_role
      : null;
  const agentAvatar =
    typeof message.metadata?.agent_avatar === "string"
      ? message.metadata.agent_avatar
      : null;
  const workflowId =
    typeof message.metadata?.workflow_id === "string"
      ? message.metadata.workflow_id
      : null;
  const taskId =
    typeof message.metadata?.task_id === "string"
      ? message.metadata.task_id
      : null;
  const taskKey =
    typeof message.metadata?.task_key === "string"
      ? message.metadata.task_key
      : null;
  const verificationStatus =
    typeof message.metadata?.verification_status === "string"
      ? message.metadata.verification_status
      : null;
  const providerLabel =
    typeof message.metadata?.provider === "string"
      ? message.metadata.provider
      : null;
  const fallbackUsed = message.metadata?.fallback_used === true;

  return (
    <article
      data-user={isUser}
      id={`message-${message.id}`}
      tabIndex={-1}
      className={`rounded-lg border p-4 ${
        isUser
          ? "ml-8 border-[var(--border-subtle)] bg-[var(--bg-elevated)]"
          : "mr-4 border-[var(--border-subtle)] bg-[var(--bg-surface)]"
      }`}
    >
      <span className="message-avatar" aria-hidden="true">
        {isUser ? (
          "K"
        ) : (
          <svg viewBox="0 0 12 12" width="24" height="24" fill="currentColor">
            <path d="M2 3H10V4H11V10H1V4H2Z M2 1h2v2h-2Z" />
            <path fill="#161311" d="M3 5h2v2H3zM7 5h2v2H7zM3 8h4v1h-4z" />
          </svg>
        )}
      </span>
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2 text-[12px]">
        <div className="flex flex-wrap items-center gap-2">
          {!isUser && agentAvatar && (
            <span className="flex h-5 min-w-[22px] items-center justify-center rounded-[4px] border border-[var(--accent-ember)]/40 bg-[var(--bg-canvas)] px-1 font-mono text-[10px] font-semibold text-[var(--accent-ember-text)]">
              {agentAvatar}
            </span>
          )}
          <span className="font-semibold text-[var(--text-primary)]">
            {isUser ? "Kamu" : (agentName ?? "Assistant")}
          </span>
          {message.created_at &&
            Number.isFinite(Date.parse(message.created_at)) && (
              <time dateTime={message.created_at}>
                {new Date(message.created_at).toLocaleTimeString("id-ID", {
                  hour: "2-digit",
                  minute: "2-digit",
                })}
              </time>
            )}
          {!isUser && agentRole && (
            <span className="text-[11px] text-[var(--text-secondary)]">
              {agentRole}
            </span>
          )}
          {modelName && (
            <span className="font-mono text-[11px] text-[var(--text-muted)]">
              {modelName}
            </span>
          )}
          {!isUser && providerLabel && providerLabel !== "ollama" && (
            <span className="rounded-[4px] border border-[var(--accent-ember)]/40 bg-[var(--bg-canvas)] px-1.5 py-0.5 font-mono text-[10.5px] text-[var(--accent-ember-text)]">
              {fallbackUsed
                ? `Cloud fallback (${providerLabel})`
                : `Cloud (${providerLabel})`}
            </span>
          )}
          {!isUser && workflowId && taskKey && (
            <button
              type="button"
              onClick={() => onOpenTask?.(workflowId, taskId)}
              className="rounded-[4px] border border-[var(--accent-ember)]/40 bg-[var(--bg-canvas)] px-1.5 py-0.5 font-mono text-[10.5px] text-[var(--accent-ember-text)] hover:border-[var(--accent-ember)]"
            >
              {taskKey === "report" ? "Final Report" : `Task ${taskKey}`}
            </button>
          )}
          {!isUser && verificationStatus === "unverified_text_only" && (
            <span className="rounded-[4px] border border-[var(--border-subtle)] px-1.5 py-0.5 text-[10.5px] text-[var(--text-muted)]">
              Text output
            </span>
          )}
          {isStreaming && (
            <span className="inline-flex items-center gap-1 text-[11px] text-[var(--accent-ember-text)]">
              <span className="h-1.5 w-1.5 rounded-full bg-[var(--accent-ember)] animate-pulse" />
              Streaming
            </span>
          )}
          {message.status === "cancelled" && (
            <span className="rounded-[4px] border border-[var(--status-warn)]/40 px-1.5 py-0.5 text-[11px] text-[var(--status-warn)]">
              Stopped
            </span>
          )}
          {message.status === "failed" && (
            <span className="rounded-[4px] border border-[var(--status-error)]/40 px-1.5 py-0.5 text-[11px] text-[var(--status-error)]">
              Failed
            </span>
          )}
        </div>
      </div>

      {message.content ? (
        <div className="prose prose-invert max-w-none text-[14px] leading-relaxed text-[var(--text-primary)]">
          <ReactMarkdown
            components={{
              pre: ({ children }) => <>{children}</>,
              code: ({ className, children }) => {
                const isBlock =
                  Boolean(className) || String(children).includes("\n");
                if (isBlock) {
                  return <CodeBlock>{children}</CodeBlock>;
                }
                return (
                  <code className="rounded-[4px] bg-[var(--bg-canvas)] px-1.5 py-0.5 font-mono text-[12.5px] text-[var(--accent-ember-text)]">
                    {children}
                  </code>
                );
              },
            }}
          >
            {message.content}
          </ReactMarkdown>
        </div>
      ) : isStreaming ? (
        <p className="text-[13px] text-[var(--text-muted)]">
          Waiting for first token...
        </p>
      ) : null}

      {message.status === "failed" && (
        <div className="mt-3 flex flex-wrap items-center justify-between gap-2 rounded-[6px] border border-[var(--status-error)]/30 bg-[var(--status-error)]/10 px-3 py-2">
          <span className="text-[12px] text-[var(--status-error)]">
            {errorText || "Generation failed."}
          </span>
          {onRetry && (
            <button
              type="button"
              onClick={() => onRetry(message.id)}
              className="rounded-[6px] border border-[var(--status-error)]/50 bg-[var(--bg-surface)] px-2.5 py-1 text-[12px] font-medium text-[var(--text-primary)] hover:border-[var(--accent-ember)]"
            >
              Retry
            </button>
          )}
        </div>
      )}
    </article>
  );
}
