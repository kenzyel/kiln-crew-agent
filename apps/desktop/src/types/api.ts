export interface ApiErrorEnvelope {
  error: {
    code: string;
    message: string;
    correlation_id: string;
    details: Record<string, unknown>;
  };
}

export interface HealthResponse {
  status: string;
  version: string;
}

export interface Workspace {
  id: string;
  name: string;
  created_at: string;
  updated_at: string;
}

export interface Project {
  id: string;
  workspace_id: string;
  name: string;
  root_path: string;
  description: string | null;
  local_only?: boolean;
  created_at: string;
  updated_at: string;
}

export interface Conversation {
  initials?:string;description?:string;
  last_message?: string | null;
  id: string;
  project_id: string | null;
  title: string;
  conversation_type: string;
  pinned?: boolean;
  archived?: boolean;
  group_memory?: string;
  step_limit?: number;
  member_ids?: string[] | null;
  default_model_provider: string | null;
  default_model_name: string | null;
  default_agent_id?: string | null;
  created_at: string;
  updated_at: string;
}

export interface ChatMessage {
  id: string;
  conversation_id: string;
  sender_type: "user" | "assistant" | "system";
  sender_id: string | null;
  content: string;
  message_type: "text" | "error";
  status: "completed" | "streaming" | "cancelled" | "failed";
  metadata: Record<string, unknown>;
  created_at: string;
}

export interface ModelItem {
  name: string;
  size_bytes: number | null;
  parameter_size: string | null;
  quantization_level: string | null;
  modified_at: string | null;
}

export interface ModelsListResponse {
  provider: string;
  connected: boolean;
  base_url: string;
  models: ModelItem[];
  error: string | null;
}

export interface TestConnectionResponse {
  connected: boolean;
  base_url: string;
  error: string | null;
}

export interface AppSettings {
  ollama_base_url: string;
  allow_remote_ollama: boolean;
  default_model: string | null;
  resource_mode: "conservative" | "balanced" | "performance";
  max_local_concurrency: number;
  ai_mode?: "local" | "hybrid" | "cloud";
  allow_cloud_fallback?: boolean;
  monthly_budget_usd?: number | null;
  cloud_max_concurrency?: number;
}

export interface ActiveJobInfo {
  job_id: string;
  conversation_id: string | null;
  model_name: string;
  started_at: string;
  elapsed_ms: number;
  agent_id?: string | null;
  agent_name?: string | null;
}

export interface QueuedJobInfo {
  job_id: string;
  conversation_id: string | null;
  model_name: string;
  position: number;
  agent_id?: string | null;
  agent_name?: string | null;
}

export interface RuntimeStatus {
  db_ok: boolean;
  ollama: {
    connected: boolean;
    base_url: string;
    error: string | null;
  };
  scheduler: {
    max_local_concurrency: number;
    active_job: ActiveJobInfo | null;
    queued_jobs: QueuedJobInfo[];
  };
}

export interface UsageRecord {
  id: string;
  message_id: string | null;
  conversation_id: string | null;
  agent_run_id?: string | null;
  provider: string;
  model_name: string;
  input_tokens: number | null;
  output_tokens: number | null;
  cached_tokens: number | null;
  cost_amount: number | null;
  cost_currency: string | null;
  latency_ms: number | null;
  status: string;
  created_at: string;
}

export interface ConversationUsage {
  conversation_id: string;
  totals: {
    input_tokens: number | null;
    output_tokens: number | null;
    latency_ms: number | null;
    request_count: number;
  };
  records: UsageRecord[];
}

export type AgentCategory =
  | "management_planning"
  | "development"
  | "quality_assurance"
  | "security"
  | "design_creative"
  | "research_documentation"
  | "custom";

export interface AgentConfig {
  temperature: number;
  context_policy: {
    max_history_messages: number;
    max_context_tokens: number;
  };
  memory_policy: {
    enabled: boolean;
    scope: "conversation" | "project";
  };
  tool_permissions: {
    read_files: boolean;
    write_files: boolean;
    run_terminal: boolean;
    git_read: boolean;
    git_write: boolean;
    run_tests: boolean;
  };
  workspace_permissions: {
    scope: "selected_project_only";
  };
  resource_class: "light" | "standard" | "heavy";
}

export interface AgentModelPref {
  priority: number;
  provider: string;
  model_name: string | null;
}

