import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { apiClient } from "../../lib/apiClient";
import { streamChatSSE } from "../../lib/sseClient";
import { useAppStore } from "../../stores/appStore";
import { ChatView } from "./ChatView";

vi.mock("../../lib/apiClient", () => ({
  apiClient: {
    listConversations: vi.fn(),
    createConversation: vi.fn(),
    deleteConversation: vi.fn(),
    listMessages: vi.fn(),
    getConversationUsage: vi.fn(),
    cancelChatJob: vi.fn(),
    listModels: vi.fn(),
    listCloudProviders: vi.fn(),
  },
}));

vi.mock("../../lib/sseClient", () => ({
  streamChatSSE: vi.fn(),
}));

describe("ChatView", () => {
  beforeEach(() => {
    vi.clearAllMocks();
    useAppStore.setState({
      settings: null,
      projects: [],
      selectedProjectId: null,
      conversations: [
        {
          id: "conv-1",
          project_id: null,
          title: "First Chat",
          conversation_type: "direct",
          default_model_provider: "ollama",
          default_model_name: "qwen3.5:2b",
          created_at: "2026-12-19T00:00:00Z",
          updated_at: "2026-12-19T00:00:00Z",
        },
        {
          id: "conv-2",
          project_id: null,
          title: "Second Chat",
          conversation_type: "direct",
          default_model_provider: "ollama",
          default_model_name: "qwen3.5:2b",
          created_at: "2026-12-19T00:01:00Z",
          updated_at: "2026-12-19T00:01:00Z",
        },
      ],
      selectedConversationId: "conv-1",
      messagesByConversation: {},
      draftsByConversation: {},
      modelByConversation: {},
      usageByConversation: {},
      modelsState: {
        provider: "ollama",
        connected: true,
        base_url: "http://127.0.0.1:11434",
        models: [
          {
            name: "qwen3.5:2b",
            size_bytes: 1_500_000_000,
            parameter_size: "2B",
            quantization_level: "Q4_K_M",
            modified_at: null,
          },
        ],
        error: null,
      },
      selectedModel: "qwen3.5:2b",
      activeStreamsByConversation: {},
    });
  });

  it("keeps a denied cloud draft and binds one approval to the shown destination", async () => {
    useAppStore.setState({ selectedModel: "", settings: {
      ai_mode: "cloud", allow_remote_ollama: false, ollama_base_url: "http://127.0.0.1:11434",
      default_model: null, resource_mode: "balanced", max_local_concurrency: 1,
    } });
    vi.mocked(apiClient.listConversations).mockResolvedValue(useAppStore.getState().conversations);
    vi.mocked(apiClient.listMessages).mockResolvedValue([]);
    vi.mocked(apiClient.getConversationUsage).mockResolvedValue({
      conversation_id: "conv-1",
      totals: { input_tokens: null, output_tokens: null, latency_ms: null, request_count: 0 },
      records: [],
    });
    vi.mocked(apiClient.listCloudProviders).mockResolvedValue([{
      id: "cloud-1", name: "demo", display_name: "Demo", provider_type: "openai_compatible",
      api_base: "https://example.invalid", default_model: "model-a", enabled: true,
      has_api_key: true, key_hint: null, created_at: "1", updated_at: "1",
    }]);
    const user = userEvent.setup();
    render(<ChatView />);
    const input = await screen.findByLabelText(/Message prompt/i);
    await user.type(input, "cloud draft");
    await user.click(screen.getByRole("button", { name: "Send" }));
    await user.click(await screen.findByRole("button", { name: "Batalkan" }));
    expect(streamChatSSE).not.toHaveBeenCalled();
    expect(input).toHaveValue("cloud draft");
    await user.click(screen.getByRole("button", { name: "Send" }));
    await user.click(await screen.findByRole("button", { name: "Izinkan sekali" }));
    expect(streamChatSSE).toHaveBeenCalledTimes(1);
    expect(vi.mocked(streamChatSSE).mock.calls[0][0].cloudConsent).toEqual({
      provider_id: "cloud-1", model_name: "model-a", api_base: "https://example.invalid",
      provider_type: "openai_compatible",
    });
  });

  it("preserves isolated drafts when switching chats", async () => {
    vi.mocked(apiClient.listConversations).mockResolvedValue(useAppStore.getState().conversations);
    vi.mocked(apiClient.listMessages).mockResolvedValue([]);
    vi.mocked(apiClient.getConversationUsage).mockResolvedValue({
      conversation_id: "conv-1",
      totals: { input_tokens: null, output_tokens: null, latency_ms: null, request_count: 0 },
      records: [],
    });
    const user = userEvent.setup();
    render(<ChatView />);
    const input = await screen.findByLabelText(/Message prompt/i);
    await user.type(input, "Alpha draft");
    await user.click(await screen.findByRole("button", { name: "Second Chat" }));
    expect(input).toHaveValue("");
    await user.type(input, "Beta draft");
    await user.click(screen.getByRole("button", { name: "First Chat" }));
    expect(input).toHaveValue("Alpha draft");
    await user.click(screen.getByRole("button", { name: "Second Chat" }));
    expect(input).toHaveValue("Beta draft");
  });

  it("streams response tokens and allows explicit stop via cancel endpoint", async () => {
    vi.mocked(apiClient.listConversations).mockResolvedValueOnce(
      useAppStore.getState().conversations,
    );
    vi.mocked(apiClient.listMessages).mockResolvedValue([]);
    vi.mocked(apiClient.getConversationUsage).mockResolvedValue({
      conversation_id: "conv-1",
      totals: { input_tokens: null, output_tokens: null, latency_ms: null, request_count: 0 },
      records: [],
    });
    vi.mocked(apiClient.cancelChatJob).mockResolvedValueOnce({ job_id: "job-99", cancelled: true });

    let finishStream!: () => void;
    vi.mocked(streamChatSSE).mockImplementationOnce(async (_params, handlers) => {
      handlers.onQueued?.({ job_id: "job-99", message_id: "msg-a1", position: 0 });
      handlers.onStarted?.({ job_id: "job-99", message_id: "msg-a1", model_name: "qwen3.5:2b" });
      handlers.onToken?.({ delta: "Streaming answer..." });
      await new Promise<void>((resolve) => {
        finishStream = () => {
          handlers.onCancelled?.({ message_id: "msg-a1", partial_content: "Streaming answer..." });
          resolve();
        };
      });
    });

    const user = userEvent.setup();
    render(<ChatView />);

    const input = await screen.findByLabelText(/Message prompt/i);
    await user.type(input, "Explain WAL mode");
    await user.click(screen.getByRole("button", { name: /^Send$/i }));

    expect(await screen.findByText(/Streaming answer.../i)).toBeInTheDocument();

    const stopBtn = screen.getByRole("button", { name: /^Stop$/i });
    await user.click(stopBtn);

    expect(apiClient.cancelChatJob).toHaveBeenCalledWith("job-99");
    finishStream();
  });

  it("retries failed assistant message using retry_assistant_message_id without duplicating user turn", async () => {
    vi.mocked(apiClient.listConversations).mockResolvedValueOnce(
      useAppStore.getState().conversations,
    );
    vi.mocked(apiClient.listMessages).mockResolvedValue([
      {
        id: "m-user",
        conversation_id: "conv-1",
        sender_type: "user",
        sender_id: null,
        content: "Original prompt",
        message_type: "text",
        status: "completed",
        metadata: {},
        created_at: "2026-12-19T00:00:01Z",
      },
      {
        id: "m-fail",
        conversation_id: "conv-1",
        sender_type: "assistant",
        sender_id: null,
        content: "",
        message_type: "text",
        status: "failed",
        metadata: { error: "Ollama timeout" },
        created_at: "2026-12-19T00:00:02Z",
      },
    ]);
    vi.mocked(apiClient.getConversationUsage).mockResolvedValue({
      conversation_id: "conv-1",
      totals: { input_tokens: null, output_tokens: null, latency_ms: null, request_count: 0 },
      records: [],
    });
    vi.mocked(streamChatSSE).mockImplementationOnce(async (_params, handlers) => {
      handlers.onDone?.({
        message_id: "m-fail",
        content: "Recovered answer",
        usage: { input_tokens: 10, output_tokens: 5, latency_ms: 120, status: "completed" },
      });
    });

    const user = userEvent.setup();
    render(<ChatView />);

    const retryBtn = await screen.findByRole("button", { name: /Retry/i });
    await user.click(retryBtn);

    await waitFor(() => {
      expect(streamChatSSE).toHaveBeenCalledWith(
        expect.objectContaining({
          conversationId: "conv-1",
          retryAssistantMessageId: "m-fail",
          modelName: "qwen3.5:2b",
        }),
        expect.any(Object),
      );
    });
  });

  it("selects an enabled agent, hides disabled agents, passes agentId to stream, and renders historical agent badge", async () => {
    useAppStore.setState({
      agents: [
        {
          id: "builtin-code-reviewer",
          name: "code-reviewer",
          display_name: "Code Reviewer",
          category: "quality_assurance",
          role: "Patch Reviewer",
          description: null,
          avatar_key: "CR",
          system_prompt: "Review code.",
          prompt_version: 1,
          is_builtin: true,
          enabled: true,
          config: {
            temperature: 0.2,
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
          model_preferences: [],
          live_status: "idle",
          total_runs: 0,
          last_run_at: null,
          created_at: "2026-12-19T00:00:00Z",
          updated_at: "2026-12-19T00:00:00Z",
        },
        {
          id: "builtin-disabled",
          name: "disabled-one",
          display_name: "Disabled Agent",
          category: "custom",
          role: "Off",
          description: null,
          avatar_key: "DA",
          system_prompt: "Off",
          prompt_version: 1,
          is_builtin: false,
          enabled: false,
          config: {
            temperature: 0.2,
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
          model_preferences: [],
          live_status: "idle",
          total_runs: 0,
          last_run_at: null,
          created_at: "2026-12-19T00:00:00Z",
          updated_at: "2026-12-19T00:00:00Z",
        },
      ],
      selectedAgentId: null,
    });

    vi.mocked(apiClient.listConversations).mockResolvedValueOnce(
      useAppStore.getState().conversations,
    );
    vi.mocked(apiClient.listMessages).mockResolvedValue([
      {
        id: "m-deleted-agent",
        conversation_id: "conv-1",
        sender_type: "assistant",
        sender_id: "deleted-custom-id",
        content: "Historical reply from deleted custom agent.",
        message_type: "text",
        status: "completed",
        metadata: {
          model_name: "qwen3.5:2b",
          agent_name: "Old Custom Bot",
          agent_role: "Legacy Helper",
          agent_avatar: "OC",
        },
        created_at: "2026-12-19T00:00:02Z",
      },
    ]);
    vi.mocked(apiClient.getConversationUsage).mockResolvedValue({
      conversation_id: "conv-1",
      totals: { input_tokens: null, output_tokens: null, latency_ms: null, request_count: 0 },
      records: [],
    });
    vi.mocked(streamChatSSE).mockImplementationOnce(async (_params, handlers) => {
      handlers.onDone?.({
        message_id: "m-new",
        content: "Reviewed.",
        usage: { input_tokens: 5, output_tokens: 2, latency_ms: 40, status: "completed" },
      });
    });

    const user = userEvent.setup();
    render(<ChatView />);

    expect(await screen.findByText("Old Custom Bot")).toBeInTheDocument();
    expect(screen.getByText("OC")).toBeInTheDocument();

    const agentSelect = screen.getByLabelText(/Active agent/i);
    expect(agentSelect).not.toHaveTextContent("Disabled Agent");

    await user.selectOptions(agentSelect, "builtin-code-reviewer");
    await user.type(screen.getByLabelText(/Message prompt/i), "Check this");
    await user.click(screen.getByRole("button", { name: /^Send$/i }));

    await waitFor(() => {
      expect(streamChatSSE).toHaveBeenCalledWith(
        expect.objectContaining({
          conversationId: "conv-1",
          agentId: "builtin-code-reviewer",
        }),
        expect.any(Object),
      );
    });
  });
});
