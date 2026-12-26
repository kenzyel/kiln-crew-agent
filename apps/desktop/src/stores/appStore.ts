import { create } from "zustand";
import type {
  Agent,
  AppSettings,
  ChatMessage,
  Conversation,
  ConversationUsage,
  ModelsListResponse,
  Project,
  RuntimeStatus,
  ToolApproval,
  WorkflowDetail,
  Workspace,
} from "../types/api";

export type NavView =
  | "chat"
  | "projects"
  | "workspace"
  | "agents"
  | "tasks"
  | "models"
  | "integrations"
  | "monitor"
  | "personalization"
  | "settings";

export interface LiveTaskTokenStream {
  workflowId: string;
  taskId: string;
  taskKey: string;
  taskTitle: string;
  agentId: string | null;
  agentName: string;
  agentRole: string;
  agentAvatar: string;
  content: string;
}

export interface ActiveStreamState {
  jobId: string;
  messageId: string;
  modelName: string;
  agentId?: string | null;
  agentName?: string | null;
  agentRole?: string | null;
  agentAvatar?: string | null;
  phase: "queued" | "streaming";
  queuePosition: number;
  content: string;
}

interface AppStoreState {
  activeView: NavView;
  inspectorOpen: boolean;
  workspaces: Workspace[];
  projects: Project[];
  selectedProjectId: string | null;
  conversations: Conversation[];
  selectedConversationId: string | null;
  messagesByConversation: Record<string, ChatMessage[]>;
  usageByConversation: Record<string, ConversationUsage>;
  modelsState: ModelsListResponse | null;
  selectedModel: string;
  draftsByConversation: Record<string, string>;
  modelByConversation: Record<string, string>;
  setDraft: (conversationId: string | null, draft: string) => void;
  agents: Agent[];
  selectedAgentId: string | null;
  settings: AppSettings | null;
  runtimeStatus: RuntimeStatus | null;
  activeStreamsByConversation: Record<string, ActiveStreamState>;
  workflowsById: Record<string, WorkflowDetail>;
  activeWorkflowIdByConversation: Record<string, string>;
  liveTaskStreamsByWorkflow: Record<string, Record<string, LiveTaskTokenStream>>;
  selectedWorkflowId: string | null;
  selectedTaskId: string | null;
  pendingApprovals: ToolApproval[];
  approvalsVersion: number;

  setActiveView: (view: NavView) => void;
  toggleInspector: () => void;
  setWorkspaces: (workspaces: Workspace[]) => void;
  setProjects: (projects: Project[]) => void;
  setSelectedProjectId: (projectId: string | null) => void;
  setConversations: (conversations: Conversation[]) => void;
  setSelectedConversationId: (conversationId: string | null) => void;
  setMessages: (conversationId: string, messages: ChatMessage[]) => void;
  setUsage: (conversationId: string, usage: ConversationUsage) => void;
  setModelsState: (modelsState: ModelsListResponse) => void;
  setSelectedModel: (modelName: string) => void;
  setAgents: (agents: Agent[]) => void;
  setSelectedAgentId: (agentId: string | null) => void;
  setSettings: (settings: AppSettings) => void;
  setRuntimeStatus: (status: RuntimeStatus) => void;
  setActiveStream: (conversationId: string, stream: ActiveStreamState | null) => void;
  appendStreamToken: (conversationId: string, delta: string) => void;
  upsertWorkflow: (workflow: WorkflowDetail) => void;
  setActiveWorkflowForConversation: (conversationId: string, workflowId: string | null) => void;
  appendTaskToken: (
    workflowId: string,
    taskId: string,
    meta: Omit<LiveTaskTokenStream, "content">,
    delta: string,
  ) => void;
  clearTaskTokenStream: (workflowId: string, taskId?: string) => void;
  setSelectedWorkflowId: (workflowId: string | null) => void;
  setSelectedTaskId: (taskId: string | null) => void;
  setPendingApprovals: (approvals: ToolApproval[]) => void;
  bumpApprovalsVersion: () => void;
}

