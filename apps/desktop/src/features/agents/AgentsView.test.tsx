import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { apiClient } from "../../lib/apiClient";
import { useAppStore } from "../../stores/appStore";
import type { Agent } from "../../types/api";
import { AgentsView } from "./AgentsView";

vi.mock("../../lib/apiClient", () => ({
  apiClient: {
    listAgents: vi.fn(),
    createAgent: vi.fn(),
    updateAgent: vi.fn(),
    duplicateAgent: vi.fn(),
    resetAgent: vi.fn(),
    deleteAgent: vi.fn(),
    listAgentRuns: vi.fn(),
    testAgentPrompt: vi.fn(),
  },
}));

const sampleBuiltin: Agent = {
  id: "builtin-manager",
  name: "manager",
  display_name: "Manager",
  category: "management_planning",
  role: "Orchestration Lead",
  description: "Coordinates tasks.",
  avatar_key: "MG",
  system_prompt: "You are the Manager.",
  prompt_version: 1,
  is_builtin: true,
  enabled: true,
  config: {
    temperature: 0.4,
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
  },
  model_preferences: [{ priority: 1, provider: "ollama", model_name: null }],
  live_status: "idle",
  total_runs: 0,
  last_run_at: null,
  created_at: "2026-12-19T00:00:00Z",
  updated_at: "2026-12-19T00:00:00Z",
};

describe("AgentsView", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    useAppStore.setState({
      agents: [],
      selectedModel: "qwen3.5:2b",
      modelsState: {
        provider: "ollama",
        connected: true,
        base_url: "http://127.0.0.1:11434",
        models: [{ name: "qwen3.5:2b", size_bytes: 1500, parameter_size: "2B", quantization_level: "Q4", modified_at: null }],
        error: null,
      },
    });
  });

  it("keeps the latest toggle when an older registry response arrives late", async () => {
    let finish!: (list: Agent[]) => void;
    const pending = new Promise<Agent[]>((resolve) => { finish = resolve; });
    useAppStore.setState({ agents: [sampleBuiltin] });
    vi.mocked(apiClient.listAgents).mockReturnValueOnce(pending);
    vi.mocked(apiClient.listAgentRuns).mockResolvedValue([]);
    vi.mocked(apiClient.updateAgent).mockResolvedValueOnce({ ...sampleBuiltin, enabled: false });
    render(<AgentsView />);
    await userEvent.click(screen.getByRole("button", { name: "Disable Manager" }));
    await screen.findByRole("button", { name: "Enable Manager" });
    await act(async () => { finish([sampleBuiltin]); await pending; });
    expect(useAppStore.getState().agents[0].enabled).toBe(false);
    expect(screen.getByRole("button", { name: "Enable Manager" })).toBeInTheDocument();
  });

  it("lists agents, toggles enable, duplicates, resets built-in, and runs test prompt", async () => {
    vi.mocked(apiClient.listAgents).mockResolvedValue([sampleBuiltin]);
    vi.mocked(apiClient.listAgentRuns).mockResolvedValue([]);
    vi.mocked(apiClient.updateAgent).mockResolvedValueOnce({ ...sampleBuiltin, enabled: false });
    vi.mocked(apiClient.duplicateAgent).mockResolvedValueOnce({
      ...sampleBuiltin,
      id: "custom-copy",
      name: "manager-copy",
      display_name: "Manager (Copy)",
      category: "custom",
      is_builtin: false,
      enabled: true,
    });
    vi.mocked(apiClient.resetAgent).mockResolvedValueOnce(sampleBuiltin);
    vi.mocked(apiClient.testAgentPrompt).mockResolvedValueOnce({
      run_id: "r-1",
      agent_id: "builtin-manager",
      status: "completed",
      content: "Manager ready.",
      model_name: "qwen3.5:2b",
      input_tokens: 14,
      output_tokens: 4,
      latency_ms: 95,
      error: null,
    });

    const user = userEvent.setup();
    render(<AgentsView />);

    expect(await screen.findByRole("heading", { name: "Agents" })).toBeInTheDocument();
    expect(await screen.findByText("Orchestration Lead")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /Disable Manager/i }));
    await waitFor(() => {
      expect(apiClient.updateAgent).toHaveBeenCalledWith("builtin-manager", { enabled: false });
    });

    await user.click(screen.getByRole("button", { name: /Duplicate/i }));
    await waitFor(() => {
      expect(apiClient.duplicateAgent).toHaveBeenCalledWith("builtin-manager");
    });

    // Switch back to built-in manager and test prompt
    await user.click(screen.getByRole("button", { name: /Manager Orchestration Lead/i }));
    await user.click(screen.getByRole("button", { name: /Reset to Default/i }));
    await waitFor(() => {
      expect(apiClient.resetAgent).toHaveBeenCalledWith("builtin-manager");
    });

    await user.click(screen.getByRole("tab", { name: /Test Prompt/i }));
    await user.type(screen.getByLabelText(/Test prompt input/i), "Status check");
    await user.click(screen.getByRole("button", { name: /Run Test/i }));
    expect(await screen.findByText("Manager ready.")).toBeInTheDocument();
  });

  it("creates a custom agent via Agent Builder modal", async () => {
    vi.mocked(apiClient.listAgents).mockResolvedValue([sampleBuiltin]);
    vi.mocked(apiClient.listAgentRuns).mockResolvedValue([]);
    vi.mocked(apiClient.createAgent).mockResolvedValueOnce({
      ...sampleBuiltin,
      id: "custom-new",
      name: "rust-helper",
      display_name: "Rust Helper",
      category: "custom",
      role: "Rust Specialist",
      is_builtin: false,
    });

    const user = userEvent.setup();
    render(<AgentsView />);

    await screen.findByRole("heading", { name: "Agents" });
    await user.click(screen.getByRole("button", { name: /New Agent/i }));
    const dialog = screen.getByRole("dialog");
    await user.type(within(dialog).getByLabelText(/Agent Slug/i), "rust-helper");
    await user.type(within(dialog).getByLabelText(/Display Name/i), "Rust Helper");
    await user.type(within(dialog).getByLabelText(/Role/i), "Rust Specialist");
    await user.type(within(dialog).getByLabelText(/System Prompt/i), "Help with Rust borrows.");
    await user.click(within(dialog).getByRole("button", { name: /Create Agent/i }));

    await waitFor(() => {
      expect(apiClient.createAgent).toHaveBeenCalled();
    });
  });
});
