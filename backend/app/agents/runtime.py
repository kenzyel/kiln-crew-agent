import asyncio
import json
import uuid
from collections.abc import Awaitable, Callable
from contextlib import aclosing
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.database.base import utc_now_iso
from app.database.session import DatabaseManager
from app.models.agent import Agent, AgentModelPreference
from app.models.agent_run import AgentRun
from app.models.usage import ModelUsage
from app.providers.base import BaseProvider
from app.routing.scheduler import LocalInferenceScheduler
from app.schemas.agent import AgentConfigSchema, AgentTestOut, AgentTestRequest
from app.services.settings_service import SettingsService


@dataclass(frozen=True)
class BaseAgent:
    id: str
    name: str
    display_name: str
    role: str
    avatar_key: str
    system_prompt: str
    config: AgentConfigSchema
    primary_model: str | None
    fallback_model: str | None

    def build_messages(self, history: list[dict[str, str]]) -> list[dict[str, str]]:
        return [{"role": "system", "content": self.system_prompt}, *history]


def load_enabled_agent(session: Session, agent_id: str) -> BaseAgent:
    agent = session.get(Agent, agent_id)
    if agent is None:
        raise AppError("NOT_FOUND", f"Agent {agent_id} not found.", 404)
    if not agent.enabled:
        raise AppError(
            "AGENT_DISABLED",
            f"Agent '{agent.display_name}' is disabled and cannot be invoked.",
            409,
        )
    try:
        raw_cfg = json.loads(agent.config_json or "{}")
    except json.JSONDecodeError:
        raw_cfg = {}
    config = AgentConfigSchema.model_validate(raw_cfg)

    prefs = (
        session.execute(
            select(AgentModelPreference)
            .where(AgentModelPreference.agent_id == agent.id)
            .order_by(AgentModelPreference.priority.asc())
        )
        .scalars()
        .all()
    )
    primary = next((p.model_name for p in prefs if p.priority == 1 and p.model_name), None)
    fallback = next((p.model_name for p in prefs if p.priority == 2 and p.model_name), None)

    return BaseAgent(
        id=agent.id,
        name=agent.name,
        display_name=agent.display_name,
        role=agent.role,
        avatar_key=agent.avatar_key,
        system_prompt=agent.system_prompt,
        config=config,
        primary_model=primary,
        fallback_model=fallback,
    )


def resolve_model_name(
    *,
    explicit_model: str | None,
    agent: BaseAgent | None,
    conversation_default_model: str | None,
    app_default_model: str | None,
) -> str:
    candidates = [
        explicit_model,
        agent.primary_model if agent else None,
        agent.fallback_model if agent else None,
        conversation_default_model,
        app_default_model,
    ]
    for candidate in candidates:
        if candidate and candidate.strip():
            return candidate.strip()
    raise AppError(
        "VALIDATION_ERROR",
        "No model selected. Choose a model or configure a default local model in Settings.",
        422,
    )


