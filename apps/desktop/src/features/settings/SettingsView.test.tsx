import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { apiClient } from "../../lib/apiClient";
import { useAppStore } from "../../stores/appStore";
import { SettingsView } from "./SettingsView";

vi.mock("../../lib/apiClient", () => ({
  apiClient: {
    getSettings: vi.fn(),
    patchSettings: vi.fn(),
    testOllamaConnection: vi.fn(),
  },
}));

describe("SettingsView", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    useAppStore.setState({ settings: null });
  });

  it("tests unsaved Ollama URL and saves settings", async () => {
    vi.mocked(apiClient.getSettings).mockResolvedValueOnce({
      ollama_base_url: "http://127.0.0.1:11434",
      allow_remote_ollama: false,
      default_model: null,
      resource_mode: "conservative",
      max_local_concurrency: 1,
    });
    vi.mocked(apiClient.testOllamaConnection).mockResolvedValueOnce({
      connected: true,
      base_url: "http://localhost:11434",
      error: null,
    });
    vi.mocked(apiClient.patchSettings).mockResolvedValueOnce({
      ollama_base_url: "http://localhost:11434",
      allow_remote_ollama: false,
      default_model: "qwen3.5:2b",
      resource_mode: "conservative",
      max_local_concurrency: 1,
    });

    const user = userEvent.setup();
    render(<SettingsView />);

    const urlInput = await screen.findByLabelText(/Ollama Base URL/i);
    await user.clear(urlInput);
    await user.type(urlInput, "http://localhost:11434");

    await user.click(screen.getByRole("button", { name: /Test Connection/i }));
    expect(await screen.findByText(/Connected to http:\/\/localhost:11434/i)).toBeInTheDocument();
    expect(apiClient.testOllamaConnection).toHaveBeenCalledWith("http://localhost:11434");

    await user.type(screen.getByLabelText(/Default Local Model/i), "qwen3.5:2b");
    await user.click(screen.getByRole("button", { name: /Save Settings/i }));

    await waitFor(() => {
      expect(apiClient.patchSettings).toHaveBeenCalled();
    });
    expect(await screen.findByText(/Settings saved/i)).toBeInTheDocument();
  });
});
