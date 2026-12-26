import { GroupMenu } from "../../app/prism/GroupMenu";
import { createPortal } from "react-dom";
import { Ribbon } from "../../app/prism/Ribbon";
import { go, useRouteNumber } from "../../app/prism/Studio";
import {
  useCallback,
  useEffect,
  useState,
  type FormEvent,
  type KeyboardEvent,
} from "react";
import { Modal } from "../../components/Modal";
import { StateBlock } from "../../components/StateBlock";
import { ApiRequestError, apiClient } from "../../lib/apiClient";
import { streamChatSSE } from "../../lib/sseClient";
import { useAppStore } from "../../stores/appStore";
import type { ChatMessage, MentionCandidate } from "../../types/api";
import { Attachments } from "./Attachments";
import { AgentSelector } from "./AgentSelector";
import {
  MentionPopover,
  buildMentionOptions,
  type MentionOption,
} from "./MentionPopover";
import { MessageItem } from "./MessageItem";
import { ModelSelector } from "./ModelSelector";

const marks = [
  "M12 2 22 19H2Z M8 15 12 8 16 15Z",
  "M4 3V21M19 3 6 16M11 11 20 21",
  "M12 2 22 12 12 22 2 12ZM12 7 17 12 12 17 7 12Z",
  "M3 17 7 6 12 19 17 5 21 16",
  "M12 2Q12 12 22 12Q12 12 12 22Q12 12 2 12Q12 12 12 2Z",
  "M4 3H15L20 8V21H4ZM8 12H16M8 16H14",
];
const tones = [
  "#9768ff,#442cd3",
  "#ffae69,#e43768",
  "#4edaca,#07678e",
  "#78acfe,#3325ac",
  "#eb74d7,#852399",
  "#f6bc69,#b35b19",
];
function ChatIcon({ path }: { path: string }) {
  return (
    <svg
      width="21"
      height="21"
      aria-hidden="true"
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.7"
      strokeLinecap="round"
      strokeLinejoin="round"
    >
      <path d={path} />
    </svg>
  );
}
function groupTime(value: string) {
  const date = new Date(value);
  if (!Number.isFinite(date.getTime())) return "…";
  const today = new Date();
  if (date.toDateString() === today.toDateString())
    return date.toLocaleTimeString("id-ID", {
      hour: "2-digit",
      minute: "2-digit",
    });
  today.setDate(today.getDate() - 1);
  return date.toDateString() === today.toDateString()
    ? "Kemarin"
    : date.toLocaleDateString("id-ID", { day: "numeric", month: "short" });
}
function getActiveMentionToken(
  text: string,
): { start: number; query: string } | null {
  if (text.split("\n").at(-1)?.startsWith("> ")) return null;
  const match = /(?:^|\s)@([A-Za-z0-9._-]*)$/.exec(text);
  if (!match) return null;
  const query = match[1] ?? "";
  const start = text.length - query.length - 1;
  return { start, query };
}

