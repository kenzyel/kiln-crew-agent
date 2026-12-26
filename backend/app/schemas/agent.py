from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

AgentCategory = Literal[
    "management_planning",
    "development",
    "quality_assurance",
    "security",
    "design_creative",
    "research_documentation",
    "custom",
]


class ContextPolicySchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    max_history_messages: int = Field(default=20, ge=1, le=40)
    max_context_tokens: int = Field(default=4096, ge=512, le=32768)


class MemoryPolicySchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool = False
    scope: Literal["conversation", "project"] = "conversation"


class ToolPermissionsSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    read_files: bool = True
    write_files: bool = False
    run_terminal: bool = False
    git_read: bool = True
    git_write: bool = False
    run_tests: bool = False


class WorkspacePermissionsSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scope: Literal["selected_project_only"] = "selected_project_only"


class AgentConfigSchema(BaseModel):
    model_config = ConfigDict(extra="forbid")

    temperature: float = Field(default=0.3, ge=0.0, le=2.0)
    context_policy: ContextPolicySchema = Field(default_factory=ContextPolicySchema)
    memory_policy: MemoryPolicySchema = Field(default_factory=MemoryPolicySchema)
    tool_permissions: ToolPermissionsSchema = Field(default_factory=ToolPermissionsSchema)
    workspace_permissions: WorkspacePermissionsSchema = Field(
        default_factory=WorkspacePermissionsSchema
    )
    resource_class: Literal["light", "standard", "heavy"] = "standard"


class AgentModelPrefIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    priority: int = Field(default=1, ge=1, le=2)
    provider: Literal["ollama"] = "ollama"
    model_name: str | None = Field(default=None, max_length=256)


class AgentModelPrefOut(BaseModel):
    priority: int
    provider: str
    model_name: str | None


class AgentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=2, max_length=80, pattern=r"^[a-z0-9][a-z0-9_-]*$")
    display_name: str = Field(min_length=1, max_length=120)
    category: AgentCategory = "custom"
    role: str = Field(min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=1000)
    avatar_key: str = Field(default="AG", min_length=1, max_length=4)
    system_prompt: str = Field(min_length=1, max_length=16000)
    enabled: bool = True
    config: AgentConfigSchema = Field(default_factory=AgentConfigSchema)
    model_preferences: list[AgentModelPrefIn] = Field(default_factory=list)


class AgentUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    display_name: str | None = Field(default=None, min_length=1, max_length=120)
    category: AgentCategory | None = None
    role: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=1000)
    avatar_key: str | None = Field(default=None, min_length=1, max_length=4)
    system_prompt: str | None = Field(default=None, min_length=1, max_length=16000)
    enabled: bool | None = None
    config: AgentConfigSchema | None = None
    model_preferences: list[AgentModelPrefIn] | None = None


class AgentOut(BaseModel):
    id: str
    name: str
    display_name: str
    category: str
    role: str
    description: str | None
    avatar_key: str
    system_prompt: str
    prompt_version: int
    is_builtin: bool
    enabled: bool
    config: AgentConfigSchema
    model_preferences: list[AgentModelPrefOut]
    live_status: str
    total_runs: int
    last_run_at: str | None
    created_at: str
    updated_at: str


class AgentRunOut(BaseModel):
    id: str
    agent_id: str
    conversation_id: str | None
    message_id: str | None
    run_type: str
    status: str
    model_provider: str | None
    model_name: str | None
    input_tokens: int | None
    output_tokens: int | None
    latency_ms: int | None
    error: dict[str, Any] | None
    started_at: str | None
    finished_at: str | None
    created_at: str


class AgentTestRequest(BaseModel):
    temperature: float | None = Field(None,ge=0,le=2)
    context_limit: int | None = Field(None,ge=512,le=32768)
    model_config = ConfigDict(extra="forbid")

    prompt: str = Field(min_length=1, max_length=16000)
    model_name: str | None = Field(default=None, max_length=256)


class AgentTestOut(BaseModel):
    run_id: str
    agent_id: str
    status: str
    content: str
    model_name: str
    input_tokens: int | None
    output_tokens: int | None
    latency_ms: int | None
    error: str | None
