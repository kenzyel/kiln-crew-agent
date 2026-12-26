import { useEffect, useId, useState, type FormEvent } from "react";
import type { Agent, AgentCategory, AgentConfig, AgentModelPref } from "../../types/api";

export const CATEGORY_LABELS: Record<AgentCategory, string> = {
  management_planning: "Management & Planning",
  development: "Development",
  quality_assurance: "Quality Assurance",
  security: "Security",
  design_creative: "Design & Creative",
  research_documentation: "Research & Docs",
  custom: "Custom",
};

interface AgentBuilderFormProps {
  mode: "create" | "edit";
  agent?: Agent;
  availableModels: string[];
  onSubmit: (payload: {
    name?: string;
    display_name: string;
    category: AgentCategory;
    role: string;
    description: string | null;
    avatar_key: string;
    system_prompt: string;
    config: AgentConfig;
    model_preferences: AgentModelPref[];
  }) => Promise<void>;
  onCancel?: () => void;
}

const DEFAULT_CONFIG: AgentConfig = {
  temperature: 0.3,
  context_policy: { max_history_messages: 20, max_context_tokens: 4096 },
  memory_policy: { enabled: false, scope: "conversation" },
  tool_permissions: {
    read_files: true,
    write_files: false,
    run_terminal: false,
    git_read: true,
    git_write: false,
    run_tests: false,
  },
  workspace_permissions: { scope: "selected_project_only" },
  resource_class: "standard",
};