function hasMentionSyntax(text: string): boolean {
  const withoutCode = text
    .replace(/^> .*$/gm, "")
    .replace(/```[\s\S]*?```|`[^`\n]+`/g, " ");
  return /(?:^|\s)@(?:all|[A-Za-z0-9]|"[^"\n]+")/.test(withoutCode);
}

function replaceMentionToken(
  source: string,
  mentionText: string,
  replacement: string,
): string {
  const escaped = mentionText.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const pattern = new RegExp(`(^|\\s)${escaped}(?![A-Za-z0-9._-])`);
  return source.replace(pattern, `$1${replacement}`);
}

export function ChatView() {
  const projects = useAppStore((s) => s.projects);
  const selectedProjectId = useAppStore((s) => s.selectedProjectId);
  const setSelectedProjectId = useAppStore((s) => s.setSelectedProjectId);
  const conversations = useAppStore((s) => s.conversations);
  const setConversations = useAppStore((s) => s.setConversations);
  const selectedConversationId = useAppStore((s) => s.selectedConversationId);
  const setSelectedConversationId = useAppStore(
    (s) => s.setSelectedConversationId,
  );
  const messagesByConversation = useAppStore((s) => s.messagesByConversation);
  const setMessages = useAppStore((s) => s.setMessages);
  const setUsage = useAppStore((s) => s.setUsage);
  const selectedModel = useAppStore((s) => s.selectedModel);
  const settings = useAppStore((s) => s.settings);
  const selectedAgentId = useAppStore((s) => s.selectedAgentId);
  const setSelectedAgentId = useAppStore((s) => s.setSelectedAgentId);
  const agents = useAppStore((s) => s.agents);
  const activeConv =
    conversations.find((c) => c.id === selectedConversationId) ?? null;
  const members = activeConv?.member_ids;
  const manager = agents.find(
    (agent) => agent.enabled && agent.name === "manager",
  );
  const [groupOpen, setGroupOpen] = useState(false);
  const [creating, setCreating] = useState(false);
  const [query, setQuery] = useState("");
  const [editId, setEditId] = useState<string | null>(null);
  const [groupError, setGroupError] = useState("");
  const [pinnedOnly, setPinnedOnly] = useState(false);
  const [showArchive, setShowArchive] = useState(false);
  const editing = conversations.find((c) => c.id === editId);
  const filtered = conversations
    .filter(
      (c) =>
        (!pinnedOnly || c.pinned) &&
        Boolean(c.archived) === showArchive &&
        c.title.toLowerCase().includes(query.trim().toLowerCase()),
    )
    .sort((a, b) => Number(!!b.pinned) - Number(!!a.pinned));
  const activeStreamsByConversation = useAppStore(
    (s) => s.activeStreamsByConversation,
  );
  const setActiveStream = useAppStore((s) => s.setActiveStream);
  const appendStreamToken = useAppStore((s) => s.appendStreamToken);
  const workflowsById = useAppStore((s) => s.workflowsById);
  const activeWorkflowIdByConversation = useAppStore(
    (s) => s.activeWorkflowIdByConversation,
  );
  const liveTaskStreamsByWorkflow = useAppStore(
    (s) => s.liveTaskStreamsByWorkflow,
  );
  const upsertWorkflow = useAppStore((s) => s.upsertWorkflow);
  const setActiveView = useAppStore((s) => s.setActiveView);
  const setSelectedWorkflowId = useAppStore((s) => s.setSelectedWorkflowId);
  const setSelectedTaskId = useAppStore((s) => s.setSelectedTaskId);

  const [loadingConvs, setLoadingConvs] = useState(true);
  const [convError, setConvError] = useState<string | null>(null);
  const [loadingMessages, setLoadingMessages] = useState(false);
  const [msgError, setMsgError] = useState<string | null>(null);
  const prompt = useAppStore(
    (s) => s.draftsByConversation[selectedConversationId ?? "new"] ?? "",
  );
  const setPrompt = (value: string | ((previous: string) => string)) => {
    const store = useAppStore.getState();
    const previous =
      store.draftsByConversation[selectedConversationId ?? "new"] ?? "";
    store.setDraft(
      selectedConversationId,
      typeof value === "function" ? value(previous) : value,
    );
  };
  const [sendError, setSendError] = useState<string | null>(null);
  const [mentionIndex, setMentionIndex] = useState(0);
  const [ambiguity, setAmbiguity] = useState<{
    mentionText: string;
    candidates: MentionCandidate[];
  } | null>(null);

  const loadConversations = useCallback(async () => {
    setLoadingConvs(true);
    setConvError(null);
    try {
      const list = await apiClient.listConversations(selectedProjectId);
      if (useAppStore.getState().selectedProjectId !== selectedProjectId)
        return;
      setConversations(list);
      const currentSelected = useAppStore.getState().selectedConversationId;
      if (
        !list.some(
          (conversation) =>
            conversation.id === currentSelected && !conversation.archived,
        )
      ) {
        const saved = window.localStorage?.getItem("kiln.conversation");
        const available = list.filter((conversation) => !conversation.archived);
        const last = available.find((c) => c.id === saved);
        setSelectedConversationId(last?.id ?? available[0]?.id ?? null);
      }
    } catch (err) {
      setConvError(
        err instanceof Error ? err.message : "Failed to load conversations.",
      );
    } finally {
      setLoadingConvs(false);
    }
  }, [selectedProjectId, setConversations, setSelectedConversationId]);

  const loadConversationData = useCallback(
    async (convId: string) => {
      const isSelected = () =>
        useAppStore.getState().selectedConversationId === convId;
      if (isSelected()) {
        setLoadingMessages(true);
        setMsgError(null);
      }
      try {
        const [msgs, usage] = await Promise.all([
          apiClient.listMessages(convId),
          apiClient.getConversationUsage(convId),
        ]);
        setMessages(convId, msgs);
        setUsage(convId, usage);
        if (typeof apiClient.listWorkflows === "function") {
          try {
            const wfs = await apiClient.listWorkflows({
              conversation_id: convId,
            });
            if (wfs.length > 0) {
              const detail = await apiClient.getWorkflow(wfs[0].id);
              upsertWorkflow(detail);
            }
          } catch {
            // Optional workflow discovery failure does not block chat
          }
        }
      } catch (err) {
        if (isSelected()) {
          setMsgError(
            err instanceof Error ? err.message : "Failed to load messages.",
          );
        }
      } finally {
        if (isSelected()) {
          setLoadingMessages(false);
        }
      }
    },
    [setMessages, setUsage, upsertWorkflow],
  );

  useEffect(() => {
    void loadConversations();
  }, [loadConversations]);

  useEffect(() => {
    setAmbiguity(null);
    setSendError(null);
    if (selectedConversationId) {
      window.localStorage?.setItem("kiln.conversation", selectedConversationId);
      void loadConversationData(selectedConversationId);
    }
  }, [selectedConversationId, loadConversationData]);

  useEffect(() => {
    if (!selectedConversationId || agents.length === 0) return;
    const conv = useAppStore
      .getState()
      .conversations.find((c) => c.id === selectedConversationId);
    if (
      conv &&
      "default_agent_id" in conv &&
      conv.default_agent_id !== undefined
    ) {
      const existsEnabled = agents.some(
        (a) => a.id === conv.default_agent_id && a.enabled,
      );
      setSelectedAgentId(
        existsEnabled ? (conv.default_agent_id ?? null) : null,
      );
    }
  }, [
    selectedConversationId,
    agents,
    setSelectedAgentId,
    activeConv?.default_agent_id,
  ]);

  const handleCreateConversation = async (group?: FormData) => {
    if (creating) return;
    setCreating(true);
    setSendError(null);
    try {
      const created = await apiClient.createConversation({
        project_id: selectedProjectId,
        title: group ? String(group.get("title")).trim() : "New Conversation",
        member_ids:
          group && manager
            ? [manager.id, ...group.getAll("member").map(String)]
            : undefined,
        default_model_provider: "ollama",
        default_model_name: selectedModel || null,
        default_agent_id: group ? manager?.id : selectedAgentId,
      });
      if (group) {
        sessionStorage.removeItem("kiln.member");
        if (location.hash === "#p12") go(0);
      }
      setGroupOpen(false);
      setQuery("");
      setConversations([created, ...conversations]);
      setSelectedConversationId(created.id);
      setMessages(created.id, []);
    } catch (err) {
      setSendError(
        err instanceof Error ? err.message : "Failed to create conversation.",
      );
    } finally {
      setCreating(false);
    }
  };

  async function updateGroup(
    changes: Parameters<typeof apiClient.updateConversation>[1],
  ) {
    if (!editing || creating) return;
    setCreating(true);
    setGroupError("");
    try {
      await apiClient.updateConversation(editing.id, {
        ...changes,
        expected_updated_at: editing.updated_at,
      });
      setEditId(null);
      if (location.hash === "#p14") go(13);
      await loadConversations();
    } catch (err) {
      setGroupError(err instanceof Error ? err.message : "Perubahan gagal");
    } finally {
      setCreating(false);
    }
  }

  const handleDeleteConversation = async (convId: string) => {
    if (!window.confirm("Delete this conversation and its messages?")) return;
    try {
      await apiClient.deleteConversation(convId);
      const next = conversations.filter((c) => c.id !== convId);
      setConversations(next);
      if (selectedConversationId === convId) {
        setSelectedConversationId(
          next.find((item) => !item.archived)?.id ?? null,
        );
      }
    } catch (err) {
      setSendError(
        err instanceof Error ? err.message : "Failed to delete conversation.",
      );
    }
  };

  const [review, setReview] = useState<{
    provider: import("../../types/api").CloudProvider;
    proceed: (approved: boolean) => void;
  } | null>(null);
  const runStream = async (opts: {
    conversationId: string;
    content?: string;
    retryAssistantMessageId?: string;
    overrideAgentId?: string | null;
    updateDefaultAgent?: boolean;
  }) => {
    const resolvedAgentId =
      opts.overrideAgentId !== undefined
        ? opts.overrideAgentId
        : selectedAgentId;
    const activeAgent =
      !opts.retryAssistantMessageId && resolvedAgentId
        ? agents.find((a) => a.id === resolvedAgentId && a.enabled)
        : undefined;
    const agentPreferredModel = activeAgent?.model_preferences.find(
      (p) => p.model_name,
    )?.model_name;
    const effectiveModelToSend = agentPreferredModel
      ? undefined
      : selectedModel || undefined;
    const cloudModeAllowed = Boolean(
      settings?.ai_mode && settings.ai_mode !== "local",
    );
    if (!effectiveModelToSend && !agentPreferredModel && !cloudModeAllowed) {
      setSendError("Select an installed Ollama model first.");
      return;
    }
    setSendError(null);
    const { conversationId } = opts;

    const restoreDraft = () => {
      const store = useAppStore.getState();
      if (opts.content && !store.draftsByConversation[conversationId])
        store.setDraft(conversationId, opts.content);
    };
    let cloudConsent;
    const localOnly = projects.some(
      (p) => p.id === activeConv?.project_id && p.local_only,
    );
    if (
      !localOnly &&
      (settings?.ai_mode === "cloud" ||
        (settings?.ai_mode === "hybrid" && settings.allow_cloud_fallback))
    ) {
      try {
        const providers = await apiClient.listCloudProviders();
        const provider = providers
          .filter((p) => p.enabled && p.has_api_key && p.default_model)
          .sort((a, b) => a.created_at.localeCompare(b.created_at))[0];
        if (useAppStore.getState().selectedConversationId !== conversationId)
          return restoreDraft();
        if (!provider?.default_model && settings.ai_mode === "cloud") {
          setSendError("Tambahkan penyedia cloud aktif dan model di Models.");
          return restoreDraft();
        }
        if (provider?.default_model) {
          const approved = await new Promise<boolean>((proceed) =>
            setReview({ provider, proceed }),
          );
          if (useAppStore.getState().selectedConversationId !== conversationId)
            return restoreDraft();
          if (approved) {
            cloudConsent = {
              provider_id: provider.id,
              model_name: provider.default_model,
              api_base: provider.api_base,
              provider_type: provider.provider_type,
            };
          } else if (
            settings.ai_mode === "cloud" ||
            (!effectiveModelToSend && !agentPreferredModel)
          ) {
            restoreDraft();
            return;
          }
        }
      } catch {
        restoreDraft();
        setSendError("Gagal memeriksa tujuan cloud.");
        return;
      }
    }
    if (opts.content) {
      const existing =
        useAppStore.getState().messagesByConversation[conversationId] ?? [];
      const optimisticUser: ChatMessage = {
        id: `temp-user-${Date.now()}`,
        conversation_id: conversationId,
        sender_type: "user",
        sender_id: null,
        content: opts.content,
        message_type: "text",
        status: "completed",
        metadata: {},
        created_at: new Date().toISOString(),
      };
      setMessages(conversationId, [...existing, optimisticUser]);
    }

    try {
      await streamChatSSE(
        {
          conversationId,
          content: opts.content,
          retryAssistantMessageId: opts.retryAssistantMessageId,
          agentId: opts.retryAssistantMessageId
            ? undefined
            : (activeAgent?.id ?? null),
          updateDefaultAgent: opts.updateDefaultAgent,
          modelName: effectiveModelToSend,
          cloudConsent,
        },
        {
          onQueued: (data) => {
            setActiveStream(conversationId, {
              jobId: data.job_id,
              messageId: data.message_id,
              modelName: agentPreferredModel || selectedModel,
              agentId: activeAgent?.id ?? null,
              agentName: activeAgent?.display_name ?? null,
              agentRole: activeAgent?.role ?? null,
              agentAvatar: activeAgent?.avatar_key ?? null,
              phase: "queued",
              queuePosition: data.position,
              content: "",
            });
          },
          onStarted: (data) => {
            const current =
              useAppStore.getState().activeStreamsByConversation[
                conversationId
              ];
            setActiveStream(conversationId, {
              jobId: data.job_id,
              messageId: data.message_id,
              modelName: data.model_name,
              agentId: current?.agentId ?? activeAgent?.id ?? null,
              agentName:
                current?.agentName ?? activeAgent?.display_name ?? null,
              agentRole: current?.agentRole ?? activeAgent?.role ?? null,
              agentAvatar:
                current?.agentAvatar ?? activeAgent?.avatar_key ?? null,
              phase: "streaming",
              queuePosition: 0,
              content: current?.content ?? "",
            });
          },
          onToken: (data) => {
            appendStreamToken(conversationId, data.delta);
          },
          onDone: () => {
            setActiveStream(conversationId, null);
            void loadConversationData(conversationId);
          },
          onCancelled: () => {
            setActiveStream(conversationId, null);
            void loadConversationData(conversationId);
          },
          onError: (data) => {
            setActiveStream(conversationId, null);
            setSendError(data.message);
            void loadConversationData(conversationId);
          },
        },
      );
    } catch (err) {
      setActiveStream(conversationId, null);
      if (
        opts.content &&
        !useAppStore.getState().draftsByConversation[conversationId]
      ) {
        useAppStore.getState().setDraft(conversationId, opts.content);
      }
      setSendError(
        err instanceof Error ? err.message : "Streaming request failed.",
      );
      void loadConversationData(conversationId);
    }
  };

  const handleSubmit = async (event?: FormEvent) => {
    event?.preventDefault();
    const trimmed = prompt.trim();
    if (!trimmed || activeStream) return;
    if (selectedConversationId && !activeConv) return;
    if (
      activeConv &&
      selectedProjectId &&
      activeConv.project_id !== selectedProjectId
    )
      return;
    const containsMentions = hasMentionSyntax(trimmed);
    const selectedAgent = selectedAgentId
      ? agents.find((a) => a.id === selectedAgentId && a.enabled)
      : undefined;
    const hasAgentModel = Boolean(
      selectedAgent?.model_preferences.some((p) => p.model_name),
    );
    const cloudModeAllowed = Boolean(
      settings?.ai_mode && settings.ai_mode !== "local",
    );
    if (
      !containsMentions &&
      !selectedModel &&
      !hasAgentModel &&
      !cloudModeAllowed
    ) {
      setSendError("Select an installed Ollama model first.");
      return;
    }

    let convId = selectedConversationId;
    if (!convId) {
      try {
        const created = await apiClient.createConversation({
          project_id: selectedProjectId,
          title: trimmed.slice(0, 48),
          default_model_provider: "ollama",
          default_model_name: selectedModel || null,
          default_agent_id: selectedAgentId,
        });
        setConversations([created, ...conversations]);
        setSelectedConversationId(created.id);
        setMessages(created.id, []);
        convId = created.id;
      } catch (err) {
        setSendError(
          err instanceof Error ? err.message : "Failed to create conversation.",
        );
        return;
      }
    }

    setAmbiguity(null);
    setSendError(null);

    if (
      containsMentions &&
      trimmed.includes("Lampiran ") &&
      trimmed.includes("\n> ")
    ) {
      setSendError(
        "Kirim lampiran langsung ke agen pilihan tanpa mention untuk menghindari delegasi isi berkas.",
      );
      return;
    }
    if (containsMentions) {
      try {
        const res = await apiClient.orchestrateConversation(convId, {
          content: trimmed,
          model_name: selectedModel || null,
        });
        if (res.routing_mode === "single_agent" && res.target_agent_id) {
          setPrompt("");
          void runStream({
            conversationId: convId,
            content: trimmed,
            overrideAgentId: res.target_agent_id,
            updateDefaultAgent: false,
          });
          return;
        }
        if (
          (res.routing_mode === "manager_orchestrated" ||
            res.routing_mode === "direct_mentions") &&
          res.workflow
        ) {
          setPrompt("");
          upsertWorkflow(res.workflow);
          if (res.user_message) {
            const existing =
              useAppStore.getState().messagesByConversation[convId] ?? [];
            setMessages(convId, [...existing, res.user_message]);
          } else {
            void loadConversationData(convId);
          }
          return;
        }
      } catch (err) {
        if (
          err instanceof ApiRequestError &&
          err.code === "MENTION_AMBIGUOUS"
        ) {
          const mentionText = String(err.details.mention_text ?? "");
          const candidates = Array.isArray(err.details.candidates)
            ? (err.details.candidates as MentionCandidate[])
            : [];
          setAmbiguity({ mentionText, candidates });
          setSendError(err.message);
          return;
        }
        setSendError(
          err instanceof Error ? err.message : "Failed to route mentions.",
        );
        return;
      }
    }

    setPrompt("");
    void runStream({ conversationId: convId, content: trimmed });
  };

  const activeMentionToken = getActiveMentionToken(prompt);
  const mentionOptions = activeMentionToken
    ? buildMentionOptions(
        activeMentionToken.query,
        agents.filter((a) => !members || members.includes(a.id)),
      )
    : [];

  const handleSelectMention = (opt: MentionOption) => {
    if (!activeMentionToken) return;
    const before = prompt.slice(0, activeMentionToken.start);
    setPrompt(`${before}${opt.insertText} `);
    setMentionIndex(0);
  };

  const handleResolveAmbiguity = (candidate: MentionCandidate) => {
    if (!ambiguity) return;
    setPrompt((prev) =>
      replaceMentionToken(prev, ambiguity.mentionText, `@${candidate.name}`),
    );
    setAmbiguity(null);
    setSendError(null);
  };

  const handleInlineWorkflowAction = async (
    workflowId: string,
    action: "pause" | "cancel",
  ) => {
    setSendError(null);
    try {
      const updated =
        action === "pause"
          ? await apiClient.pauseWorkflow(workflowId)
          : await apiClient.cancelWorkflow(workflowId);
      upsertWorkflow(updated);
    } catch (err) {
      setSendError(
        err instanceof Error ? err.message : `Failed to ${action} workflow.`,
      );
    }
  };

  const handleOpenTask = (workflowId: string, taskId: string | null) => {
    setSelectedWorkflowId(workflowId);
    setSelectedTaskId(taskId);
    setActiveView("tasks");
  };

  const handleStop = async () => {
    if (!selectedConversationId) return;
    const active = activeStreamsByConversation[selectedConversationId];
    if (!active) return;
    try {
      await apiClient.cancelChatJob(active.jobId);
    } catch (err) {
      setSendError(
        err instanceof Error ? err.message : "Failed to stop generation.",
      );
    }
  };

  const handleKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.nativeEvent.isComposing) return;
    if (mentionOptions.length > 0) {
      if (event.key === "ArrowDown") {
        event.preventDefault();
        setMentionIndex((i) => (i + 1) % mentionOptions.length);
        return;
      }
      if (event.key === "ArrowUp") {
        event.preventDefault();
        setMentionIndex(
          (i) => (i - 1 + mentionOptions.length) % mentionOptions.length,
        );
        return;
      }
      if (event.key === "Enter" || event.key === "Tab") {
        event.preventDefault();
        const chosen = mentionOptions[mentionIndex] ?? mentionOptions[0];
        if (chosen) handleSelectMention(chosen);
        return;
      }
      if (event.key === "Escape") {
        event.preventDefault();
        setPrompt((p) => `${p} `);
        setMentionIndex(0);
        return;
      }
    }
    if (event.key === "Enter" && !event.shiftKey) {
      event.preventDefault();
      void handleSubmit();
    }
  };

  const activeStream = selectedConversationId
    ? activeStreamsByConversation[selectedConversationId]
    : undefined;
  const persistedMessages = selectedConversationId
    ? (messagesByConversation[selectedConversationId] ?? [])
    : [];

  const renderedMessages = activeStream
    ? persistedMessages.filter((m) => m.id !== activeStream.messageId)
    : persistedMessages;

  const activeWorkflowId = selectedConversationId
    ? activeWorkflowIdByConversation[selectedConversationId]
    : undefined;
  const activeWorkflow = activeWorkflowId
    ? workflowsById[activeWorkflowId]
    : undefined;
  const liveTaskStreams = activeWorkflowId
    ? Object.values(liveTaskStreamsByWorkflow[activeWorkflowId] ?? {})
    : [];

  const page = useRouteNumber();
  const container = document.getElementById("group-sidebar");
  useEffect(() => {
    setGroupOpen(page === 12);
    if (page === 14 && selectedConversationId)
      setEditId(selectedConversationId);
    else setEditId(null);
  }, [page, selectedConversationId]);
  const [showActivity, setShowActivity] = useState(true);
  const usage = useAppStore(
    (s) => s.usageByConversation[selectedConversationId ?? ""]?.totals,
  );
  const sidebar = (
    <div className="flex max-h-[260px] shrink-0 flex-col border-b border-[var(--border-subtle)] bg-[var(--bg-surface)]/70 lg:max-h-none lg:w-[240px] lg:border-r lg:border-b-0">
      <div className="flex flex-col gap-2 border-b border-[var(--border-subtle)] p-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <details className="chat-options">
            <summary title="Chat baru dan filter proyek">Grup</summary>
            <div>
              <button
                type="button"
                onClick={() => void handleCreateConversation()}
                className="rounded-[6px] bg-[var(--accent-ember)] px-2.5 py-1 text-[12px] font-semibold text-[#121110] hover:bg-[var(--accent-ember-hover)]"
              >
                Chat baru
              </button>
              {projects.length > 0 && (
                <div>
                  <label htmlFor="project-filter" className="sr-only">
                    Filter by project
                  </label>
                  <select
                    id="project-filter"
                    value={selectedProjectId ?? ""}
                    onChange={(e) =>
                      setSelectedProjectId(e.target.value || null)
                    }
                    className="w-full rounded-[6px] border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-1 text-[12px] text-[var(--text-secondary)]"
                  >
                    <option value="">Semua proyek</option>
                    {projects.map((p) => (
                      <option key={p.id} value={p.id}>
                        {p.name}
                      </option>
                    ))}
                  </select>
                </div>
              )}
            </div>
          </details>
          <button
            type="button"
            aria-label="+ Grup"
            className="prism-active rounded-lg px-2 py-1 text-xs"
            onClick={() => setGroupOpen(true)}
          >
            &#xff0b;
          </button>
          <Modal
            open={groupOpen}
            title="Grup baru"
            onClose={() => {
              setGroupOpen(false);
              sessionStorage.removeItem("kiln.member");
              if (page === 12) go(0);
            }}
          >
            <form
              className="flex flex-col gap-3"
              onSubmit={(event) => {
                event.preventDefault();
                void handleCreateConversation(
                  new FormData(event.currentTarget),
                );
              }}
            >
              <input
                className="rounded-lg border p-2"
                name="title"
                aria-label="Nama grup"
                required
                pattern=".*\S.*"
                maxLength={200}
                placeholder="Nama grup"
              />
              <p>
                Proyek &#183;{" "}
                {projects.find((p) => p.id === selectedProjectId)?.name ??
                  "Tanpa proyek"}
              </p>
              <p>
                {manager
                  ? "Manager termasuk dalam grup"
                  : "Aktifkan Manager di Agents"}
              </p>
              <div className="max-h-[40vh] overflow-y-auto">
                {agents
                  .filter((a) => a.enabled && a.id !== manager?.id)
                  .map((a) => (
                    <label className="flex gap-2 py-1" key={a.id}>
                      <input
                        type="checkbox"
                        name="member"
                        value={a.id}
                        defaultChecked={
                          page === 12 &&
                          a.id === sessionStorage.getItem("kiln.member")
                        }
                      />
                      {a.display_name}
                    </label>
                  ))}
              </div>
              {sendError && <p role="alert">{sendError}</p>}
              <button
                className="prism-active rounded-lg p-2"
                disabled={!manager || creating}
              >
                Buat grup
              </button>
            </form>
          </Modal>
        </div>
        <div className="group-filters">
          <button
            type="button"
            onClick={() => {
              setPinnedOnly(false);
              setShowArchive(false);
            }}
            aria-pressed={!pinnedOnly && !showArchive}
          >
            Semua
          </button>
          <button
            type="button"
            onClick={() => {
              setPinnedOnly(true);
              setShowArchive(false);
            }}
            aria-pressed={pinnedOnly}
          >
            Pin
          </button>
          <button
            type="button"
            onClick={() => {
              setPinnedOnly(false);
              setShowArchive(!showArchive);
            }}
            aria-label={showArchive ? "Kembali ke grup aktif" : "Arsip grup"}
            aria-pressed={showArchive}
          >
            {showArchive ? "Kembali" : "Arsip"}
          </button>
        </div>
        <Modal
          open={!!editing}
          title="Info dan pengaturan grup"
          onClose={() => {
            setEditId(null);
            if (page === 14) go(13);
          }}
        >
          {editing && (
            <form
              key={editing.id}
              className="space-y-3"
              onSubmit={(event) => {
                event.preventDefault();
                const data = new FormData(event.currentTarget);
                if (manager)
                  void updateGroup({
                    title: String(data.get("name")).trim(),
                    group_memory: String(data.get("memory") ?? ""),
                    step_limit: Number(data.get("limit")),
                    member_ids: [
                      manager.id,
                      ...data.getAll("member").map(String),
                    ],
                  });
              }}
            >
              <label>
                Nama grup
                <input
                  className="block w-full rounded-lg border p-2"
                  name="name"
                  required
                  maxLength={200}
                  defaultValue={editing.title}
                />
              </label>
              <label className="block">
                Memori grup
                <textarea
                  className="block w-full rounded-lg border p-2"
                  name="memory"
                  maxLength={2000}
                  defaultValue={editing.group_memory ?? ""}
                  placeholder="Catatan untuk chat dan tugas berikutnya"
                />
                <small>
                  Termasuk dalam konteks yang dikirim ke model. Kosongkan untuk
                  menghapus.
                </small>
              </label>
              <label className="block">
                Batas langkah per proses
                <input
                  className="ml-2 rounded-lg border p-1"
                  name="limit"
                  type="number"
                  min={1}
                  max={48}
                  required
                  defaultValue={editing.step_limit ?? 12}
                />
              </label>
              <p>
                Proyek /{" "}
                {projects.find((p) => p.id === editing.project_id)?.name ??
                  "Tanpa proyek"}
              </p>
              <p>
                {manager
                  ? "Manager"
                  : "Aktifkan Manager untuk mengubah anggota"}
              </p>
              <div className="max-h-[35vh] overflow-y-auto">
                {agents
                  .filter((a) => a.enabled && a.id !== manager?.id)
                  .map((a) => (
                    <label key={a.id} className="block py-1">
                      <input
                        type="checkbox"
                        name="member"
                        value={a.id}
                        defaultChecked={editing.member_ids?.includes(a.id)}
                      />{" "}
                      {a.display_name}
                    </label>
                  ))}
              </div>
              {groupError && <p role="alert">{groupError}</p>}
              <div className="flex flex-wrap gap-4">
                <button
                  className="prism-active rounded-lg p-2"
                  disabled={!manager || creating || editing.archived}
                >
                  Simpan
                </button>
                <button
                  type="button"
                  disabled={creating}
                  onClick={() => updateGroup({ pinned: !editing.pinned })}
                >
                  {editing.pinned ? "Lepas sematan" : "Sematkan"}
                </button>
                <button
                  type="button"
                  disabled={creating}
                  onClick={() => updateGroup({ archived: !editing.archived })}
                >
                  {editing.archived ? "Pulihkan" : "Arsipkan"}
                </button>
              </div>
            </form>
          )}
        </Modal>
        <input
          type="search"
          aria-label="Cari grup"
          placeholder="Cari…"
          className="w-full rounded-lg border border-[var(--border-subtle)] p-2 text-xs"
          value={query}
          onChange={(event) => setQuery(event.target.value)}
        />
      </div>

      <div className="flex-1 overflow-y-auto p-2">
        {loadingConvs ? (
          <div className="p-2 text-[12px] text-[var(--text-muted)]">
            Loading chats...
          </div>
        ) : convError ? (
          <StateBlock
            kind="error"
            title="Load failed"
            description={convError}
            actionLabel="Retry"
            onAction={() => void loadConversations()}
          />
        ) : conversations.length === 0 ? (
          <div className="p-3 text-[12px] text-[var(--text-muted)]">
            Belum ada percakapan.
          </div>
        ) : (
          <ul className="flex flex-col gap-1">
            {!filtered.length && <li>Tidak ada hasil</li>}
            {filtered.map((conv, index) => {
              const isSelected = conv.id === selectedConversationId;
              const convStream = activeStreamsByConversation[conv.id];
              return (
                <li
                  key={conv.id}
                  data-active={isSelected}
                  className="group flex items-center gap-1"
                >
                  <button
                    type="button"
                    onClick={() =>
                      conv.archived
                        ? setEditId(conv.id)
                        : setSelectedConversationId(conv.id)
                    }
                    className={`relative flex min-h-[36px] flex-1 items-center justify-between truncate rounded-[6px] px-2.5 text-left text-[13px] ${
                      isSelected
                        ? "bg-[var(--bg-elevated)] font-medium text-[var(--text-primary)]"
                        : "text-[var(--text-secondary)] hover:bg-[var(--bg-elevated)]/60"
                    }`}
                  >
                    {isSelected && (
                      <span
                        aria-hidden="true"
                        className="absolute left-0 top-1.5 bottom-1.5 w-[2px] rounded-r bg-[var(--accent-ember)]"
                      />
                    )}
                    {conv.member_ids && (
                      <span
                        aria-hidden
                        className="group-avatar"
                        style={{
                          background:
                            "linear-gradient(142deg," + tones[index % 6] + ")",
                        }}
                      >
                        <ChatIcon path={marks[index % 6]} />
                      </span>
                    )}
                    <span className="min-w-0 flex-1 truncate">
                      <span className="sr-only">
                        {conv.pinned && "Pinned / "}
                        {conv.member_ids && "Grup / "}
                      </span>
                      <b>{conv.title}</b>
                      {conv.member_ids && (
                        <small aria-hidden className="block truncate">
                          {messagesByConversation[conv.id]?.at(-1)?.content ||
                            conv.last_message ||
                            conv.member_ids.length + " agen"}
                        </small>
                      )}
                    </span>
                    {convStream && (
                      <span
                        aria-label={
                          convStream.phase === "queued" ? "Queued" : "Streaming"
                        }
                        className={`ml-1.5 h-2 w-2 shrink-0 rounded-full ${
                          convStream.phase === "queued"
                            ? "bg-[var(--status-warn)]"
                            : "bg-[var(--accent-ember)] animate-pulse"
                        }`}
                      />
                    )}
                  </button>
                  {conv.member_ids && (
                    <button
                      type="button"
                      aria-label={`Info ${conv.title}`}
                      onClick={() => {
                        setGroupError("");
                        setEditId(conv.id);
                      }}
                      title="Info grup"
                    >
                      {groupTime(conv.updated_at)}
                    </button>
                  )}
                  {conv.member_ids && <GroupMenu group={conv} info={()=>{setGroupError("");setEditId(conv.id);}} />}
                  <button
                    type="button"
                    hidden={Boolean(conv.member_ids)}
                    aria-label={`Delete ${conv.title}`}
                    onClick={() => void handleDeleteConversation(conv.id)}
                    className="rounded-[4px] px-1.5 py-1 text-[11px] text-[var(--text-muted)] opacity-0 hover:text-[var(--status-error)] focus:opacity-100 group-hover:opacity-100"
                  >
                    Del
                  </button>
                </li>
              );
            })}
          </ul>
        )}
      </div>
    </div>
  );
  return (
    <div className="flex h-full w-full flex-col overflow-hidden lg:flex-row">
      {container ? createPortal(sidebar, container) : sidebar}
      <section className="prism-chat flex min-w-0 flex-1 flex-col">
        <header>
          <Ribbon />
          <button
            type="button"
            aria-label="Menu grup"
            onClick={() =>
              activeConv?.member_ids
                ? setEditId(activeConv.id)
                : setGroupOpen(true)
            }
          >
            &#9776;
          </button>
          <div className="min-w-0 flex-1">
            <small>&#10022; RUANG GRUP</small>
            <h1 className="truncate">{activeConv?.title ?? "Percakapan"}</h1>
            <span>
              {members?.length ?? 1} agen &#183;{" "}
              {projects.find((p) => p.id === activeConv?.project_id)?.name ??
                "Tanpa proyek"}
            </span>
          </div>
          <button
            type="button"
            aria-label="Tugas"
            title="Tugas"
            onClick={() => go(4)}
          >
            <ChatIcon path="M3 5H9V11H3ZM15 14H21V20H15ZM9 8H18V14M6 11V17H11" />
          </button>
          <button
            type="button"
            aria-label="Detail percakapan"
            onClick={() =>
              activeConv?.member_ids ? setEditId(activeConv.id) : go(26)
            }
          >
            <ChatIcon path="M12 2A10 10 0 1 0 12.01 2M12 11V17M12 7V7.2" />
          </button>
          <button
            type="button"
            className="hidden xl:block"
            aria-label="Aktivitas"
            aria-pressed={showActivity}
            onClick={() => setShowActivity(!showActivity)}
          >
            <ChatIcon path="M3 4H21V20H3ZM9 4V20" />
          </button>
        </header>
        <div className="flex-1 overflow-y-auto px-5 py-4">
          {!selectedConversationId ? (
            <StateBlock
              kind="empty"
              title="Mulai percakapan"
              description="Pilih agen dan model, lalu kirim pesan pertama Anda."
              actionLabel="Percakapan baru"
              onAction={() => void handleCreateConversation()}
            />
          ) : loadingMessages && persistedMessages.length === 0 ? (
            <StateBlock kind="loading" title="Loading conversation..." />
          ) : msgError ? (
            <StateBlock
              kind="error"
              title="Could not load messages"
              description={msgError}
              actionLabel="Retry"
              onAction={() => void loadConversationData(selectedConversationId)}
            />
          ) : renderedMessages.length === 0 && !activeStream ? (
            <StateBlock
              kind="empty"
              title="Belum ada pesan"
              description="Tulis pesan atau gunakan @ untuk memilih agen."
            />
          ) : (
            <div className="chat-thread">
              {renderedMessages[0]?.created_at && (
                <div className="chat-date">
                  {new Date(renderedMessages[0].created_at).toDateString() ===
                  new Date().toDateString()
                    ? "HARI INI"
                    : new Date(
                        renderedMessages[0].created_at,
                      ).toLocaleDateString("id-ID", {
                        day: "numeric",
                        month: "long",
                        year: "numeric",
                      })}
                </div>
              )}
              {renderedMessages.map((msg) => (
                <MessageItem
                  key={msg.id}
                  message={msg}
                  onOpenTask={handleOpenTask}
                  onRetry={
                    msg.status === "failed" && selectedConversationId
                      ? (assistantId) =>
                          void runStream({
                            conversationId: selectedConversationId,
                            retryAssistantMessageId: assistantId,
                          })
                      : undefined
                  }
                />
              ))}
              {liveTaskStreams.map((ts) => (
                <MessageItem
                  key={`live-${ts.taskId}`}
                  message={{
                    id: `live-${ts.taskId}`,
                    conversation_id: selectedConversationId,
                    sender_type: "assistant",
                    sender_id: ts.agentId,
                    content: ts.content,
                    message_type: "text",
                    status: "streaming",
                    metadata: {
                      agent_name: ts.agentName,
                      agent_role: ts.agentRole,
                      agent_avatar: ts.agentAvatar,
                      workflow_id: ts.workflowId,
                      task_id: ts.taskId,
                      task_key: ts.taskKey,
                    },
                    created_at: new Date().toISOString(),
                  }}
                  onOpenTask={handleOpenTask}
                  isStreaming
                />
              ))}
              {activeStream && (
                <MessageItem
                  message={{
                    id: activeStream.messageId,
                    conversation_id: selectedConversationId,
                    sender_type: "assistant",
                    sender_id: activeStream.agentId ?? null,
                    content: activeStream.content,
                    message_type: "text",
                    status: "streaming",
                    metadata: {
                      model_name: activeStream.modelName,
                      ...(activeStream.agentName
                        ? {
                            agent_name: activeStream.agentName,
                            agent_role: activeStream.agentRole,
                            agent_avatar: activeStream.agentAvatar,
                          }
                        : {}),
                    },
                    created_at: new Date().toISOString(),
                  }}
                  isStreaming
                />
              )}
            </div>
          )}
        </div>

        <Modal
          open={!!review}
          title="Izin cloud untuk satu pesan"
          onClose={() => {
            review?.proceed(false);
            setReview(null);
          }}
        >
          {review && (
            <div className="space-y-3 break-words">
              <p>
                {review.provider.display_name} / {review.provider.default_model}
              </p>
              <p>{review.provider.api_base || review.provider.provider_type}</p>
              <p>
                Data yang dikirim mencakup pesan, lampiran teks, memori grup,
                konteks percakapan dan instruksi agen. Biaya mengikuti penyedia.
              </p>
              <button
                onClick={() => {
                  review.proceed(false);
                  setReview(null);
                }}
              >
                {settings?.ai_mode === "hybrid" ? "Hanya lokal" : "Batalkan"}
              </button>
              <button
                className="prism-active ml-3 rounded-lg p-2"
                onClick={() => {
                  review.proceed(true);
                  setReview(null);
                }}
              >
                Izinkan sekali
              </button>
            </div>
          )}
        </Modal>
        <form
          onSubmit={(e) => void handleSubmit(e)}
          className="border-t border-[var(--border-subtle)] bg-[var(--bg-surface)] px-5 py-3.5"
        >
          <div className="mx-auto w-full">
            {activeStream?.phase === "queued" && (
              <div className="mb-2 text-[12px] text-[var(--status-warn)]">
                Queued for local inference (position #
                {activeStream.queuePosition})
              </div>
            )}
            {activeWorkflow &&
              (activeWorkflow.status === "planning" ||
                activeWorkflow.status === "running") && (
                <div className="mb-2 flex flex-wrap items-center justify-between gap-2 rounded-[6px] border border-[var(--accent-ember)]/40 bg-[var(--bg-canvas)] px-3 py-1.5 text-[12px]">
                  <span className="text-[var(--text-primary)]">
                    Workflow {activeWorkflow.status}: {activeWorkflow.title}
                  </span>
                  <div className="flex items-center gap-1.5">
                    <button
                      type="button"
                      onClick={() =>
                        void handleInlineWorkflowAction(
                          activeWorkflow.id,
                          "pause",
                        )
                      }
                      className="rounded-[4px] border border-[var(--border-subtle)] px-2 py-0.5 text-[11px] text-[var(--text-secondary)] hover:border-[var(--accent-ember)]"
                    >
                      Pause
                    </button>
                    <button
                      type="button"
                      onClick={() =>
                        void handleInlineWorkflowAction(
                          activeWorkflow.id,
                          "cancel",
                        )
                      }
                      className="rounded-[4px] border border-[var(--status-error)]/40 px-2 py-0.5 text-[11px] text-[var(--status-error)]"
                    >
                      Cancel
                    </button>
                  </div>
                </div>
              )}
            {ambiguity && ambiguity.candidates.length > 0 && (
              <div
                role="region"
                aria-label="Resolve ambiguous mention"
                className="mb-2 flex flex-wrap items-center gap-1.5 rounded-[6px] border border-[var(--status-warn)]/40 bg-[var(--status-warn)]/10 px-3 py-2 text-[12px]"
              >
                <span className="text-[var(--status-warn)]">
                  Pick agent for {ambiguity.mentionText}:
                </span>
                {ambiguity.candidates.map((cand) => (
                  <button
                    key={cand.id}
                    type="button"
                    onClick={() => handleResolveAmbiguity(cand)}
                    className="rounded-[4px] border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-2 py-0.5 text-[11.5px] text-[var(--text-primary)] hover:border-[var(--accent-ember)]"
                  >
                    @{cand.name} ({cand.display_name})
                  </button>
                ))}
              </div>
            )}
            {sendError && (
              <div
                role="alert"
                className="mb-2 text-[12px] text-[var(--status-error)]"
              >
                {sendError}
              </div>
            )}
            {activeMentionToken && mentionOptions.length > 0 && (
              <MentionPopover
                query={activeMentionToken.query}
                agents={agents.filter(
                  (a) => !members || members.includes(a.id),
                )}
                activeIndex={Math.min(mentionIndex, mentionOptions.length - 1)}
                onSelect={handleSelectMention}
                onHoverIndex={setMentionIndex}
              />
            )}
            <div className="prism-composer">
              <Attachments
                key={selectedConversationId ?? "new"}
                prompt={prompt}
                onChange={setPrompt}
                destination={activeConv?.title ?? "Percakapan baru"}
              />
              <label htmlFor="chat-composer" className="sr-only">
                Message prompt
              </label>
              <textarea
                id="chat-composer"
                rows={2}
                value={prompt}
                onChange={(e) => {
                  setPrompt(e.target.value);
                  setMentionIndex(0);
                }}
                onKeyDown={handleKeyDown}
                placeholder="Kirim pesan atau ketik @ untuk memanggil agen..."
                className="min-w-0 flex-1 resize-none rounded-[8px] border border-[var(--border-subtle)] bg-[var(--bg-canvas)] px-3 py-2 text-[13.5px] text-[var(--text-primary)] placeholder:text-[var(--text-muted)]"
              />
              <button
                type="button"
                aria-label="Panggil agen"
                onClick={() => {
                  setPrompt((v) => v + " @");
                  document.getElementById("chat-composer")?.focus();
                }}
              >
                @
              </button>
              <AgentSelector members={members} />
              <ModelSelector />
              {activeStream ? (
                <button
                  type="button"
                  onClick={() => void handleStop()}
                  className="min-h-[40px] rounded-[6px] border border-[var(--status-error)] bg-[var(--status-error)]/15 px-4 py-2 text-[13px] font-semibold text-[var(--status-error)] hover:bg-[var(--status-error)]/25"
                >
                  Stop
                </button>
              ) : (
                <button
                  type="submit"
                  disabled={
                    !prompt.trim() ||
                    (!hasMentionSyntax(prompt) &&
                      !selectedModel &&
                      !(settings?.ai_mode && settings.ai_mode !== "local") &&
                      !agents
                        .find((a) => a.id === selectedAgentId && a.enabled)
                        ?.model_preferences.some((p) => p.model_name))
                  }
                  className="min-h-[40px] rounded-[6px] bg-[var(--accent-ember)] px-4 py-2 text-[13px] font-semibold text-[#121110] hover:bg-[var(--accent-ember-hover)]"
                >
                  <span className="sr-only">Send</span>
                  <svg
                    aria-hidden="true"
                    width="19"
                    height="19"
                    viewBox="0 0 24 24"
                  >
                    <path
                      d="M3 10L21 3L14 21L11 13Z M11 13L21 3"
                      fill="none"
                      stroke="currentColor"
                      strokeWidth="1.7"
                    />
                  </svg>
                </button>
              )}
            </div>
          </div>
        </form>
      </section>
      {showActivity && (
        <aside className="prism-activity hidden xl:block">
          <div className="activity-title">
            <h2>Aktivitas</h2>
            {activeWorkflow && (
              <button onClick={() => go(4)}>
                RUN {activeWorkflow.id.slice(0, 5)}
              </button>
            )}
          </div>
          {activeWorkflow?.tasks.map((t) => (
            <div className="task-line" data-state={t.status} key={t.id}>
              <small>
                {{
                  completed: "Selesai",
                  running: "Berjalan",
                  queued: "Antre",
                  failed: "Gagal",
                }[t.status] ?? t.status}
              </small>
              <b>{t.assigned_agent_name ?? "Agen"}</b>
              <p>{t.title}</p>
            </div>
          ))}
          {!activeWorkflow && <p>Belum ada proses aktif.</p>}
          <button onClick={() => go(4)}>Alur kerja &#8594;</button>
          <hr />
          <h2>Anggaran grup</h2>
          <progress
            aria-label="Langkah proses"
            max={activeWorkflow?.max_steps ?? activeConv?.step_limit ?? 12}
            value={activeWorkflow?.current_step ?? 0}
          />
          <p>
            {activeWorkflow?.current_step ?? 0} /{" "}
            {activeWorkflow?.max_steps ?? activeConv?.step_limit ?? 12} langkah
          </p>
          <p>
            {(usage?.input_tokens ?? 0) + (usage?.output_tokens ?? 0)} token
            tercatat
          </p>
          <hr />
          <h2>Artefak</h2>
          <button onClick={() => go(3)}>Ruang kode &#8594;</button>
        </aside>
      )}
    </div>
  );
}
