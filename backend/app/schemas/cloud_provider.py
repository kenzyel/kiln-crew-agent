from typing import Literal

from pydantic import BaseModel, Field, SecretStr

ProviderType = Literal["openai", "anthropic", "gemini", "openrouter", "openai_compatible"]


class CloudProviderCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=64, pattern=r"^[a-z0-9][a-z0-9_-]*$")
    display_name: str = Field(..., min_length=1, max_length=120)
    provider_type: ProviderType
    api_base: str | None = Field(default=None, max_length=512)
    default_model: str | None = Field(default=None, max_length=160)
    enabled: bool = True
    api_key: SecretStr | None = Field(default=None)


class CloudProviderUpdate(BaseModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=120)
    api_base: str | None = Field(default=None, max_length=512)
    default_model: str | None = Field(default=None, max_length=160)
    enabled: bool | None = None
    api_key: SecretStr | None = Field(default=None)
    clear_api_key: bool = False


class CloudProviderOut(BaseModel):
    id: str
    name: str
    display_name: str
    provider_type: str
    api_base: str | None
    default_model: str | None
    enabled: bool
    has_api_key: bool
    key_hint: str | None
    created_at: str
    updated_at: str


class CloudProviderTestOut(BaseModel):
    connected: bool
    latency_ms: int | None
    error: str | None


class UsageBreakdownItem(BaseModel):
    provider: str
    model_name: str
    request_count: int
    input_tokens: int | None
    output_tokens: int | None
    cost_amount: float | None
    cost_currency: str | None


class UsageSummaryOut(BaseModel):
    month_label: str
    ai_mode: str
    allow_cloud_fallback: bool
    monthly_budget_usd: float | None
    current_month_cloud_spend_usd: float
    unpriced_cloud_requests: int = 0
    total_requests: int
    fallback_count: int
    breakdown: list[UsageBreakdownItem]
