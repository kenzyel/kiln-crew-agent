import { useCallback, useEffect, useState, type FormEvent } from "react";
import { StateBlock } from "../../components/StateBlock";
import { apiClient } from "../../lib/apiClient";
import { useAppStore } from "../../stores/appStore";
import type { AppSettings } from "../../types/api";

export function SettingsView() {
  const currentMode = useAppStore((s)=>s.settings?.ai_mode);
  const setSettings = useAppStore((s) => s.setSettings);

  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);

  const [ollamaUrl, setOllamaUrl] = useState("http://127.0.0.1:11434");
  const [allowRemote, setAllowRemote] = useState(false);
  const [defaultModel, setDefaultModel] = useState("");
  const [resourceMode, setResourceMode] = useState<AppSettings["resource_mode"]>("conservative");
  const [maxConcurrency, setMaxConcurrency] = useState(1);
  const [aiMode, setAiMode] = useState<"local" | "hybrid" | "cloud">("local");
  const [allowCloudFallback, setAllowCloudFallback] = useState(false);
  const [monthlyBudget, setMonthlyBudget] = useState("");
  const [cloudMaxConcurrency, setCloudMaxConcurrency] = useState(3);

  const [testing, setTesting] = useState(false);
  const [testFeedback, setTestFeedback] = useState<{ ok: boolean; text: string } | null>(null);
  const [saving, setSaving] = useState(false);
  const [saveFeedback, setSaveFeedback] = useState<{ ok: boolean; text: string } | null>(null);

  useEffect(()=>{if(currentMode)setAiMode(currentMode);},[currentMode]);
  const loadSettings = useCallback(async () => {
    setLoading(true);
    setLoadError(null);
    try {
      const data = await apiClient.getSettings();
      setSettings(data);
      setOllamaUrl(data.ollama_base_url);
      setAllowRemote(data.allow_remote_ollama);
      setDefaultModel(data.default_model ?? "");
      setResourceMode(data.resource_mode);
      setMaxConcurrency(data.max_local_concurrency);
      setAiMode(data.ai_mode ?? "local");
      setAllowCloudFallback(Boolean(data.allow_cloud_fallback));
      setMonthlyBudget(
        data.monthly_budget_usd !== null && data.monthly_budget_usd !== undefined
          ? String(data.monthly_budget_usd)
          : "",
      );
      setCloudMaxConcurrency(data.cloud_max_concurrency ?? 3);
    } catch (err) {
      setLoadError(err instanceof Error ? err.message : "Failed to load settings.");
    } finally {
      setLoading(false);
    }
  }, [setSettings]);

  useEffect(() => {
    void loadSettings();
  }, [loadSettings]);

  const handleTestConnection = async () => {
    setTesting(true);
    setTestFeedback(null);
    try {
      const res = await apiClient.testOllamaConnection(ollamaUrl.trim());
      if (res.connected) {
        setTestFeedback({ ok: true, text: `Connected to ${res.base_url}` });
      } else {
        setTestFeedback({ ok: false, text: res.error || `Could not connect to ${res.base_url}` });
      }
    } catch (err) {
      setTestFeedback({
        ok: false,
        text: err instanceof Error ? err.message : "Connection test failed.",
      });
    } finally {
      setTesting(false);
    }
  };

  const handleSave = async (event: FormEvent) => {
    event.preventDefault();
    setSaving(true);
    setSaveFeedback(null);
    const parsedBudget = monthlyBudget.trim() ? Number(monthlyBudget.trim()) : null;
    if (
      parsedBudget !== null &&
      (!Number.isFinite(parsedBudget) || parsedBudget < 0)
    ) {
      setSaving(false);
      setSaveFeedback({
        ok: false,
        text: "Monthly cloud budget must be a valid non-negative number.",
      });
      return;
    }
    try {
      const updated = await apiClient.patchSettings({
        ollama_base_url: ollamaUrl.trim(),
        allow_remote_ollama: allowRemote,
        default_model: defaultModel.trim() || null,
        resource_mode: resourceMode,
        max_local_concurrency: maxConcurrency,
        ai_mode: aiMode,
        allow_cloud_fallback: allowCloudFallback,
        monthly_budget_usd: parsedBudget,
        cloud_max_concurrency: cloudMaxConcurrency,
      });
      setSettings(updated);
      setSaveFeedback({ ok: true, text: "Settings saved." });
    } catch (err) {
      setSaveFeedback({
        ok: false,
        text: err instanceof Error ? err.message : "Failed to save settings.",
      });
    } finally {
      setSaving(false);
    }
  };

  return (
    <section className="mx-auto flex h-full w-full max-w-2xl flex-col gap-5 p-6">
      <header className="border-b border-[var(--border-subtle)] pb-4">
        <h1 className="text-[18px] font-semibold text-[var(--text-primary)]">Runtime & Cloud</h1>
        <p className="mt-0.5 text-[13px] text-[var(--text-secondary)]">
          Atur koneksi Ollama, sumber daya perangkat, dan batas biaya cloud.
        </p>
      </header>

      {loading ? (
        <StateBlock kind="loading" title="Loading settings..." />
      ) : loadError ? (
        <StateBlock
          kind="error"
          title="Could not load settings"
          description={loadError}
          actionLabel="Retry"
          onAction={() => void loadSettings()}
        />
      ) : (
        <form
          onSubmit={(e) => void handleSave(e)}
          className="flex flex-col gap-4 rounded-lg border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-5"
        >
          <div>
            <label
              htmlFor="ollama-url"
              className="mb-1 block text-[12px] font-medium text-[var(--text-secondary)]"
            >
              Ollama Base URL
            </label>
            <div className="flex flex-wrap gap-2">
              <input
                id="ollama-url"
                type="url"
                value={ollamaUrl}
                onChange={(e) => setOllamaUrl(e.target.value)}
                className="min-w-0 w-full flex-1 rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 font-mono text-[13px] text-[var(--text-primary)]"
                required
              />
              <button
                type="button"
                disabled={testing}
                onClick={() => void handleTestConnection()}
                className="rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-elevated)] px-3.5 py-2 text-[13px] font-medium text-[var(--text-primary)] hover:border-[var(--accent-ember)]"
              >
                {testing ? "Testing..." : "Test Connection"}
              </button>
            </div>
            {testFeedback && (
              <p
                role="status"
                className={`mt-1.5 text-[12px] ${
                  testFeedback.ok ? "text-[var(--status-ok)]" : "text-[var(--status-error)]"
                }`}
              >
                {testFeedback.text}
              </p>
            )}
          </div>

          <div className="flex items-start gap-2.5">
            <input
              id="allow-remote"
              type="checkbox"
              checked={allowRemote}
              onChange={(e) => setAllowRemote(e.target.checked)}
              className="mt-1 h-4 w-4 accent-[var(--accent-ember)]"
            />
            <label htmlFor="allow-remote" className="text-[13px] text-[var(--text-secondary)]">
              Allow non-loopback Ollama hosts (disabled by default for local privacy).
            </label>
          </div>

          <div>
            <label
              htmlFor="default-model"
              className="mb-1 block text-[12px] font-medium text-[var(--text-secondary)]"
            >
              Default Local Model
            </label>
            <input
              id="default-model"
              type="text"
              value={defaultModel}
              onChange={(e) => setDefaultModel(e.target.value)}
              placeholder="qwen3.5:2b"
              className="w-full rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 font-mono text-[13px] text-[var(--text-primary)]"
            />
          </div>

          <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
            <div>
              <label
                htmlFor="resource-mode"
                className="mb-1 block text-[12px] font-medium text-[var(--text-secondary)]"
              >
                Resource Mode
              </label>
              <select
                id="resource-mode"
                value={resourceMode}
                onChange={(e) =>
                  setResourceMode(e.target.value as AppSettings["resource_mode"])
                }
                className="w-full rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-[13px] text-[var(--text-primary)]"
              >
                <option value="conservative">Conservative (4 GB VRAM baseline)</option>
                <option value="balanced">Balanced</option>
                <option value="performance">Performance</option>
              </select>
            </div>

            <div>
              <label
                htmlFor="max-concurrency"
                className="mb-1 block text-[12px] font-medium text-[var(--text-secondary)]"
              >
                Max Local Concurrency
              </label>
              <input
                id="max-concurrency"
                type="number"
                min={1}
                max={4}
                value={maxConcurrency}
                onChange={(e) => setMaxConcurrency(Math.max(1, Number(e.target.value) || 1))}
                className="w-full rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 font-mono text-[13px] text-[var(--text-primary)]"
              />
              {maxConcurrency > 1 && (
                <p className="mt-1 text-[12px] text-[var(--status-warn)]">
                  Warning: Running more than 1 local inference at once can exceed 4 GB VRAM.
                </p>
              )}
            </div>
          </div>

          <div className="border-t border-[var(--border-subtle)] pt-4">
            <h2 className="mb-3 text-[13px] font-semibold text-[var(--text-primary)]">
              Hybrid AI Routing Policy
            </h2>
            <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
              <div>
                <label
                  htmlFor="ai-mode"
                  className="mb-1 block text-[12px] font-medium text-[var(--text-secondary)]"
                >
                  AI Mode
                </label>
                <select
                  id="ai-mode"
                  value={aiMode}
                  onChange={(e) => setAiMode(e.target.value as "local" | "hybrid" | "cloud")}
                  className="w-full rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-[13px] text-[var(--text-primary)]"
                >
                  <option value="local">Local only (Ollama)</option>
                  <option value="hybrid">Hybrid (Local first + optional cloud)</option>
                  <option value="cloud">Cloud (LiteLLM providers)</option>
                </select>
              </div>
              <div>
                <label
                  htmlFor="monthly-budget"
                  className="mb-1 block text-[12px] font-medium text-[var(--text-secondary)]"
                >
                  Monthly Cloud Budget (USD)
                </label>
                <input
                  id="monthly-budget"
                  type="number"
                  min={0}
                  step="0.01"
                  value={monthlyBudget}
                  onChange={(e) => setMonthlyBudget(e.target.value)}
                  placeholder="Unlimited"
                  className="w-full rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 font-mono text-[13px] text-[var(--text-primary)]"
                />
              </div>
            </div>
            <div className="mt-3 flex items-start gap-2.5">
              <input
                id="allow-cloud-fallback"
                type="checkbox"
                checked={allowCloudFallback}
                onChange={(e) => setAllowCloudFallback(e.target.checked)}
                className="mt-1 h-4 w-4 accent-[var(--accent-ember)]"
              />
              <label
                htmlFor="allow-cloud-fallback"
                className="text-[13px] text-[var(--text-secondary)]"
              >
                Allow automatic cloud fallback in Hybrid mode when local Ollama fails (blocked on Local-Only projects).
              </label>
            </div>
            <div className="mt-3 max-w-[220px]">
              <label
                htmlFor="cloud-concurrency"
                className="mb-1 block text-[12px] font-medium text-[var(--text-secondary)]"
              >
                Cloud Max Concurrency
              </label>
              <input
                id="cloud-concurrency"
                type="number"
                min={1}
                max={16}
                value={cloudMaxConcurrency}
                onChange={(e) => setCloudMaxConcurrency(Math.max(1, Number(e.target.value) || 1))}
                className="w-full rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 font-mono text-[13px] text-[var(--text-primary)]"
              />
            </div>
          </div>

          {saveFeedback && (
            <p
              role="status"
              className={`text-[13px] ${
                saveFeedback.ok ? "text-[var(--status-ok)]" : "text-[var(--status-error)]"
              }`}
            >
              {saveFeedback.text}
            </p>
          )}

          <div className="flex justify-end border-t border-[var(--border-subtle)] pt-3">
            <button
              type="submit"
              disabled={saving}
              className="min-h-[38px] rounded-[6px] bg-[var(--accent-ember)] px-4 py-2 text-[13px] font-semibold text-[#121110] hover:bg-[var(--accent-ember-hover)]"
            >
              {saving ? "Saving..." : "Save Settings"}
            </button>
          </div>
        </form>
      )}
    </section>
  );
}