export const useAppStore = create<AppStoreState>((set) => ({
  activeView: "chat",
  inspectorOpen: window.localStorage?.getItem("kiln.inspector") !== "hidden",
  workspaces: [],
  projects: [],
  selectedProjectId: null,
  conversations: [],
  selectedConversationId: null,
  messagesByConversation: {},
  usageByConversation: {},
  modelsState: null,
  selectedModel: "",
  draftsByConversation: {},
  modelByConversation: {},
  setDraft: (conversationId, draft) => set((s) => ({
    draftsByConversation: { ...s.draftsByConversation, [conversationId ?? "new"]: draft },
  })),
  agents: [],
  selectedAgentId: null,
  settings: null,
  runtimeStatus: null,
  activeStreamsByConversation: {},
  workflowsById: {},
  activeWorkflowIdByConversation: {},
  liveTaskStreamsByWorkflow: {},
  selectedWorkflowId: null,
  selectedTaskId: null,
  pendingApprovals: [],
  approvalsVersion: 0,

  setActiveView: (activeView) => set({ activeView }),
  toggleInspector: () => set((s) => {
    if (window.innerWidth >= 1100) window.localStorage?.setItem("kiln.inspector", s.inspectorOpen ? "hidden" : "open");
    return { inspectorOpen: !s.inspectorOpen };
  }),
  setWorkspaces: (workspaces) => set({ workspaces }),
  setProjects: (projects) => set({ projects }),
  setSelectedProjectId: (selectedProjectId) => set({ selectedProjectId }),
  setConversations: (conversations) => set({ conversations }),
  setSelectedConversationId: (selectedConversationId) => set((s) => {
    const conversation = s.conversations.find((c) => c.id === selectedConversationId);
    return {
      selectedConversationId,
      selectedModel: (selectedConversationId && s.modelByConversation[selectedConversationId]) ||
        conversation?.default_model_name || s.settings?.default_model ||
        s.modelsState?.models[0]?.name || "",
      selectedAgentId: conversation?.default_agent_id ?? null,
    };
  }),
  setMessages: (conversationId, messages) =>
    set((s) => ({
      messagesByConversation: { ...s.messagesByConversation, [conversationId]: messages },
    })),
  setUsage: (conversationId, usage) =>
    set((s) => ({
      usageByConversation: { ...s.usageByConversation, [conversationId]: usage },
    })),
  setModelsState: (modelsState) =>
    set((s) => {
      const nextModel =
        s.selectedModel ||
        s.settings?.default_model ||
        (modelsState.models.length > 0 ? modelsState.models[0].name : "");
      return { modelsState, selectedModel: nextModel };
    }),
  setSelectedModel: (selectedModel) => set((s) => ({
    selectedModel,
    modelByConversation: s.selectedConversationId
      ? { ...s.modelByConversation, [s.selectedConversationId]: selectedModel }
      : s.modelByConversation,
  })),
  setAgents: (agents) => set({ agents }),
  setSelectedAgentId: (selectedAgentId) => set({ selectedAgentId }),
  setSettings: (settings) =>
    set((s) => ({
      settings,
      selectedModel: s.selectedModel || settings.default_model || "",
    })),
  setRuntimeStatus: (runtimeStatus) => set({ runtimeStatus }),
  setActiveStream: (conversationId, stream) =>
    set((s) => {
      const next = { ...s.activeStreamsByConversation };
      if (stream === null) {
        delete next[conversationId];
      } else {
        next[conversationId] = stream;
      }
      return { activeStreamsByConversation: next };
    }),
  appendStreamToken: (conversationId, delta) =>
    set((s) => {
      const current = s.activeStreamsByConversation[conversationId];
      if (!current) return s;
      return {
        activeStreamsByConversation: {
          ...s.activeStreamsByConversation,
          [conversationId]: { ...current, content: current.content + delta },
        },
      };
    }),
  upsertWorkflow: (workflow) =>
    set((s) => {
      const existingActiveId = s.activeWorkflowIdByConversation[workflow.conversation_id];
      const existingActive = existingActiveId ? s.workflowsById[existingActiveId] : undefined;
      const incomingIsActive = workflow.status === "planning" || workflow.status === "running";
      const existingIsActive =
        existingActive?.status === "planning" || existingActive?.status === "running";
      const shouldSetActive =
        !existingActive ||
        existingActive.id === workflow.id ||
        incomingIsActive ||
        (!existingIsActive && workflow.created_at >= existingActive.created_at);

      return {
        workflowsById: { ...s.workflowsById, [workflow.id]: workflow },
        activeWorkflowIdByConversation: shouldSetActive
          ? { ...s.activeWorkflowIdByConversation, [workflow.conversation_id]: workflow.id }
          : s.activeWorkflowIdByConversation,
      };
    }),
  setActiveWorkflowForConversation: (conversationId, workflowId) =>
    set((s) => {
      const next = { ...s.activeWorkflowIdByConversation };
      if (workflowId === null) {
        delete next[conversationId];
      } else {
        next[conversationId] = workflowId;
      }
      return { activeWorkflowIdByConversation: next };
    }),
  appendTaskToken: (workflowId, taskId, meta, delta) =>
    set((s) => {
      const wfMap = s.liveTaskStreamsByWorkflow[workflowId] ?? {};
      const existing = wfMap[taskId];
      return {
        liveTaskStreamsByWorkflow: {
          ...s.liveTaskStreamsByWorkflow,
          [workflowId]: {
            ...wfMap,
            [taskId]: existing
              ? { ...existing, content: existing.content + delta }
              : { ...meta, content: delta },
          },
        },
      };
    }),
  clearTaskTokenStream: (workflowId, taskId) =>
    set((s) => {
      const wfMap = s.liveTaskStreamsByWorkflow[workflowId];
      if (!wfMap) return s;
      if (!taskId) {
        const next = { ...s.liveTaskStreamsByWorkflow };
        delete next[workflowId];
        return { liveTaskStreamsByWorkflow: next };
      }
      const nextWfMap = { ...wfMap };
      delete nextWfMap[taskId];
      return {
        liveTaskStreamsByWorkflow: {
          ...s.liveTaskStreamsByWorkflow,
          [workflowId]: nextWfMap,
        },
      };
    }),
  setSelectedWorkflowId: (selectedWorkflowId) => set({ selectedWorkflowId }),
  setSelectedTaskId: (selectedTaskId) => set({ selectedTaskId }),
  setPendingApprovals: (pendingApprovals) => set({ pendingApprovals }),
  bumpApprovalsVersion: () => set((s) => ({ approvalsVersion: s.approvalsVersion + 1 })),
}));