export function AgentBuilderForm({
  mode,
  agent,
  availableModels,
  onSubmit,
  onCancel,
}: AgentBuilderFormProps) {
  const idPrefix = useId();
  const fieldId = (name: string) => `${idPrefix}-${name}`;
  const [slug, setSlug] = useState(agent?.name ?? "");
  const [displayName, setDisplayName] = useState(agent?.display_name ?? "");
  const [category, setCategory] = useState<AgentCategory>(agent?.category ?? "custom");
  const [role, setRole] = useState(agent?.role ?? "");
  const [avatarKey, setAvatarKey] = useState(agent?.avatar_key ?? "AG");
  const [description, setDescription] = useState(agent?.description ?? "");
  const [systemPrompt, setSystemPrompt] = useState(agent?.system_prompt ?? "");
  const [primaryModel, setPrimaryModel] = useState(
    agent?.model_preferences.find((p) => p.priority === 1)?.model_name ?? "",
  );
  const [fallbackModel, setFallbackModel] = useState(
    agent?.model_preferences.find((p) => p.priority === 2)?.model_name ?? "",
  );
  const [config, setConfig] = useState<AgentConfig>(agent?.config ?? DEFAULT_CONFIG);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [savedNotice, setSavedNotice] = useState<string | null>(null);

  useEffect(() => {
    if (mode === "edit" && agent) {
      setSlug(agent.name);
      setDisplayName(agent.display_name);
      setCategory(agent.category);
      setRole(agent.role);
      setAvatarKey(agent.avatar_key);
      setDescription(agent.description ?? "");
      setSystemPrompt(agent.system_prompt);
      setPrimaryModel(agent.model_preferences.find((p) => p.priority === 1)?.model_name ?? "");
      setFallbackModel(agent.model_preferences.find((p) => p.priority === 2)?.model_name ?? "");
      setConfig(agent.config);
      setError(null);
      setSavedNotice(null);
    }
  }, [mode, agent]);

  const handleSubmit = async (event: FormEvent) => {
    event.preventDefault();
    if (!displayName.trim() || !role.trim() || !systemPrompt.trim()) {
      setError("Display name, role, and system prompt are required.");
      return;
    }
    if (mode === "create" && !slug.trim()) {
      setError("Agent slug is required (lowercase letters, digits, hyphens).");
      return;
    }
    setSaving(true);
    setError(null);
    setSavedNotice(null);
    try {
      const prefs: AgentModelPref[] = [
        { priority: 1, provider: "ollama", model_name: primaryModel.trim() || null },
      ];
      if (fallbackModel.trim()) {
        prefs.push({ priority: 2, provider: "ollama", model_name: fallbackModel.trim() });
      }
      await onSubmit({
        ...(mode === "create" ? { name: slug.trim().toLowerCase() } : {}),
        display_name: displayName.trim(),
        category,
        role: role.trim(),
        description: description.trim() || null,
        avatar_key: avatarKey.trim().toUpperCase().slice(0, 4) || "AG",
        system_prompt: systemPrompt.trim(),
        config,
        model_preferences: prefs,
      });
      if (mode === "edit") {
        setSavedNotice("Agent configuration saved.");
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to save agent.");
    } finally {
      setSaving(false);
    }
  };

  const toggleTool = (key: keyof AgentConfig["tool_permissions"]) => {
    setConfig((prev) => ({
      ...prev,
      tool_permissions: {
        ...prev.tool_permissions,
        [key]: !prev.tool_permissions[key],
      },
    }));
  };

  return (
    <form onSubmit={(e) => void handleSubmit(e)} className="flex flex-col gap-4">
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        {mode === "create" && (
          <div>
            <label
              htmlFor={fieldId("slug")}
              className="mb-1 block text-[12px] font-medium text-[var(--text-secondary)]"
            >
              Agent Slug
            </label>
            <input
              id={fieldId("slug")}
              type="text"
              value={slug}
              onChange={(e) => setSlug(e.target.value)}
              placeholder="rust-helper"
              className="w-full rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 font-mono text-[13px] text-[var(--text-primary)]"
              required
            />
          </div>
        )}
        <div>
          <label
            htmlFor={fieldId("display-name")}
            className="mb-1 block text-[12px] font-medium text-[var(--text-secondary)]"
          >
            Display Name
          </label>
          <input
            id={fieldId("display-name")}
            type="text"
            value={displayName}
            onChange={(e) => setDisplayName(e.target.value)}
            placeholder="Rust Helper"
            className="w-full rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-[13px] text-[var(--text-primary)]"
            required
          />
        </div>
        <div>
          <label
            htmlFor={fieldId("role")}
            className="mb-1 block text-[12px] font-medium text-[var(--text-secondary)]"
          >
            Role
          </label>
          <input
            id={fieldId("role")}
            type="text"
            value={role}
            onChange={(e) => setRole(e.target.value)}
            placeholder="Rust Specialist"
            className="w-full rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-[13px] text-[var(--text-primary)]"
            required
          />
        </div>
        <div>
          <label
            htmlFor={fieldId("category")}
            className="mb-1 block text-[12px] font-medium text-[var(--text-secondary)]"
          >
            Category
          </label>
          <select
            id={fieldId("category")}
            value={category}
            onChange={(e) => setCategory(e.target.value as AgentCategory)}
            className="w-full rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-[13px] text-[var(--text-primary)]"
          >
            {Object.entries(CATEGORY_LABELS).map(([val, label]) => (
              <option key={val} value={val}>
                {label}
              </option>
            ))}
          </select>
        </div>
        <div>
          <label
            htmlFor={fieldId("avatar")}
            className="mb-1 block text-[12px] font-medium text-[var(--text-secondary)]"
          >
            Badge Initials (max 4)
          </label>
          <details>
            <summary>Katalog avatar</summary>
            <div className="my-2 flex flex-wrap gap-2">
              {["AI","UX","QA","DB","OPS","API","ML","DEV","DOC","SEC","UI","PM"].map((key) =>
                <button key={key} type="button" aria-pressed={avatarKey === key}
                  className="rounded-xl border bg-[var(--bg-elevated)] p-2"
                  onClick={() => setAvatarKey(key)}>{key}</button>)}
            </div>
          </details>
          <input
            id={fieldId("avatar")}
            type="text"
            maxLength={4}
            value={avatarKey}
            onChange={(e) => setAvatarKey(e.target.value.toUpperCase())}
            className="w-full rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 font-mono text-[13px] text-[var(--text-primary)]"
          />
        </div>
      </div>

      <div>
        <label
          htmlFor={fieldId("description")}
          className="mb-1 block text-[12px] font-medium text-[var(--text-secondary)]"
        >
          Description
        </label>
        <input
          id={fieldId("description")}
          type="text"
          value={description}
          onChange={(e) => setDescription(e.target.value)}
          placeholder="Concise summary of what this agent handles."
          className="w-full rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-[13px] text-[var(--text-primary)]"
        />
      </div>

      <div>
        <label
          htmlFor={fieldId("system-prompt")}
          className="mb-1 block text-[12px] font-medium text-[var(--text-secondary)]"
        >
          System Prompt
        </label>
        <textarea
          id={fieldId("system-prompt")}
          rows={5}
          value={systemPrompt}
          onChange={(e) => setSystemPrompt(e.target.value)}
          placeholder="Define the agent role, constraints, and output expectations."
          className="w-full rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 font-mono text-[12.5px] text-[var(--text-primary)]"
          required
        />
      </div>

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <div>
          <label
            htmlFor={fieldId("primary-model")}
            className="mb-1 block text-[12px] font-medium text-[var(--text-secondary)]"
          >
            Primary Model Preference
          </label>
          <input
            id={fieldId("primary-model")}
            list={fieldId("models-list")}
            type="text"
            value={primaryModel}
            onChange={(e) => setPrimaryModel(e.target.value)}
            placeholder="Inherit app default"
            className="w-full rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 font-mono text-[12.5px] text-[var(--text-primary)]"
          />
        </div>
        <div>
          <label
            htmlFor={fieldId("fallback-model")}
            className="mb-1 block text-[12px] font-medium text-[var(--text-secondary)]"
          >
            Fallback Model (optional)
          </label>
          <input
            id={fieldId("fallback-model")}
            list={fieldId("models-list")}
            type="text"
            value={fallbackModel}
            onChange={(e) => setFallbackModel(e.target.value)}
            placeholder="None"
            className="w-full rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 font-mono text-[12.5px] text-[var(--text-primary)]"
          />
        </div>
        <datalist id={fieldId("models-list")}>
          {availableModels.map((m) => (
            <option key={m} value={m} />
          ))}
        </datalist>
      </div>

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
        <div>
          <label
            htmlFor={fieldId("temp")}
            className="mb-1 block text-[12px] font-medium text-[var(--text-secondary)]"
          >
            Temperature (0 to 2)
          </label>
          <input
            id={fieldId("temp")}
            type="number"
            step="0.1"
            min={0}
            max={2}
            value={config.temperature}
            onChange={(e) =>
              setConfig((c) => ({ ...c, temperature: Number(e.target.value) || 0 }))
            }
            className="w-full rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 font-mono text-[13px] text-[var(--text-primary)]"
          />
        </div>
        <div>
          <label
            htmlFor={fieldId("max-ctx")}
            className="mb-1 block text-[12px] font-medium text-[var(--text-secondary)]"
          >
            Context Tokens (num_ctx)
          </label>
          <input
            id={fieldId("max-ctx")}
            type="number"
            step="512"
            min={512}
            max={32768}
            value={config.context_policy.max_context_tokens}
            onChange={(e) =>
              setConfig((c) => ({
                ...c,
                context_policy: {
                  ...c.context_policy,
                  max_context_tokens: Number(e.target.value) || 4096,
                },
              }))
            }
            className="w-full rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 font-mono text-[13px] text-[var(--text-primary)]"
          />
        </div>
        <div>
          <label
            htmlFor={fieldId("max-hist")}
            className="mb-1 block text-[12px] font-medium text-[var(--text-secondary)]"
          >
            Max History Turns
          </label>
          <input
            id={fieldId("max-hist")}
            type="number"
            min={1}
            max={40}
            value={config.context_policy.max_history_messages}
            onChange={(e) =>
              setConfig((c) => ({
                ...c,
                context_policy: {
                  ...c.context_policy,
                  max_history_messages: Number(e.target.value) || 20,
                },
              }))
            }
            className="w-full rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 font-mono text-[13px] text-[var(--text-primary)]"
          />
        </div>
      </div>

      <fieldset className="rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-canvas)] p-3">
        <legend className="px-1 text-[12px] font-medium text-[var(--text-secondary)]">
          Declared Tool Permissions (scoped to selected project; active execution in Phase 5)
        </legend>
        <div className="mt-1 grid grid-cols-2 gap-2 sm:grid-cols-3">
          {(
            [
              ["read_files", "Read Files"],
              ["write_files", "Write Files"],
              ["run_terminal", "Run Terminal"],
              ["git_read", "Git Read"],
              ["git_write", "Git Write"],
              ["run_tests", "Run Tests"],
            ] as const
          ).map(([key, label]) => (
            <label key={key} className="flex items-center gap-2 text-[12.5px] text-[var(--text-secondary)]">
              <input
                type="checkbox"
                checked={config.tool_permissions[key]}
                onChange={() => toggleTool(key)}
                className="h-3.5 w-3.5 accent-[var(--accent-ember)]"
              />
              <span>{label}</span>
            </label>
          ))}
        </div>
      </fieldset>

      {error && (
        <p role="alert" className="text-[12px] text-[var(--status-error)]">
          {error}
        </p>
      )}
      {savedNotice && (
        <p role="status" className="text-[12px] text-[var(--status-ok)]">
          {savedNotice}
        </p>
      )}

      <div className="flex justify-end gap-2 border-t border-[var(--border-subtle)] pt-3">
        {onCancel && (
          <button
            type="button"
            onClick={onCancel}
            className="rounded-[6px] border border-[var(--border-subtle)] px-3.5 py-2 text-[13px] text-[var(--text-secondary)]"
          >
            Cancel
          </button>
        )}
        <button
          type="submit"
          disabled={saving}
          className="min-h-[38px] rounded-[6px] bg-[var(--accent-ember)] px-4 py-2 text-[13px] font-semibold text-[#121110] hover:bg-[var(--accent-ember-hover)]"
        >
          {saving ? "Saving..." : mode === "create" ? "Create Agent" : "Save Changes"}
        </button>
      </div>
    </form>
  );
}
