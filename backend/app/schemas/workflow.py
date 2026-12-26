from typing import Any, Literal

from pydantic import BaseModel, Field

from app.schemas.message import MessageOut


class MentionResolveRequest(BaseModel):
    content: str = Field(..., min_length=1, max_length=64_000)


class ResolvedMentionOut(BaseModel):
    mention_text: str
    mention_type: Literal["all", "agent"]
    agent_id: str | None = None
    agent_name: str | None = None
    agent_display_name: str | None = None


class MentionResolveOut(BaseModel):
    routing_mode: Literal["none", "single_agent", "direct_mentions", "manager_orchestrated"]
    has_all: bool
    target_agent_ids: list[str]
    mentions: list[ResolvedMentionOut]


class OrchestrateRequest(BaseModel):
    client_mode: bool = False
    revise_run: str | None = None
    content: str = Field(..., min_length=1, max_length=64_000)
    model_name: str | None = Field(default=None, min_length=1, max_length=256)
    provider: Literal["ollama"] = "ollama"


class TaskOut(BaseModel):
    id: str
    workflow_id: str
    project_id: str | None
    task_key: str
    title: str
    description: str
    acceptance_criteria: list[str]
    assigned_agent_id: str | None
    assigned_agent_name: str | None = None
    assigned_agent_role: str | None = None
    status: str
    priority: int
    depends_on_task_ids: list[str]
    output_summary: str | None
    output_message_id: str | None
    output_artifact: dict[str, Any] | None = None
    retry_count: int
    retry_limit: int
    timeout_sec: int
    error: str | None = None
    started_at: str | None
    finished_at: str | None
    created_at: str
    updated_at: str


class AgentMessageOut(BaseModel):
    id: str
    workflow_id: str
    conversation_id: str
    task_id: str | None
    sender_agent_id: str | None
    sender_agent_name: str | None = None
    sender_run_id: str | None
    recipient_agent_id: str | None
    recipient_label: str
    recipient_type: str
    message_type: str
    payload: dict[str, Any]
    created_at: str


class WorkflowCheckpointOut(BaseModel):
    id: str
    step_number: int
    node_name: str
    created_at: str


class WorkflowSummaryOut(BaseModel):
    id: str
    project_id: str | None
    conversation_id: str
    trigger_message_id: str | None
    manager_agent_id: str | None
    mode: str
    title: str
    goal: str
    status: str
    final_report_message_id: str | None
    max_steps: int
    current_step: int
    task_counts: dict[str, int]
    error: str | None = None
    started_at: str | None
    finished_at: str | None
    created_at: str
    updated_at: str


class WorkflowDetailOut(WorkflowSummaryOut):
    plan: dict[str, Any] | None = None
    tasks: list[TaskOut] = Field(default_factory=list)
    agent_messages: list[AgentMessageOut] = Field(default_factory=list)
    latest_checkpoint: WorkflowCheckpointOut | None = None


class OrchestrateOut(BaseModel):
    routing_mode: Literal["none", "single_agent", "direct_mentions", "manager_orchestrated"]
    target_agent_id: str | None = None
    workflow: WorkflowDetailOut | None = None
    user_message: MessageOut | None = None