async def run_agent_test_prompt(
    db: DatabaseManager,
    provider: BaseProvider,
    scheduler: LocalInferenceScheduler,
    agent_id: str,
    payload: AgentTestRequest,
    is_disconnected: Callable[[], Awaitable[bool]] | None = None,
) -> AgentTestOut:
    with db.session() as session:
        agent = load_enabled_agent(session, agent_id)
        settings = SettingsService.get_all(session)
        model_name = resolve_model_name(
            explicit_model=payload.model_name,
            agent=agent,
            conversation_default_model=None,
            app_default_model=settings.default_model,
        )
        ollama_base_url = settings.ollama_base_url
        run_id = str(uuid.uuid4())
        session.add(
            AgentRun(
                id=run_id,
                agent_id=agent.id,
                conversation_id=None,
                message_id=None,
                run_type="test_prompt",
                status="queued",
                model_provider="ollama",
                model_name=model_name,
                created_at=utc_now_iso(),
            )
        )
        session.commit()

    result_holder: dict[str, Any] = {
        "status": "failed",
        "content": "",
        "input_tokens": None,
        "output_tokens": None,
        "latency_ms": None,
        "error": None,
    }

    def mark_working() -> None:
        with db.session() as session:
            run = session.get(AgentRun, run_id)
            if run is not None:
                run.status = "working"
                run.started_at = utc_now_iso()
                session.commit()

    def finalize_run(
        status: str,
        content: str,
        input_tokens: int | None,
        output_tokens: int | None,
        latency_ms: int | None,
        error_text: str | None,
    ) -> None:
        result_holder.update(
            {
                "status": status,
                "content": content,
                "input_tokens": input_tokens,
                "output_tokens": output_tokens,
                "latency_ms": latency_ms,
                "error": error_text,
            }
        )
        with db.session() as session:
            run = session.get(AgentRun, run_id)
            if run is not None:
                run.status = status
                run.finished_at = utc_now_iso()
                if error_text:
                    run.error_json = json.dumps({"message": error_text})
            session.add(
                ModelUsage(
                    id=str(uuid.uuid4()),
                    message_id=None,
                    conversation_id=None,
                    agent_run_id=run_id if run is not None else None,
                    provider="ollama",
                    model_name=model_name,
                    input_tokens=input_tokens,
                    output_tokens=output_tokens,
                    latency_ms=latency_ms,
                    status=status,
                    created_at=utc_now_iso(),
                )
            )
            session.commit()

    def on_cancelled_queued() -> None:
        finalize_run("cancelled", "", None, None, None, None)

    async def runner(
        cancel_event: asyncio.Event,
        publish: Callable[[str, dict[str, Any]], None],
    ) -> None:
        chunks: list[str] = []
        input_tokens: int | None = None
        output_tokens: int | None = None
        latency_ms: int | None = None
        saw_done = False
        messages = agent.build_messages([{"role": "user", "content": payload.prompt}])
        try:
            async with aclosing(
                provider.stream_chat(
                    base_url=ollama_base_url,
                    model_name=model_name,
                    messages=messages,
                    temperature=payload.temperature if payload.temperature is not None else agent.config.temperature,
                    cancel_event=cancel_event,
                    num_ctx=min(settings.context_limit,payload.context_limit or agent.config.context_policy.max_context_tokens),
                )
            ) as stream:
                async for chunk in stream:
                    if cancel_event.is_set():
                        break
                    if chunk.delta:
                        chunks.append(chunk.delta)
                    if chunk.done:
                        saw_done = True
                        input_tokens = chunk.input_tokens
                        output_tokens = chunk.output_tokens
                        latency_ms = chunk.latency_ms
                        break
            text = "".join(chunks)
            if cancel_event.is_set():
                finalize_run("cancelled", text, input_tokens, output_tokens, latency_ms, None)
                return
            if not saw_done:
                finalize_run(
                    "failed",
                    text,
                    input_tokens,
                    output_tokens,
                    latency_ms,
                    "Upstream stream ended unexpectedly before completion.",
                )
                return
            finalize_run("completed", text, input_tokens, output_tokens, latency_ms, None)
        except asyncio.CancelledError:
            finalize_run(
                "cancelled", "".join(chunks), input_tokens, output_tokens, latency_ms, None
            )
            return
        except Exception as exc:
            finalize_run(
                "failed",
                "".join(chunks),
                input_tokens,
                output_tokens,
                latency_ms,
                str(exc) or "Agent test failed.",
            )

    job = scheduler.enqueue(
        conversation_id=None,
        message_id=None,
        model_name=model_name,
        runner=runner,
        agent_id=agent.id,
        agent_name=agent.display_name,
        agent_run_id=run_id,
        on_started=mark_working,
        on_cancelled_queued=on_cancelled_queued,
    )
    async def _watch_disconnect() -> None:
        assert is_disconnected is not None
        while not await is_disconnected():
            await asyncio.sleep(0.05)

    try:
        assert job.task is not None
        if is_disconnected is not None:
            disc_task = asyncio.create_task(_watch_disconnect())
            try:
                done, _ = await asyncio.wait(
                    {job.task, disc_task},
                    timeout=90.0,
                    return_when=asyncio.FIRST_COMPLETED,
                )
                if job.task not in done:
                    await scheduler.cancel(job.job_id)
                    await asyncio.gather(job.task, return_exceptions=True)
                    if not disc_task.done():
                        result_holder["status"] = "failed"
                        result_holder["error"] = "Test prompt timed out after 90s."
            finally:
                disc_task.cancel()
                await asyncio.gather(disc_task, return_exceptions=True)
        else:
            await asyncio.wait_for(asyncio.shield(job.task), timeout=90.0)
    except asyncio.CancelledError:
        await scheduler.cancel(job.job_id)
        if job.task is not None:
            await asyncio.gather(job.task, return_exceptions=True)
        raise
    except TimeoutError:
        await scheduler.cancel(job.job_id)
        if job.task is not None:
            await asyncio.gather(job.task, return_exceptions=True)
        result_holder["status"] = "failed"
        result_holder["error"] = "Test prompt timed out after 90s."

    return AgentTestOut(
        run_id=run_id,
        agent_id=agent.id,
        status=str(result_holder["status"]),
        content=str(result_holder["content"]),
        model_name=model_name,
        input_tokens=result_holder["input_tokens"],
        output_tokens=result_holder["output_tokens"],
        latency_ms=result_holder["latency_ms"],
        error=result_holder["error"],
    )
