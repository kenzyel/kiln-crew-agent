import { useRef, useState, type FormEvent } from "react";
import { apiClient } from "../../lib/apiClient";
import type { Agent, AgentTestResult } from "../../types/api";

interface AgentTestPanelProps {
  agent: Agent;
  defaultModel: string;
  onRunComplete: () => void;
}

export function AgentTestPanel({ agent, defaultModel, onRunComplete }: AgentTestPanelProps) {
  const [prompt, setPrompt] = useState("");
  const [modelOverride, setModelOverride] = useState(
    agent.model_preferences.find((p) => p.priority === 1)?.model_name ?? defaultModel,
  );
  const [running, setRunning] = useState(false);
  const [result, setResult] = useState<AgentTestResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const abortRef = useRef<AbortController | null>(null);

  const handleRun = async (event: FormEvent) => {
    event.preventDefault();
    if (!prompt.trim()) return;
    setRunning(true);
    setError(null);
    setResult(null);
    const controller = new AbortController();
    abortRef.current = controller;
    try {
      const res = await apiClient.testAgentPrompt(
        agent.id,
        {
          prompt: prompt.trim(),
          model_name: modelOverride.trim() || null,
        },
        controller.signal,
      );
      setResult(res);
      onRunComplete();
    } catch (err) {
      if (controller.signal.aborted) {
        setError("Test prompt cancelled.");
      } else {
        setError(err instanceof Error ? err.message : "Test prompt failed.");
      }
      onRunComplete();
    } finally {
      abortRef.current = null;
      setRunning(false);
    }
  };

  const handleCancel = () => {
    abortRef.current?.abort();
  };

  return (
    <div className="flex flex-col gap-4">
      {!agent.enabled && (
        <div
          role="alert"
          className="rounded-[6px] border border-[var(--status-warn)]/40 bg-[var(--status-warn)]/10 p-3 text-[12.5px] text-[var(--status-warn)]"
        >
          This agent is currently disabled. Enable it before running a test prompt.
        </div>
      )}

      <form onSubmit={(e) => void handleRun(e)} className="flex flex-col gap-3">
        <div>
          <label
            htmlFor="test-model-override"
            className="mb-1 block text-[12px] font-medium text-[var(--text-secondary)]"
          >
            Model for Test (optional override)
          </label>
          <input
            id="test-model-override"
            type="text"
            value={modelOverride}
            onChange={(e) => setModelOverride(e.target.value)}
            placeholder="qwen3.5:2b"
            className="w-full rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 font-mono text-[12.5px] text-[var(--text-primary)]"
          />
        </div>

        <div>
          <label
            htmlFor="test-prompt-input"
            className="mb-1 block text-[12px] font-medium text-[var(--text-secondary)]"
          >
            Test prompt input
          </label>
          <textarea
            id="test-prompt-input"
            rows={3}
            value={prompt}
            onChange={(e) => setPrompt(e.target.value)}
            placeholder={`Send a single test message to ${agent.display_name}...`}
            className="w-full rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-[13px] text-[var(--text-primary)]"
            required
          />
        </div>

        <div className="flex justify-end gap-2">
          {running ? (
            <button
              type="button"
              onClick={handleCancel}
              className="rounded-[6px] border border-[var(--status-error)] bg-[var(--status-error)]/15 px-4 py-2 text-[13px] font-semibold text-[var(--status-error)]"
            >
              Cancel Test
            </button>
          ) : (
            <button
              type="submit"
              disabled={!agent.enabled || !prompt.trim()}
              className="rounded-[6px] bg-[var(--accent-ember)] px-4 py-2 text-[13px] font-semibold text-[#121110] hover:bg-[var(--accent-ember-hover)]"
            >
              Run Test
            </button>
          )}
        </div>
      </form>

      {error && (
        <div
          role="alert"
          className="rounded-[6px] border border-[var(--status-error)]/40 bg-[var(--status-error)]/10 p-3 text-[12.5px] text-[var(--status-error)]"
        >
          {error}
        </div>
      )}

      {result && (
        <div className="rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-4">
          <div className="mb-2 flex flex-wrap items-center justify-between gap-2 border-b border-[var(--border-subtle)] pb-2 font-mono text-[11.5px] text-[var(--text-secondary)]">
            <span>Status: {result.status}</span>
            <span>Model: {result.model_name}</span>
            <span>In: {result.input_tokens ?? "Unavailable"}</span>
            <span>Out: {result.output_tokens ?? "Unavailable"}</span>
            <span>Latency: {result.latency_ms !== null ? `${result.latency_ms} ms` : "Unavailable"}</span>
          </div>
          {result.error ? (
            <p className="text-[13px] text-[var(--status-error)]">{result.error}</p>
          ) : (
            <pre className="whitespace-pre-wrap font-sans text-[13.5px] text-[var(--text-primary)]">
              {result.content || "(Empty response)"}
            </pre>
          )}
        </div>
      )}
    </div>
  );
}
