from pydantic import BaseModel


class OllamaRuntimeOut(BaseModel):
    connected: bool
    base_url: str
    error: str | None = None


class ActiveJobOut(BaseModel):
    job_id: str
    conversation_id: str | None
    model_name: str
    started_at: str
    elapsed_ms: int
    agent_id: str | None = None
    agent_name: str | None = None


class QueuedJobOut(BaseModel):
    job_id: str
    conversation_id: str | None
    model_name: str
    position: int
    agent_id: str | None = None
    agent_name: str | None = None


class SchedulerRuntimeOut(BaseModel):
    max_local_concurrency: int
    active_job: ActiveJobOut | None = None
    queued_jobs: list[QueuedJobOut] = []


class RuntimeStatusOut(BaseModel):
    db_ok: bool
    ollama: OllamaRuntimeOut
    scheduler: SchedulerRuntimeOut
