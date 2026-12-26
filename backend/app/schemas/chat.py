from pydantic import BaseModel, ConfigDict, Field, model_validator


class CloudConsent(BaseModel):
    provider_id: str
    model_name: str
    api_base: str | None
    provider_type: str


class ChatStreamRequest(BaseModel):
    cloud_consent: CloudConsent | None = None
    content: str | None = Field(default=None, min_length=1, max_length=64_000)
    retry_assistant_message_id: str | None = None
    agent_id: str | None = None
    update_default_agent: bool = True
    model_name: str | None = Field(default=None, min_length=1, max_length=256)
    provider: str = Field(default="ollama", min_length=1, max_length=64)
    temperature: float | None = Field(default=None, ge=0.0, le=2.0)

    @model_validator(mode="after")
    def validate_turn_mode(self) -> "ChatStreamRequest":
        if not self.content and not self.retry_assistant_message_id:
            raise ValueError("Either content or retry_assistant_message_id must be provided.")
        if self.content and self.retry_assistant_message_id:
            raise ValueError("Provide either content or retry_assistant_message_id, not both.")
        return self


class CancelJobOut(BaseModel):
    job_id: str
    cancelled: bool


class UsageRecordOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    message_id: str | None
    conversation_id: str | None
    agent_run_id: str | None = None
    provider: str
    model_name: str
    input_tokens: int | None
    output_tokens: int | None
    cached_tokens: int | None
    cost_amount: float | None
    cost_currency: str | None
    latency_ms: int | None
    status: str
    routing_mode: str | None = None
    routing_reason: str | None = None
    fallback_used: bool = False
    cost_is_estimated: bool = False
    created_at: str


class UsageTotalsOut(BaseModel):
    input_tokens: int | None
    output_tokens: int | None
    latency_ms: int | None
    request_count: int


class ConversationUsageOut(BaseModel):
    conversation_id: str
    totals: UsageTotalsOut
    records: list[UsageRecordOut]
