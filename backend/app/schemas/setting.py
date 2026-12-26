from typing import Literal

from pydantic import BaseModel, Field


class SettingsOut(BaseModel):
    coding_model: str | None = None
    allow_cloud_code: bool = False
    agent_mode: Literal["local","cloud"] | None = None
    context_limit: int = 32768
    ollama_base_url: str
    allow_remote_ollama: bool
    default_model: str | None
    resource_mode: Literal["conservative", "balanced", "performance"]
    max_local_concurrency: int
    ai_mode: Literal["local", "hybrid", "cloud"] = "local"
    allow_cloud_fallback: bool = False
    monthly_budget_usd: float | None = None
    cloud_max_concurrency: int = 3


class SettingsPatch(BaseModel):
    coding_model: str | None = Field(None,max_length=256)
    allow_cloud_code: bool | None = None
    agent_mode: Literal["local","cloud"] | None = None
    context_limit: int | None = Field(None, ge=512, le=32768)
    ollama_base_url: str | None = None
    allow_remote_ollama: bool | None = None
    default_model: str | None = None
    resource_mode: Literal["conservative", "balanced", "performance"] | None = None
    max_local_concurrency: int | None = Field(default=None, ge=1, le=4)
    ai_mode: Literal["local", "hybrid", "cloud"] | None = None
    allow_cloud_fallback: bool | None = None
    monthly_budget_usd: float | None = Field(default=None, ge=0.0, le=100_000.0)
    cloud_max_concurrency: int | None = Field(default=None, ge=1, le=16)