export interface Agent {
  id: string;
  name: string;
  display_name: string;
  category: AgentCategory;
  role: string;
  description: string | null;
  avatar_key: string;
  system_prompt: string;
  prompt_version: number;
  is_builtin: boolean;
  enabled: boolean;
  config: AgentConfig;
  model_preferences: AgentModelPref[];
  live_status: string;
  total_runs: number;
  last_run_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface AgentRun {
  id: string;
  agent_id: string;
  conversation_id: string | null;
  message_id: string | null;
  run_type: string;
  status: string;
  model_provider: string | null;
  model_name: string | null;
  input_tokens: number | null;
  output_tokens: number | null;
  latency_ms: number | null;
  error: Record<string, unknown> | null;
  started_at: string | null;
  finished_at: string | null;
  created_at: string;
}

export interface AgentTestResult {
  run_id: string;
  agent_id: string;
  status: string;
  content: string;
  model_name: string;
  input_tokens: number | null;
  output_tokens: number | null;
  latency_ms: number | null;
  error: string | null;
}

export interface MentionCandidate {
  id: string;
  name: string;
  display_name: string;
  role: string;
}

export interface ResolvedMention {
  mention_text: string;
  mention_type: "all" | "agent";
  agent_id: string | null;
  agent_name: string | null;
  agent_display_name: string | null;
}

export interface MentionResolveResponse {
  routing_mode: "none" | "single_agent" | "direct_mentions" | "manager_orchestrated";
  has_all: boolean;
  target_agent_ids: string[];
  mentions: ResolvedMention[];
}

export interface WorkflowTask {
  id: string;
  workflow_id: string;
  project_id: string | null;
  task_key: string;
  title: string;
  description: string;
  acceptance_criteria: string[];
  assigned_agent_id: string | null;
  assigned_agent_name: string | null;
  assigned_agent_role: string | null;
  status: string;
  priority: number;
  depends_on_task_ids: string[];
  output_summary: string | null;
  output_message_id: string | null;
  output_artifact: Record<string, unknown> | null;
  retry_count: number;
  retry_limit: number;
  timeout_sec: number;
  error: string | null;
  started_at: string | null;
  finished_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface AgentMessageItem {
  id: string;
  workflow_id: string;
  conversation_id: string;
  task_id: string | null;
  sender_agent_id: string | null;
  sender_agent_name: string | null;
  sender_run_id: string | null;
  recipient_agent_id: string | null;
  recipient_label: string;
  recipient_type: string;
  message_type: string;
  payload: Record<string, unknown>;
  created_at: string;
}

export interface WorkflowCheckpointInfo {
  id: string;
  step_number: number;
  node_name: string;
  created_at: string;
}

export interface WorkflowSummary {
  id: string;
  project_id: string | null;
  conversation_id: string;
  trigger_message_id: string | null;
  manager_agent_id: string | null;
  mode: string;
  title: string;
  goal: string;
  status: string;
  final_report_message_id: string | null;
  max_steps: number;
  current_step: number;
  task_counts: Record<string, number>;
  error: string | null;
  started_at: string | null;
  finished_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface WorkflowDetail extends WorkflowSummary {
  plan: Record<string, unknown> | null;
  tasks: WorkflowTask[];
  agent_messages: AgentMessageItem[];
  latest_checkpoint: WorkflowCheckpointInfo | null;
}

export interface OrchestrateResponse {
  routing_mode: "none" | "single_agent" | "direct_mentions" | "manager_orchestrated";
  target_agent_id: string | null;
  workflow: WorkflowDetail | null;
  user_message: ChatMessage | null;
}

export interface TreeNode {
  name: string;
  relative_path: string;
  kind: "dir" | "file";
  size_bytes: number | null;
  children: TreeNode[] | null;
}

export interface FileContent {
  relative_path: string;
  content: string;
  sha256: string;
  size_bytes: number;
  modified_at: string;
}

export interface FileSaveResponse {
  relative_path: string;
  sha256: string;
  bytes_written: number;
  change_type: string;
  file_change_id: string;
}

export interface SearchMatch {
  relative_path: string;
  line_number: number;
  line_text: string;
}

export interface GitChangedFile {
  status: string;
  path: string;
}

export interface GitStatus {
  is_git_repo: boolean;
  branch: string | null;
  is_clean: boolean;
  changed_files: GitChangedFile[];
}

export interface DetectedTestRunner {
  id: string;
  framework: string;
  label: string;
  command: string;
  cwd_rel: string;
}

export interface TestRunResult {
  tool_call_id: string;
  runner_id: string;
  command: string;
  status: "passed" | "failed" | "cancelled";
  exit_code: number | null;
  duration_ms: number;
  stdout: string;
  stderr: string;
  truncated: boolean;
}

export interface ToolCall {
  id: string;
  project_id: string | null;
  workflow_id: string | null;
  task_id: string | null;
  agent_run_id: string | null;
  agent_id: string | null;
  tool_name: string;
  status: string;
  input: Record<string, unknown>;
  output: Record<string, unknown> | null;
  error: string | null;
  exit_code: number | null;
  duration_ms: number | null;
  started_at: string | null;
  finished_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface ToolApproval {
  id: string;
  tool_call_id: string;
  project_id: string | null;
  action_type: string;
  summary: string;
  preview_text: string;
  risk_level: string;
  status: string;
  decision_note: string | null;
  decided_at: string | null;
  created_at: string;
}

export interface ApprovalExecution {
  approval: ToolApproval;
  tool_call: ToolCall;
}

export interface FileChangeRecord {
  id: string;
  project_id: string;
  tool_call_id: string | null;
  relative_path: string;
  change_type: string;
  source: string;
  diff_text: string;
  before_sha256: string | null;
  after_sha256: string | null;
  bytes_written: number;
  created_at: string;
}

export type CloudProviderType =
  | "openai"
  | "anthropic"
  | "gemini"
  | "openrouter"
  | "openai_compatible";

export interface CloudProvider {
  id: string;
  name: string;
  display_name: string;
  provider_type: CloudProviderType;
  api_base: string | null;
  default_model: string | null;
  enabled: boolean;
  has_api_key: boolean;
  key_hint: string | null;
  created_at: string;
  updated_at: string;
}

export interface CloudProviderTestResult {
  connected: boolean;
  latency_ms: number | null;
  error: string | null;
}

export interface UsageBreakdownItem {
  provider: string;
  model_name: string;
  request_count: number;
  input_tokens: number | null;
  output_tokens: number | null;
  cost_amount: number | null;
  cost_currency: string | null;
}

export interface UsageSummary {
  month_label: string;
  ai_mode: string;
  allow_cloud_fallback: boolean;
  monthly_budget_usd: number | null;
  current_month_cloud_spend_usd: number;
  unpriced_cloud_requests?: number;
  total_requests: number;
  fallback_count: number;
  breakdown: UsageBreakdownItem[];
}
