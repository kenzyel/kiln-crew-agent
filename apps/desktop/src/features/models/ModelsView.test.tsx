import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { apiClient } from "../../lib/apiClient";
import { useAppStore } from "../../stores/appStore";
import { ModelsView } from "./ModelsView";

vi.mock("../../lib/apiClient", () => ({
  apiClient: {
    listModels: vi.fn(),
    patchSettings: vi.fn(),
    listCloudProviders: vi.fn().mockResolvedValue([]),
    getUsageSummary: vi.fn().mockResolvedValue({
      month_label: "2026-12",
      ai_mode: "local",
      allow_cloud_fallback: false,
      monthly_budget_usd: 10,
      current_month_cloud_spend_usd: 0.25,
      total_requests: 3,
      fallback_count: 1,
      breakdown: [],
    }),
    createCloudProvider: vi.fn(),
    testCloudProvider: vi.fn(),
  },
}));

describe("ModelsView", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    useAppStore.setState({
      modelsState: null,
      settings: {
        ollama_base_url: "http://127.0.0.1:11434",
        allow_remote_ollama: false,
        default_model: null,
        resource_mode: "conservative",
        max_local_concurrency: 1,
      },
      selectedModel: "",
    });
  });

  it("shows actionable setup guidance when Ollama is offline", async () => {
    vi.mocked(apiClient.listModels).mockResolvedValueOnce({
      provider: "ollama",
      connected: false,
      base_url: "http://127.0.0.1:11434",
      models: [],
      error: "Connection refused",
    });

    render(<ModelsView />);
    expect(await screen.findByText(/Ollama is offline/i)).toBeInTheDocument();
    expect(screen.getByText(/ollama serve/i)).toBeInTheDocument();
    expect(screen.getByText(/ollama pull qwen3.5:2b/i)).toBeInTheDocument();
  });

  it("lists installed models and sets default model", async () => {
    vi.mocked(apiClient.listModels).mockResolvedValueOnce({
      provider: "ollama",
      connected: true,
      base_url: "http://127.0.0.1:11434",
      models: [
        {
          name: "qwen3.5:2b",
          size_bytes: 1_600_000_000,
          parameter_size: "2B",
          quantization_level: "Q4_K_M",
          modified_at: "2026-12-01T10:00:00Z",
        },
      ],
      error: null,
    });
    vi.mocked(apiClient.patchSettings).mockResolvedValueOnce({
      ollama_base_url: "http://127.0.0.1:11434",
      allow_remote_ollama: false,
      default_model: "qwen3.5:2b",
      resource_mode: "conservative",
      max_local_concurrency: 1,
    });

    const user = userEvent.setup();
    render(<ModelsView />);

    expect(await screen.findByText("qwen3.5:2b")).toBeInTheDocument();
    expect(screen.getByText(/Q4_K_M/i)).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /Set as Default/i }));
    await waitFor(() => {
      expect(apiClient.patchSettings).toHaveBeenCalledWith({ default_model: "qwen3.5:2b" });
    });
  });

  it("displays monthly cloud spend/budget and adds a cloud provider", async () => {
    vi.mocked(apiClient.listModels).mockResolvedValueOnce({
      provider: "ollama",
      connected: true,
      base_url: "http://127.0.0.1:11434",
      models: [],
      error: null,
    });
    vi.mocked(apiClient.createCloudProvider).mockResolvedValueOnce({
      id: "cp-1",
      name: "openai",
      display_name: "OpenAI",
      provider_type: "openai",
      api_base: null,
      default_model: "gpt-4o-mini",
      enabled: true,
      has_api_key: true,
      key_hint: "...9999",
      created_at: "2026-12-19T00:00:00Z",
      updated_at: "2026-12-19T00:00:00Z",
    });

    const user = userEvent.setup();
    render(<ModelsView />);

    expect(await screen.findByText("$0.2500")).toBeInTheDocument();
    expect(screen.getByText("$10.00")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: /Add Cloud Provider/i }));
    await user.type(screen.getByLabelText(/Slug ID/i), "openai");
    await user.type(screen.getByLabelText(/Display Name/i), "OpenAI");
    await user.type(screen.getByLabelText(/API Key/i), "sk-test-9999");
    await user.click(screen.getByRole("button", { name: /Save Provider/i }));

    expect(await screen.findByText("OpenAI")).toBeInTheDocument();
    expect(screen.getByText(/Stored \(\.\.\.9999\)/i)).toBeInTheDocument();
  });
});
