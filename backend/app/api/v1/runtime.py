from fastapi import APIRouter, Depends, Request
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.api.v1.deps import get_db
from app.core.security import verify_api_token
from app.providers.base import BaseProvider
from app.schemas.runtime import (
    ActiveJobOut,
    OllamaRuntimeOut,
    QueuedJobOut,
    RuntimeStatusOut,
    SchedulerRuntimeOut,
)
from app.services.settings_service import SettingsService

router = APIRouter(
    prefix="/runtime",
    tags=["runtime"],
    dependencies=[Depends(verify_api_token)],
)


@router.get("/status", response_model=RuntimeStatusOut)
async def get_runtime_status(
    request: Request,
    session: Session = Depends(get_db),
) -> RuntimeStatusOut:
    try:
        session.execute(text("SELECT 1"))
        db_ok = True
    except Exception:
        db_ok = False

    settings = SettingsService.get_all(session)
    provider: BaseProvider = request.app.state.provider
    connected, error = await provider.check_health(settings.ollama_base_url, use_cache=True)

    scheduler = getattr(request.app.state, "scheduler", None)
    if scheduler is not None:
        snap = scheduler.snapshot()
        sched_out = SchedulerRuntimeOut(
            max_local_concurrency=snap.max_local_concurrency,
            active_job=(
                ActiveJobOut(
                    job_id=snap.active_job.job_id,
                    conversation_id=snap.active_job.conversation_id,
                    model_name=snap.active_job.model_name,
                    started_at=snap.active_job.started_at,
                    elapsed_ms=snap.active_job.elapsed_ms,
                    agent_id=snap.active_job.agent_id,
                    agent_name=snap.active_job.agent_name,
                )
                if snap.active_job is not None
                else None
            ),
            queued_jobs=[
                QueuedJobOut(
                    job_id=q.job_id,
                    conversation_id=q.conversation_id,
                    model_name=q.model_name,
                    position=q.position,
                    agent_id=q.agent_id,
                    agent_name=q.agent_name,
                )
                for q in snap.queued_jobs
            ],
        )
    else:
        sched_out = SchedulerRuntimeOut(
            max_local_concurrency=settings.max_local_concurrency,
            active_job=None,
            queued_jobs=[],
        )

    return RuntimeStatusOut(
        db_ok=db_ok,
        ollama=OllamaRuntimeOut(
            connected=connected,
            base_url=settings.ollama_base_url,
            error=error,
        ),
        scheduler=sched_out,
    )
