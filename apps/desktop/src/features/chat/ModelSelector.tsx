import { StatusDot } from "../../components/StatusDot";
import { useAppStore } from "../../stores/appStore";

export function ModelSelector() {
  const modelsState = useAppStore((s) => s.modelsState);
  const selectedModel = useAppStore((s) => s.selectedModel);
  const setSelectedModel = useAppStore((s) => s.setSelectedModel);

  const connected = modelsState?.connected ?? false;
  const models = modelsState?.models ?? [];

  return (
    <div className="flex items-center gap-2.5">
      <StatusDot
        tone={modelsState === null ? "muted" : connected ? "ok" : "error"}
        label={modelsState === null ? "Checking" : connected ? "Ollama" : "Offline"}
      />
      <label htmlFor="chat-model-select" className="sr-only">
        Local model
      </label>
      <select
        id="chat-model-select"
        aria-label="Local model"
        value={selectedModel}
        onChange={(e) => setSelectedModel(e.target.value)}
        disabled={!connected || models.length === 0}
        className="max-w-[220px] rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2.5 py-1.5 font-mono text-[12px] text-[var(--text-primary)]"
      >
        {models.length === 0 ? (
          <option value="">No local models</option>
        ) : (
          models.map((m) => (
            <option key={m.name} value={m.name}>
              {m.name}
            </option>
          ))
        )}
      </select>
    </div>
  );
}
