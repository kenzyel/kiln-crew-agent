import { invoke } from "@tauri-apps/api/core";
import type {
  Agent,
  AgentConfig,
  AgentModelPref,
  AgentRun,
  AgentTestResult,
  ApiErrorEnvelope,
  AppSettings,
  ApprovalExecution,
  ChatMessage,
  CloudProvider,
  CloudProviderTestResult,
  CloudProviderType,
  Conversation,
  ConversationUsage,
  DetectedTestRunner,
  FileChangeRecord,
  FileContent,
  FileSaveResponse,
  GitStatus,
  HealthResponse,
  MentionResolveResponse,
  ModelsListResponse,
  OrchestrateResponse,
  Project,
  RuntimeStatus,
  SearchMatch,
  TestConnectionResponse,
  TestRunResult,
  ToolApproval,
  ToolCall,
  TreeNode,
  UsageSummary,
  WorkflowDetail,
  WorkflowSummary,
  Workspace,
} from "../types/api";

export interface Artifact {
  repo: string;
  revision: string;
  filename: string;
  size: number;
  digest: string;
}

export interface DownloadJob {
  artifact: Artifact;
  status: string;
  received: number;
  bytes_per_second: number;
  error: string;
}

export interface BackendConfig {
  baseUrl: string;
  token: string;
}

export class ApiRequestError extends Error {
  readonly code: string;
  readonly status: number;
  readonly correlationId: string | null;
  readonly details: Record<string, unknown>;

  constructor(
    code: string,
    message: string,
    status: number,
    correlationId: string | null = null,
    details: Record<string, unknown> = {},
  ) {
    super(message);
    this.name = "ApiRequestError";
    this.code = code;
    this.status = status;
    this.correlationId = correlationId;
    this.details = details;
  }
}

let cachedConfig: BackendConfig | null = null;

export function setBackendConfigForTests(config: BackendConfig | null): void {
  cachedConfig = config;
}

export async function getBackendConfig(): Promise<BackendConfig> {
  if (cachedConfig) return cachedConfig;

  const isTauri =
    typeof window !== "undefined" &&
    "__TAURI_INTERNALS__" in (window as unknown as Record<string, unknown>);

  if (isTauri) {
    const cfg = await invoke<BackendConfig>("get_backend_config");
    cachedConfig = cfg;
    return cfg;
  }

  const baseUrl =
    (import.meta.env.VITE_API_URL as string | undefined)?.replace(/\/+$/, "") ||
    "http://127.0.0.1:8765";
  const token = (import.meta.env.VITE_API_TOKEN as string | undefined) || "dev-kiln-token";
  cachedConfig = { baseUrl, token };
  return cachedConfig;
}

export async function request<T>(
  path: string,
  options: RequestInit = {},
  authenticated = true,
): Promise<T> {
  const cfg = await getBackendConfig();
  const headers = new Headers(options.headers);
  if (!headers.has("Content-Type") && options.body) {
    headers.set("Content-Type", "application/json");
  }
  if (authenticated) {
    headers.set("X-Kiln-Token", cfg.token);
  }

  let response: Response;
  try {
    response = await fetch(`${cfg.baseUrl}${path}`, {
      ...options,
      headers,
    });
  } catch (err) {
    throw new ApiRequestError(
      "BACKEND_UNREACHABLE",
      `Cannot reach local backend at ${cfg.baseUrl}: ${err instanceof Error ? err.message : String(err)}`,
      0,
    );
  }

  if (response.status === 204) {
    return undefined as T;
  }

  const text = await response.text();
  let parsed: unknown = null;
  if (text) {
    try {
      parsed = JSON.parse(text);
    } catch {
      parsed = null;
    }
  }

  if (!response.ok) {
    const envelope = parsed as ApiErrorEnvelope | null;
    if (envelope?.error) {
      throw new ApiRequestError(
        envelope.error.code,
        envelope.error.message,
        response.status,
        envelope.error.correlation_id,
        envelope.error.details ?? {},
      );
    }
    throw new ApiRequestError(
      "HTTP_ERROR",
      `Request failed with status ${response.status}.`,
      response.status,
    );
  }

  return parsed as T;
}

