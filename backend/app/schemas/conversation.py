from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class GroupPolicy(BaseModel):
    model_config = ConfigDict(extra="forbid")
    mode: Literal["local", "cloud", "hybrid"] | None = None
    read_files: bool = True
    context_source: Literal["recent", "fts5"] = "recent"
    history_days: Literal[0, 7, 30] = 0
    models: dict[str, str] = Field(default_factory=dict, max_length=200)
    agent_limit: int = Field(30, ge=1, le=200)
    retries: int = Field(1, ge=0, le=5)
    revisions: int = Field(1, ge=0, le=3)
    timeout: int = Field(120, ge=5, le=1800)
    cloud_budget: float | None = Field(None, ge=0, le=100000)


class ConversationCreate(BaseModel):
    policy: GroupPolicy = Field(default_factory=GroupPolicy)
    step_limit: int = Field(default=12, ge=1, le=48)
    memory_enabled: bool = True
    context_limit: int | None = Field(default=None, ge=512, le=32768)
    initials: str = Field(default="", max_length=8)
    description: str = Field(default="", max_length=500)
    member_ids: list[str] | None = Field(default=None, min_length=1, max_length=200)
    project_id: str | None = None
    title: str = Field(default="New Conversation", min_length=1, max_length=200)
    default_model_provider: str | None = None
    default_model_name: str | None = None
    default_agent_id: str | None = None


class ConversationUpdate(BaseModel):
    policy: GroupPolicy | None = None
    memory_enabled: bool | None = None
    context_limit: int | None = Field(default=None, ge=512, le=32768)
    initials: str | None = Field(default=None, max_length=8)
    description: str | None = Field(default=None, max_length=500)
    group_memory: str | None = Field(default=None, max_length=2000)
    step_limit: int | None = Field(default=None, ge=1, le=48)
    pinned: bool | None = None
    archived: bool | None = None
    member_ids: list[str] | None = Field(default=None, min_length=1, max_length=200)
    expected_updated_at: str | None = None
    title: str | None = Field(default=None, min_length=1, max_length=200)
    project_id: str | None = None
    default_model_provider: str | None = None
    default_model_name: str | None = None
    default_agent_id: str | None = None


class ConversationOut(BaseModel):
    policy: GroupPolicy = Field(default_factory=GroupPolicy)
    model_config = ConfigDict(from_attributes=True)
    memory_enabled: bool = True
    context_limit: int | None = Field(default=None, ge=512, le=32768)
    initials: str = ""
    description: str = ""
    last_message: str | None = None

    id: str
    project_id: str | None
    title: str
    conversation_type: str
    group_memory: str
    step_limit: int
    pinned: bool
    archived: bool
    member_ids: list[str] | None = None
    default_model_provider: str | None
    default_model_name: str | None
    default_agent_id: str | None = None
    created_at: str
    updated_at: str