export interface LocalServer {
  id?: string;
  name:string;
  endpoint:string;
  group_id:string|null;
  root:string;
  read:boolean;
  write:boolean;
  enabled:boolean;
}
export const apiClient = {
  servers:()=>request<LocalServer[]>("/api/v1/mcp"),
  saveServer:(server:LocalServer)=>request<LocalServer>("/api/v1/mcp",{method:"POST",body:JSON.stringify(server)}),
  testServer:(server:LocalServer)=>request<{name:string;ms:number}>("/api/v1/mcp/test",{method:"POST",body:JSON.stringify(server)}),
  deleteServer:(id:string)=>request<void>("/api/v1/mcp/"+encodeURIComponent(id),{method:"DELETE"}),
  device: () => request<{
    os: string; cpu: string; threads: number; free_disk: number; cpu_percent?: number;
    ram: number | null; available: number | null;
    gpus: { name: string; total: number; free: number; percent?: number | null }[];
  }>("/api/v1/system/device"),
  searchMessages: (term: string, project: string | null, signal: AbortSignal) =>
    request<{conversation: string; message: string; title: string; snippet: string}[]>(
      "/api/v1/system/search", { method: "POST", signal, body: JSON.stringify({ term, project: project || "" }) }),
  backups: () => request<{state: string | null; items: {id: string; size: number}[]}>("/api/v1/system/backups"),
  backup: () => request("/api/v1/system/backups", {method: "POST"}),
  restore: (id: string) => request("/api/v1/system/backups/" + encodeURIComponent(id) + "/restore", {method: "POST"}),
  cancelRestore: () => request("/api/v1/system/backups/pending", {method: "DELETE"}),
  getHealth: () => request<HealthResponse>("/api/v1/health", {}, false),
  getRuntimeStatus: () => request<RuntimeStatus>("/api/v1/runtime/status"),
  listWorkspaces: () => request<Workspace[]>("/api/v1/workspaces"),
  listProjects: (workspaceId?: string) =>
    request<Project[]>(
      workspaceId ? `/api/v1/projects?workspace_id=${encodeURIComponent(workspaceId)}` : "/api/v1/projects",
    ),
  createProject: (body: {
    workspace_id?: string;
    name: string;
    root_path: string;
    description?: string | null;
    local_only?: boolean;
  }) =>
    request<Project>("/api/v1/projects", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  updateProject: (
    id: string,
    body: {
      name?: string;
      root_path?: string;
      description?: string | null;
      local_only?: boolean;
    },
  ) =>
    request<Project>(`/api/v1/projects/${encodeURIComponent(id)}`, {
      method: "PATCH",
      body: JSON.stringify(body),
    }),
  deleteProject: (id: string) =>
    request<void>(`/api/v1/projects/${encodeURIComponent(id)}`, {
      method: "DELETE",
    }),
  listConversations: (projectId?: string | null) =>
    request<Conversation[]>(
      projectId
        ? `/api/v1/conversations?project_id=${encodeURIComponent(projectId)}`
        : "/api/v1/conversations",
    ),
  createConversation: (body: {
    initials?:string;description?:string;
    member_ids?: string[];
    project_id?: string | null;
    title?: string;
    default_model_provider?: string | null;
    default_model_name?: string | null;
    default_agent_id?: string | null;
  }) =>
    request<Conversation>("/api/v1/conversations", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  updateConversation: (
    id: string,
    body: {
      initials?:string;description?:string;project_id?:string|null;
      pinned?: boolean;
      archived?: boolean;
      group_memory?: string;
      step_limit?: number;
      member_ids?: string[];
      expected_updated_at?: string;
      title?: string;
      default_model_name?: string | null;
      default_model_provider?: string | null;
      default_agent_id?: string | null;
    },
  ) =>
    request<Conversation>(`/api/v1/conversations/${encodeURIComponent(id)}`, {
      method: "PATCH",
      body: JSON.stringify(body),
    }),
  deleteConversation: (id: string, version?: string) =>
    request<void>(`/api/v1/conversations/${encodeURIComponent(id)}${version ? "?expected_updated_at=" + encodeURIComponent(version) : ""}`, {
      method: "DELETE",
    }),
  listMessages: (conversationId: string) =>
    request<ChatMessage[]>(`/api/v1/conversations/${encodeURIComponent(conversationId)}/messages`),
  getConversationUsage: (conversationId: string) =>
    request<ConversationUsage>(`/api/v1/conversations/${encodeURIComponent(conversationId)}/usage`),
  cancelChatJob: (jobId: string) =>
    request<{ job_id: string; cancelled: boolean }>(
      `/api/v1/chat/jobs/${encodeURIComponent(jobId)}/cancel`,
      { method: "POST" },
    ),
  modelCard: (repo: string, revision: string) =>
    request<{ text: string }>("/api/v1/models/card?" + new URLSearchParams({ repo, revision })),
  checkModel: (name: string) => request<{
    version: string; digest: string;
    chat: { passed: boolean; ms: number };
    structured: { passed: boolean; ms: number };
    tools: { passed: boolean; ms: number };
  }>("/api/v1/models/check?" + new URLSearchParams({ name }), { method: "POST" }),
  importLocal: (file: File) => request<DownloadJob>(
    "/api/v1/models/local-file?" + new URLSearchParams({ filename: file.name }),
    { method: "POST", body: file, headers: { "Content-Type": "application/octet-stream" } },
  ),
  inspectArtifact: (repo: string, revision: string, filename: string) =>
    request<Artifact>("/api/v1/models/artifact?" + new URLSearchParams({ repo, revision, filename })),
  downloads: () => request<DownloadJob[]>("/api/v1/models/downloads"),
  download: (artifact: Artifact) => request<DownloadJob>("/api/v1/models/downloads", {
    method: "POST", body: JSON.stringify(artifact),
  }),
  transferAction: (digest: string, action: "pause" | "cancel" | "install") =>
    request<DownloadJob>(`/api/v1/models/downloads/${digest}/${action}`, { method: "POST" }),
  hubAccess: () => request<{connected: boolean}>("/api/v1/models/hub-access"),
  connectHub: (token: string) => request<{connected: boolean}>("/api/v1/models/hub-access", {
    method: "PUT", body: JSON.stringify({ token }),
  }),
  disconnectHub: () => request<{connected: boolean}>("/api/v1/models/hub-access", {method: "DELETE"}),
  searchCatalog: (query: string) => request<Array<{
    repo: string; revision: string; license: string | null; restricted: boolean; files: string[]; tags: string[]; updated: string | null; downloads: number | null;
  }>>(`/api/v1/models/catalog?q=${encodeURIComponent(query)}`),
  residentModels: (name?:string,load=false) => request<string[]>(name ?
    "/api/v1/models/resident?"+new URLSearchParams({name,load:String(load)}) :
    "/api/v1/models/resident",{method:name?"POST":"GET"}),
  listModels: () => request<ModelsListResponse>("/api/v1/models"),
  testOllamaConnection: (baseUrl: string) =>
    request<TestConnectionResponse>("/api/v1/models/test-connection", {
      method: "POST",
      body: JSON.stringify({ base_url: baseUrl }),
    }),
  getSettings: () => request<AppSettings>("/api/v1/settings"),
  patchSettings: (body: Partial<AppSettings>) =>
    request<AppSettings>("/api/v1/settings", {
      method: "PATCH",
      body: JSON.stringify(body),
    }),
  listAgents: (params?: { category?: string; enabled?: boolean; search?: string }) => {
    const qs = new URLSearchParams();
    if (params?.category) qs.set("category", params.category);
    if (params?.enabled !== undefined) qs.set("enabled", String(params.enabled));
    if (params?.search) qs.set("search", params.search);
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return request<Agent[]>(`/api/v1/agents${suffix}`);
  },
  getAgent: (id: string) => request<Agent>(`/api/v1/agents/${encodeURIComponent(id)}`),
  createAgent: (body: {
    name: string;
    display_name: string;
    category: string;
    role: string;
    description?: string | null;
    avatar_key?: string;
    system_prompt: string;
    enabled?: boolean;
    config?: AgentConfig;
    model_preferences?: AgentModelPref[];
  }) =>
    request<Agent>("/api/v1/agents", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  updateAgent: (
    id: string,
    body: Partial<{
      display_name: string;
      category: string;
      role: string;
      description: string | null;
      avatar_key: string;
      system_prompt: string;
      enabled: boolean;
      config: AgentConfig;
      model_preferences: AgentModelPref[];
    }>,
  ) =>
    request<Agent>(`/api/v1/agents/${encodeURIComponent(id)}`, {
      method: "PATCH",
      body: JSON.stringify(body),
    }),
  duplicateAgent: (id: string) =>
    request<Agent>(`/api/v1/agents/${encodeURIComponent(id)}/duplicate`, {
      method: "POST",
    }),
  resetAgent: (id: string) =>
    request<Agent>(`/api/v1/agents/${encodeURIComponent(id)}/reset`, {
      method: "POST",
    }),
  deleteAgent: (id: string) =>
    request<void>(`/api/v1/agents/${encodeURIComponent(id)}`, {
      method: "DELETE",
    }),
  listAgentRuns: (id: string, limit = 30) =>
    request<AgentRun[]>(`/api/v1/agents/${encodeURIComponent(id)}/runs?limit=${limit}`),
  testAgentPrompt: (
    id: string,
    body: { prompt: string; model_name?: string | null },
    signal?: AbortSignal,
  ) =>
    request<AgentTestResult>(`/api/v1/agents/${encodeURIComponent(id)}/test`, {
      method: "POST",
      body: JSON.stringify(body),
      signal,
    }),
  resolveMentions: (content: string) =>
    request<MentionResolveResponse>("/api/v1/mentions/resolve", {
      method: "POST",
      body: JSON.stringify({ content }),
    }),
  orchestrateConversation: (
    conversationId: string,
    body: { content: string; model_name?: string | null; client_mode?: boolean; revise_run?: string | null },
  ) =>
    request<OrchestrateResponse>(
      `/api/v1/conversations/${encodeURIComponent(conversationId)}/orchestrate`,
      {
        method: "POST",
        body: JSON.stringify({ provider: "ollama", ...body }),
      },
    ),
  listWorkflows: (params?: { project_id?: string | null; conversation_id?: string | null; status?: string | null }) => {
    const qs = new URLSearchParams();
    if (params?.project_id) qs.set("project_id", params.project_id);
    if (params?.conversation_id) qs.set("conversation_id", params.conversation_id);
    if (params?.status) qs.set("status", params.status);
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return request<WorkflowSummary[]>(`/api/v1/workflows${suffix}`);
  },
  getWorkflow: (id: string) => request<WorkflowDetail>(`/api/v1/workflows/${encodeURIComponent(id)}`),
  pauseWorkflow: (id: string) =>
    request<WorkflowDetail>(`/api/v1/workflows/${encodeURIComponent(id)}/pause`, { method: "POST" }),
  resumeWorkflow: (id: string) =>
    request<WorkflowDetail>(`/api/v1/workflows/${encodeURIComponent(id)}/resume`, { method: "POST" }),
  cancelWorkflow: (id: string) =>
    request<WorkflowDetail>(`/api/v1/workflows/${encodeURIComponent(id)}/cancel`, { method: "POST" }),
  cancelTask: (workflowId: string, taskId: string) =>
    request<WorkflowDetail>(
      `/api/v1/workflows/${encodeURIComponent(workflowId)}/tasks/${encodeURIComponent(taskId)}/cancel`,
      { method: "POST" },
    ),
  retryTask: (workflowId: string, taskId: string) =>
    request<WorkflowDetail>(
      `/api/v1/workflows/${encodeURIComponent(workflowId)}/tasks/${encodeURIComponent(taskId)}/retry`,
      { method: "POST" },
    ),
  getProjectFileTree: (projectId: string, path = "", maxDepth = 4) => {
    const qs = new URLSearchParams();
    if (path) qs.set("path", path);
    qs.set("max_depth", String(maxDepth));
    return request<TreeNode[]>(
      `/api/v1/projects/${encodeURIComponent(projectId)}/files/tree?${qs.toString()}`,
    );
  },
  readProjectFile: (projectId: string, path: string) =>
    request<FileContent>(
      `/api/v1/projects/${encodeURIComponent(projectId)}/files/content?path=${encodeURIComponent(path)}`,
    ),
  saveProjectFile: (
    projectId: string,
    body: { path: string; content: string; expected_sha256?: string | null },
  ) =>
    request<FileSaveResponse>(`/api/v1/projects/${encodeURIComponent(projectId)}/files/content`, {
      method: "PUT",
      body: JSON.stringify(body),
    }),
  searchProjectFiles: (projectId: string, q: string, regex = false) =>
    request<SearchMatch[]>(
      `/api/v1/projects/${encodeURIComponent(projectId)}/files/search?q=${encodeURIComponent(q)}&regex=${String(regex)}`,
    ),
  proposePatch: (
    projectId: string,
    body: {
      path: string;
      change_type: "create" | "modify" | "delete";
      new_content?: string | null;
      expected_sha256?: string | null;
      summary?: string | null;
    },
  ) =>
    request<ApprovalExecution>(
      `/api/v1/projects/${encodeURIComponent(projectId)}/patches/propose`,
      { method: "POST", body: JSON.stringify(body) },
    ),
  listFileChanges: (projectId: string) =>
    request<FileChangeRecord[]>(
      `/api/v1/projects/${encodeURIComponent(projectId)}/file-changes`,
    ),
  getGitStatus: (projectId: string) =>
    request<GitStatus>(`/api/v1/projects/${encodeURIComponent(projectId)}/git/status`),
  getGitDiff: (projectId: string, path?: string) =>
    request<{ diff: string }>(
      path
        ? `/api/v1/projects/${encodeURIComponent(projectId)}/git/diff?path=${encodeURIComponent(path)}`
        : `/api/v1/projects/${encodeURIComponent(projectId)}/git/diff`,
    ),
  proposeGitCheckpoint: (projectId: string, message: string) =>
    request<ApprovalExecution>(
      `/api/v1/projects/${encodeURIComponent(projectId)}/git/checkpoint/propose`,
      { method: "POST", body: JSON.stringify({ message }) },
    ),
  proposeTerminalCommand: (projectId: string, command: string, timeoutSec = 60) =>
    request<ApprovalExecution>(
      `/api/v1/projects/${encodeURIComponent(projectId)}/terminal/propose`,
      { method: "POST", body: JSON.stringify({ command, timeout_sec: timeoutSec }) },
    ),
  detectProjectTests: (projectId: string) =>
    request<DetectedTestRunner[]>(
      `/api/v1/projects/${encodeURIComponent(projectId)}/tests/detect`,
    ),
  runProjectTests: (projectId: string, runnerId: string) =>
    request<TestRunResult>(`/api/v1/projects/${encodeURIComponent(projectId)}/tests/run`, {
      method: "POST",
      body: JSON.stringify({ runner_id: runnerId }),
    }),
  listApprovals: (params?: { project_id?: string | null; status?: string | null }) => {
    const qs = new URLSearchParams();
    if (params?.project_id) qs.set("project_id", params.project_id);
    if (params?.status) qs.set("status", params.status);
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return request<ToolApproval[]>(`/api/v1/approvals${suffix}`);
  },
  approveToolAction: (approvalId: string, note?: string) =>
    request<ApprovalExecution>(`/api/v1/approvals/${encodeURIComponent(approvalId)}/approve`, {
      method: "POST",
      body: JSON.stringify({ note: note ?? null }),
    }),
  rejectToolAction: (approvalId: string, note?: string) =>
    request<ApprovalExecution>(`/api/v1/approvals/${encodeURIComponent(approvalId)}/reject`, {
      method: "POST",
      body: JSON.stringify({ note: note ?? null }),
    }),
  listToolCalls: (params?: { project_id?: string | null; status?: string | null }) => {
    const qs = new URLSearchParams();
    if (params?.project_id) qs.set("project_id", params.project_id);
    if (params?.status) qs.set("status", params.status);
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return request<ToolCall[]>(`/api/v1/tools/calls${suffix}`);
  },
  cancelToolCall: (toolCallId: string) =>
    request<ToolCall>(`/api/v1/tools/calls/${encodeURIComponent(toolCallId)}/cancel`, {
      method: "POST",
    }),
  listCloudProviders: () => request<CloudProvider[]>("/api/v1/providers"),
  createCloudProvider: (body: {
    name: string;
    display_name: string;
    provider_type: CloudProviderType;
    api_base?: string | null;
    default_model?: string | null;
    enabled?: boolean;
    api_key?: string | null;
  }) =>
    request<CloudProvider>("/api/v1/providers", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  updateCloudProvider: (
    id: string,
    body: {
      display_name?: string;
      api_base?: string | null;
      default_model?: string | null;
      enabled?: boolean;
      api_key?: string | null;
      clear_api_key?: boolean;
    },
  ) =>
    request<CloudProvider>(`/api/v1/providers/${encodeURIComponent(id)}`, {
      method: "PATCH",
      body: JSON.stringify(body),
    }),
  deleteCloudProvider: (id: string) =>
    request<void>(`/api/v1/providers/${encodeURIComponent(id)}`, { method: "DELETE" }),
  testCloudProvider: (id: string) =>
    request<CloudProviderTestResult>(`/api/v1/providers/${encodeURIComponent(id)}/test`, {
      method: "POST",
    }),
  getUsageSummary: () => request<UsageSummary>("/api/v1/usage/summary"),
};
