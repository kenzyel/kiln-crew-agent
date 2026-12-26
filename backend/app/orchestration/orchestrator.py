import asyncio
import json
import uuid
from collections.abc import Callable
from contextlib import aclosing
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.runtime import load_enabled_agent, resolve_model_name
from app.core.errors import AppError
from app.core.logging import get_logger
from app.database.base import utc_now_iso
from app.database.session import DatabaseManager
from app.models.agent import Agent
from app.models.agent_run import AgentRun
from app.models.conversation import Conversation
from app.models.message import Message
from app.models.usage import ModelUsage
from app.models.workflow import (
    AgentMessage,
    MessageMention,
    Task,
    TaskDependency,
    Workflow,
)
from app.orchestration.checkpoint import load_latest_checkpoint, save_checkpoint
from app.orchestration.graph import build_workflow_graph
from app.orchestration.mentions import MentionResolution
from app.orchestration.state import WorkflowGraphState
from app.providers.base import BaseProvider
from app.routing.scheduler import LocalInferenceScheduler
from app.schemas.workflow import (
    AgentMessageOut,
    TaskOut,
    WorkflowCheckpointOut,
    WorkflowDetailOut,
    WorkflowSummaryOut,
)
from app.services.settings_service import SettingsService

logger = get_logger("kiln.orchestration")


@dataclass(frozen=True)
class InferenceResult:
    run_id: str
    status: str
    content: str
    model_name: str
    input_tokens: int | None = None
    output_tokens: int | None = None
    latency_ms: int | None = None
    error: str | None = None


@dataclass
class WorkflowRunHandle:
    workflow_id: str
    pause_event: asyncio.Event = field(default_factory=asyncio.Event)
    cancel_event: asyncio.Event = field(default_factory=asyncio.Event)
    task_cancel_events: dict[str, asyncio.Event] = field(default_factory=dict)
    active_job_ids: dict[str, str] = field(default_factory=dict)
    bg_task: asyncio.Task[None] | None = None

    def get_task_cancel_event(self, task_id: str) -> asyncio.Event:
        ev = self.task_cancel_events.get(task_id)
        if ev is None:
            ev = asyncio.Event()
            self.task_cancel_events[task_id] = ev
        return ev


class WorkflowOrchestrator:
    def __init__(
        self,
        db: DatabaseManager,
        provider: BaseProvider,
        scheduler: LocalInferenceScheduler,
    ) -> None:
        self.db = db
        self.provider = provider
        self.scheduler = scheduler
        self._runs: dict[str, WorkflowRunHandle] = {}
        self._subscribers: dict[str, list[asyncio.Queue[tuple[str, dict[str, Any]] | None]]] = {}

    def publish(self, workflow_id: str, event_name: str, payload: dict[str, Any]) -> None:
        for q in list(self._subscribers.get(workflow_id, [])):
            q.put_nowait((event_name, payload))

    def subscribe(self, workflow_id: str) -> asyncio.Queue[tuple[str, dict[str, Any]] | None]:
        q: asyncio.Queue[tuple[str, dict[str, Any]] | None] = asyncio.Queue()
        self._subscribers.setdefault(workflow_id, []).append(q)
        return q

    def unsubscribe(
        self, workflow_id: str, q: asyncio.Queue[tuple[str, dict[str, Any]] | None]
    ) -> None:
        subs = self._subscribers.get(workflow_id)
        if subs and q in subs:
            subs.remove(q)
            if not subs:
                self._subscribers.pop(workflow_id, None)

    def _finish_subscribers(self, workflow_id: str) -> None:
        for q in list(self._subscribers.get(workflow_id, [])):
            q.put_nowait(None)

    def _safe_json(self, raw: str | None) -> Any:
        if not raw:
            return None
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            return None

    def serialize_summary(self, session: Session, wf: Workflow) -> WorkflowSummaryOut:
        tasks = list(
            session.execute(select(Task.status).where(Task.workflow_id == wf.id)).scalars()
        )
        counts: dict[str, int] = {"total": len(tasks)}
        for st in tasks:
            counts[st] = counts.get(st, 0) + 1
        err_obj = self._safe_json(wf.error_json)
        err_msg = err_obj.get("message") if isinstance(err_obj, dict) else None
        return WorkflowSummaryOut(
            id=wf.id,
            project_id=wf.project_id,
            conversation_id=wf.conversation_id,
            trigger_message_id=wf.trigger_message_id,
            manager_agent_id=wf.manager_agent_id,
            mode=wf.mode,
            title=wf.title,
            goal=wf.goal,
            status=wf.status,
            final_report_message_id=wf.final_report_message_id,
            max_steps=wf.max_steps,
            current_step=wf.current_step,
            task_counts=counts,
            error=err_msg,
            started_at=wf.started_at,
            finished_at=wf.finished_at,
            created_at=wf.created_at,
            updated_at=wf.updated_at,
        )

    def serialize_detail(self, session: Session, wf: Workflow) -> WorkflowDetailOut:
        summary = self.serialize_summary(session, wf)
        tasks = list(
            session.execute(
                select(Task)
                .where(Task.workflow_id == wf.id)
                .order_by(Task.priority.asc(), Task.task_key.asc())
            ).scalars()
        )
        deps = list(
            session.execute(
                select(TaskDependency).where(TaskDependency.workflow_id == wf.id)
            ).scalars()
        )
        deps_map: dict[str, list[str]] = {}
        for d in deps:
            deps_map.setdefault(d.task_id, []).append(d.depends_on_task_id)

        agent_ids = {t.assigned_agent_id for t in tasks if t.assigned_agent_id}
        ams = list(
            session.execute(
                select(AgentMessage)
                .where(AgentMessage.workflow_id == wf.id)
                .order_by(AgentMessage.created_at.asc())
            ).scalars()
        )
        for am in ams:
            if am.sender_agent_id:
                agent_ids.add(am.sender_agent_id)
            if am.recipient_agent_id:
                agent_ids.add(am.recipient_agent_id)

        agents_map: dict[str, Agent] = {}
        if agent_ids:
            for ag in session.execute(select(Agent).where(Agent.id.in_(agent_ids))).scalars():
                agents_map[ag.id] = ag

        tasks_out: list[TaskOut] = []
        for t in tasks:
            ag = agents_map.get(t.assigned_agent_id) if t.assigned_agent_id else None
            err_obj = self._safe_json(t.error_json)
            err_msg = err_obj.get("message") if isinstance(err_obj, dict) else None
            tasks_out.append(
                TaskOut(
                    id=t.id,
                    workflow_id=t.workflow_id,
                    project_id=t.project_id,
                    task_key=t.task_key,
                    title=t.title,
                    description=t.description,
                    acceptance_criteria=self._safe_json(t.acceptance_criteria_json) or [],
                    assigned_agent_id=t.assigned_agent_id,
                    assigned_agent_name=ag.display_name if ag else None,
                    assigned_agent_role=ag.role if ag else None,
                    status=t.status,
                    priority=t.priority,
                    depends_on_task_ids=deps_map.get(t.id, []),
                    output_summary=t.output_summary,
                    output_message_id=t.output_message_id,
                    output_artifact=self._safe_json(t.output_artifact_json),
                    retry_count=t.retry_count,
                    retry_limit=t.retry_limit,
                    timeout_sec=t.timeout_sec,
                    error=err_msg,
                    started_at=t.started_at,
                    finished_at=t.finished_at,
                    created_at=t.created_at,
                    updated_at=t.updated_at,
                )
            )

        ams_out: list[AgentMessageOut] = []
        for am in ams:
            sender = agents_map.get(am.sender_agent_id) if am.sender_agent_id else None
            recip = agents_map.get(am.recipient_agent_id) if am.recipient_agent_id else None
            ams_out.append(
                AgentMessageOut(
                    id=am.id,
                    workflow_id=am.workflow_id,
                    conversation_id=am.conversation_id,
                    task_id=am.task_id,
                    sender_agent_id=am.sender_agent_id,
                    sender_agent_name=sender.display_name if sender else "Orchestrator",
                    sender_run_id=am.sender_run_id,
                    recipient_agent_id=am.recipient_agent_id,
                    recipient_label=recip.display_name if recip else "Team",
                    recipient_type=am.recipient_type,
                    message_type=am.message_type,
                    payload=self._safe_json(am.payload_json) or {},
                    created_at=am.created_at,
                )
            )

        cp = load_latest_checkpoint(session, wf.id)
        cp_out = (
            WorkflowCheckpointOut(
                id=cp.id,
                step_number=cp.step_number,
                node_name=cp.node_name,
                created_at=cp.created_at,
            )
            if cp
            else None
        )

        return WorkflowDetailOut(
            **summary.model_dump(),
            plan=self._safe_json(wf.plan_json),
            tasks=tasks_out,
            agent_messages=ams_out,
            latest_checkpoint=cp_out,
        )

    async def run_agent_inference(
        self,
        *,
        handle: WorkflowRunHandle,
        stage_key: str,
        agent_id: str,
        conversation_id: str,
        task_id: str | None,
        run_type: str,
        messages: list[dict[str, str]],
        model_override: str | None = None,
        timeout_sec: int = 120,
        on_started: Callable[[], None] | None = None,
        on_cancelled_queued: Callable[[], None] | None = None,
        stream_tokens_task_meta: dict[str, Any] | None = None,
        response_schema: dict | None = None,
    ) -> InferenceResult:
        with self.db.session() as session:
            agent = load_enabled_agent(session, agent_id)
            conv = session.get(Conversation, conversation_id)
            if conv is None:
                raise AppError("NOT_FOUND", "Conversation missing.", 404)
            conv.require_member(agent_id)
            context_limit = conv.context_limit or 32768
            settings = SettingsService.get_all(session)
            model_name = resolve_model_name(
                explicit_model=model_override or conv.policy.get("models", {}).get(agent_id),
                agent=agent,
                conversation_default_model=conv.default_model_name if conv else None,
                app_default_model=settings.default_model,
            )
            ollama_base_url = settings.ollama_base_url
            run_id = str(uuid.uuid4())
            session.add(
                AgentRun(
                    id=run_id,
                    agent_id=agent.id,
                    conversation_id=conversation_id,
                    message_id=None,
                    task_id=task_id,
                    run_type=run_type,
                    status="queued",
                    model_provider="ollama",
                    model_name=model_name,
                    created_at=utc_now_iso(),
                )
            )
            session.commit()

        holder: dict[str, Any] = {
            "status": "failed",
            "content": "",
            "input_tokens": None,
            "output_tokens": None,
            "latency_ms": None,
            "error": None,
        }

        def _mark_working() -> None:
            with self.db.session() as s:
                r = s.get(AgentRun, run_id)
                if r is not None:
                    r.status = "working"
                    r.started_at = utc_now_iso()
                    s.commit()
            if on_started is not None:
                on_started()

        def _finalize(
            status: str,
            content: str,
            in_tok: int | None,
            out_tok: int | None,
            lat_ms: int | None,
            err: str | None,
        ) -> None:
            holder.update(
                {
                    "status": status,
                    "content": content,
                    "input_tokens": in_tok,
                    "output_tokens": out_tok,
                    "latency_ms": lat_ms,
                    "error": err,
                }
            )
            with self.db.session() as s:
                now = utc_now_iso()
                r = s.get(AgentRun, run_id)
                if r is not None:
                    r.status = status
                    r.finished_at = now
                    if err:
                        r.error_json = json.dumps({"message": err})
                s.add(
                    ModelUsage(
                        id=str(uuid.uuid4()),
                        message_id=None,
                        conversation_id=conversation_id,
                        agent_run_id=run_id if r is not None else None,
                        provider="ollama",
                        model_name=model_name,
                        input_tokens=in_tok,
                        output_tokens=out_tok,
                        latency_ms=lat_ms,
                        status=status,
                        created_at=now,
                    )
                )
                s.commit()

        def _on_queued_cancelled() -> None:
            _finalize("cancelled", "", None, None, None, None)
            if on_cancelled_queued is not None:
                on_cancelled_queued()

        async def _runner(
            cancel_event: asyncio.Event,
            publish: Callable[[str, dict[str, Any]], None],
        ) -> None:
            chunks: list[str] = []
            in_tok: int | None = None
            out_tok: int | None = None
            lat_ms: int | None = None
            saw_done = False
            prompt_messages = agent.build_messages(messages)
            try:
                async with aclosing(
                    self.provider.stream_chat(
                        base_url=ollama_base_url,
                        model_name=model_name,
                        messages=prompt_messages,
                        **({"response_schema":response_schema} if response_schema else {}),
                        temperature=agent.config.temperature,
                        cancel_event=cancel_event,
                        num_ctx=min(context_limit, settings.context_limit, agent.config.context_policy.max_context_tokens),
                    )
                ) as stream:
                    async for chunk in stream:
                        if cancel_event.is_set():
                            break
                        if chunk.delta:
                            chunks.append(chunk.delta)
                            if stream_tokens_task_meta is not None:
                                self.publish(
                                    handle.workflow_id,
                                    "task_token",
                                    {**stream_tokens_task_meta, "delta": chunk.delta},
                                )
                        if chunk.done:
                            saw_done = True
                            in_tok = chunk.input_tokens
                            out_tok = chunk.output_tokens
                            lat_ms = chunk.latency_ms
                            break
                text = "".join(chunks)
                if cancel_event.is_set():
                    _finalize("cancelled", text, in_tok, out_tok, lat_ms, None)
                    return
                if not saw_done:
                    _finalize(
                        "failed",
                        text,
                        in_tok,
                        out_tok,
                        lat_ms,
                        "Upstream stream ended unexpectedly before completion.",
                    )
                    return
                _finalize("completed", text, in_tok, out_tok, lat_ms, None)
            except asyncio.CancelledError:
                _finalize("cancelled", "".join(chunks), in_tok, out_tok, lat_ms, None)
                return
            except Exception as exc:
                _finalize(
                    "failed",
                    "".join(chunks),
                    in_tok,
                    out_tok,
                    lat_ms,
                    str(exc) or "Provider inference failed.",
                )

        job = self.scheduler.enqueue(
            conversation_id=conversation_id,
            message_id=None,
            model_name=model_name,
            runner=_runner,
            agent_id=agent.id,
            agent_name=agent.display_name,
            agent_run_id=run_id,
            on_started=_mark_working,
            on_cancelled_queued=_on_queued_cancelled,
        )
        handle.active_job_ids[stage_key] = job.job_id
        try:
            assert job.task is not None
            await asyncio.wait_for(asyncio.shield(job.task), timeout=float(timeout_sec))
        except TimeoutError:
            await self.scheduler.cancel(job.job_id)
            if job.task is not None:
                await asyncio.gather(job.task, return_exceptions=True)
            timeout_msg = f"Inference timed out after {timeout_sec}s."
            holder["status"] = "failed"
            holder["error"] = timeout_msg
            with self.db.session() as s:
                r = s.get(AgentRun, run_id)
                if r is not None:
                    r.status = "failed"
                    r.error_json = json.dumps({"message": timeout_msg})
                mu = (
                    s.execute(select(ModelUsage).where(ModelUsage.agent_run_id == run_id))
                    .scalars()
                    .first()
                )
                if mu is not None:
                    mu.status = "failed"
                s.commit()
        except asyncio.CancelledError:
            await self.scheduler.cancel(job.job_id)
            if job.task is not None:
                await asyncio.gather(job.task, return_exceptions=True)
            raise
        finally:
            handle.active_job_ids.pop(stage_key, None)

        return InferenceResult(
            run_id=run_id,
            status=str(holder["status"]),
            content=str(holder["content"]),
            model_name=model_name,
            input_tokens=holder["input_tokens"],
            output_tokens=holder["output_tokens"],
            latency_ms=holder["latency_ms"],
            error=holder["error"],
        )

    def start_workflow(
        self,
        *,
        conversation_id: str,
        content: str,
        resolution: MentionResolution,
        previous_goal: str | None = None,
        model_override: str | None = None,
    ) -> tuple[WorkflowDetailOut, Message]:
        assert resolution.routing_mode in {"manager_orchestrated", "direct_mentions"}
        now = utc_now_iso()
        with self.db.session() as session:
            conv = session.get(Conversation, conversation_id)
            if conv is None:
                raise AppError("NOT_FOUND", f"Conversation {conversation_id} not found.", 404)

            conv.require_active()
            for target in resolution.target_agent_ids:
                conv.require_member(target)
            manager = session.execute(
                select(Agent).where(Agent.name == "manager")
            ).scalar_one_or_none()
            user_msg = Message(
                id=str(uuid.uuid4()),
                conversation_id=conversation_id,
                sender_type="user",
                content=content,
                message_type="text",
                status="completed",
                metadata_json="{}",
                created_at=now,
            )
            session.add(user_msg)
            session.flush()

            for m in resolution.mentions:
                session.add(
                    MessageMention(
                        id=str(uuid.uuid4()),
                        message_id=user_msg.id,
                        mention_text=m.mention_text,
                        mention_type=m.mention_type,
                        target_agent_id=m.agent_id,
                        created_at=now,
                    )
                )

            if conv.policy.get("mode") == "cloud":
                raise AppError("LOCAL_WORKFLOW", "Alur tim menggunakan Ollama. Pilih Lokal atau Hybrid.", 409)
            limit = conv.step_limit
            goal = content + ("\n\nCatatan grup:\n" + conv.group_memory if conv.memory_enabled and conv.group_memory else "")
            if previous_goal:
                from app.orchestration.team import REV
                goal=previous_goal+REV+content
            wf = Workflow(
                member_snapshot=conv.member_ids,
                id=str(uuid.uuid4()),
                project_id=conv.project_id,
                conversation_id=conversation_id,
                trigger_message_id=user_msg.id,
                manager_agent_id=manager.id if manager else None,
                mode=resolution.routing_mode,
                title=content[:80].strip() or "Orchestrated Workflow",
                goal=goal,
                status="planning",
                max_steps=limit,
                current_step=0,
                started_at=now,
                created_at=now,
                updated_at=now,
            )
            session.add(wf)
            conv.updated_at = now
            session.commit()
            session.refresh(user_msg)
            detail = self.serialize_detail(session, wf)
            wf_id = wf.id
            project_id = wf.project_id

        initial_state: WorkflowGraphState = {
            "workflow_id": wf_id,
            "conversation_id": conversation_id,
            "project_id": project_id,
            "mode": resolution.routing_mode,
            "goal": goal,
            "hint_agent_ids": list(resolution.target_agent_ids),
            "model_override": model_override,
            "current_step": 0,
            "max_steps": limit,
            "status": "planning",
            "last_node": None,
            "error": None,
        }
        self._launch_graph(wf_id, initial_state)
        return detail, user_msg

    def _launch_graph(self, workflow_id: str, initial_state: WorkflowGraphState) -> None:
        handle = WorkflowRunHandle(workflow_id=workflow_id)
        self._runs[workflow_id] = handle

        async def _run() -> None:
            graph = build_workflow_graph(self, handle)
            try:
                await graph.ainvoke(initial_state)
            except asyncio.CancelledError:
                pass
            except Exception as exc:
                err_text = str(exc) or "Workflow execution failed."
                logger.warning("Workflow %s failed: %s", workflow_id, err_text)
                now = utc_now_iso()
                with self.db.session() as session:
                    wf = session.get(Workflow, workflow_id)
                    if wf is not None and wf.status not in {"completed", "cancelled", "paused"}:
                        wf.status = "failed"
                        wf.error_json = json.dumps({"message": err_text})
                        wf.finished_at = now
                        wf.updated_at = now
                        session.commit()
                self.publish(
                    workflow_id,
                    "workflow_failed",
                    {"workflow_id": workflow_id, "status": "failed", "error": err_text},
                )
            finally:
                # Commit terminal pause or cancel state strictly after graph exits
                now_f = utc_now_iso()
                if handle.cancel_event.is_set():
                    with self.db.session() as session:
                        wf = session.get(Workflow, workflow_id)
                        if wf is not None and wf.status not in {"completed", "failed", "cancelled"}:
                            wf.status = "cancelled"
                            wf.finished_at = now_f
                            wf.updated_at = now_f
                        for t in session.execute(
                            select(Task).where(Task.workflow_id == workflow_id)
                        ).scalars():
                            if t.status not in {"completed", "failed", "cancelled"}:
                                t.status = "cancelled"
                                t.finished_at = now_f
                                t.updated_at = now_f
                        session.commit()
                    self.publish(
                        workflow_id,
                        "workflow_cancelled",
                        {"workflow_id": workflow_id, "status": "cancelled"},
                    )
                elif handle.pause_event.is_set():
                    with self.db.session() as session:
                        wf = session.get(Workflow, workflow_id)
                        if wf is not None and wf.status not in {"completed", "failed", "cancelled"}:
                            wf.status = "paused"
                            wf.updated_at = now_f
                            save_checkpoint(
                                session,
                                workflow_id=workflow_id,
                                step_number=wf.current_step,
                                node_name="paused",
                                state={"current_step": wf.current_step, "status": "paused"},
                            )
                        for t in session.execute(
                            select(Task).where(Task.workflow_id == workflow_id)
                        ).scalars():
                            if t.status in {"queued", "running"}:
                                t.status = "ready"
                                t.updated_at = now_f
                        session.commit()
                    self.publish(
                        workflow_id,
                        "workflow_paused",
                        {"workflow_id": workflow_id, "status": "paused"},
                    )

                self._runs.pop(workflow_id, None)
                self._finish_subscribers(workflow_id)

        handle.bg_task = asyncio.create_task(_run())

    async def pause_workflow(self, workflow_id: str) -> WorkflowDetailOut:
        with self.db.session() as session:
            wf = session.get(Workflow, workflow_id)
            if wf is None:
                raise AppError("NOT_FOUND", f"Workflow {workflow_id} not found.", 404)
            if wf.status in {"completed", "failed", "cancelled"}:
                raise AppError("CONFLICT", f"Workflow is already {wf.status}.", 409)

        handle = self._runs.get(workflow_id)
        if handle is not None:
            handle.pause_event.set()
            for job_id in list(handle.active_job_ids.values()):
                await self.scheduler.cancel_queued_only(job_id)
        else:
            with self.db.session() as session:
                wf = session.get(Workflow, workflow_id)
                if wf is not None and wf.status in {"planning", "running"}:
                    wf.status = "paused"
                    wf.updated_at = utc_now_iso()
                    session.commit()

        with self.db.session() as session:
            wf = session.get(Workflow, workflow_id)
            assert wf is not None
            return self.serialize_detail(session, wf)

    @staticmethod
    def _check_snapshot(session, wf: Workflow) -> None:
        conv = session.get(Conversation, wf.conversation_id)
        if not conv or conv.member_ids != wf.member_snapshot:
            raise AppError("GROUP_CHANGED", "Anggota berubah. Mulai proses baru.", 409)
        conv.require_active()

    async def resume_workflow(
        self, workflow_id: str, model_override: str | None = None
    ) -> WorkflowDetailOut:
        if workflow_id in self._runs:
            raise AppError(
                "CONFLICT",
                "Workflow is still draining or already running. Wait a moment and retry.",
                409,
            )
        with self.db.session() as session:
            wf = session.get(Workflow, workflow_id)
            if wf is None:
                raise AppError("NOT_FOUND", f"Workflow {workflow_id} not found.", 404)
            self._check_snapshot(session, wf)
            if wf.status != "paused":
                raise AppError(
                    "CONFLICT",
                    f"Only paused workflows can be resumed (current status: {wf.status}).",
                    409,
                )
            now = utc_now_iso()
            wf.status = "running"
            wf.updated_at = now
            for t in session.execute(select(Task).where(Task.workflow_id == workflow_id)).scalars():
                if t.status in {"queued", "running"}:
                    t.status = "ready"
                    t.updated_at = now
            hint_ids: list[str] = []
            if wf.trigger_message_id:
                seen_hints: set[str] = set()
                for mm in session.execute(
                    select(MessageMention)
                    .where(
                        MessageMention.message_id == wf.trigger_message_id,
                        MessageMention.mention_type == "agent",
                    )
                    .order_by(MessageMention.created_at.asc())
                ).scalars():
                    if mm.target_agent_id and mm.target_agent_id not in seen_hints:
                        seen_hints.add(mm.target_agent_id)
                        hint_ids.append(mm.target_agent_id)
            session.commit()
            initial_state: WorkflowGraphState = {
                "workflow_id": wf.id,
                "conversation_id": wf.conversation_id,
                "project_id": wf.project_id,
                "mode": "direct_mentions"
                if wf.mode == "direct_mentions"
                else "manager_orchestrated",
                "goal": wf.goal,
                "hint_agent_ids": hint_ids,
                "model_override": model_override,
                "current_step": wf.current_step,
                "max_steps": wf.max_steps,
                "status": "running",
                "last_node": None,
                "error": None,
            }
            detail = self.serialize_detail(session, wf)

        self.publish(
            workflow_id, "workflow_resumed", {"workflow_id": workflow_id, "status": "running"}
        )
        self._launch_graph(workflow_id, initial_state)
        return detail

    async def cancel_workflow(self, workflow_id: str) -> WorkflowDetailOut:
        with self.db.session() as session:
            wf = session.get(Workflow, workflow_id)
            if wf is None:
                raise AppError("NOT_FOUND", f"Workflow {workflow_id} not found.", 404)

        handle = self._runs.get(workflow_id)
        if handle is not None:
            handle.cancel_event.set()
            for job_id in list(handle.active_job_ids.values()):
                await self.scheduler.cancel(job_id)
            if handle.bg_task is not None:
                await asyncio.gather(handle.bg_task, return_exceptions=True)
        else:
            now = utc_now_iso()
            with self.db.session() as session:
                wf = session.get(Workflow, workflow_id)
                if wf is not None and wf.status not in {"completed", "failed", "cancelled"}:
                    wf.status = "cancelled"
                    wf.finished_at = now
                    wf.updated_at = now
                for t in session.execute(
                    select(Task).where(Task.workflow_id == workflow_id)
                ).scalars():
                    if t.status not in {"completed", "failed", "cancelled"}:
                        t.status = "cancelled"
                        t.finished_at = now
                        t.updated_at = now
                session.commit()
            self.publish(
                workflow_id,
                "workflow_cancelled",
                {"workflow_id": workflow_id, "status": "cancelled"},
            )

        with self.db.session() as session:
            wf = session.get(Workflow, workflow_id)
            assert wf is not None
            return self.serialize_detail(session, wf)

    async def cancel_task(self, workflow_id: str, task_id: str) -> WorkflowDetailOut:
        with self.db.session() as session:
            task = session.get(Task, task_id)
            if task is None or task.workflow_id != workflow_id:
                raise AppError("NOT_FOUND", f"Task {task_id} not found in workflow.", 404)

        handle = self._runs.get(workflow_id)
        if handle is not None:
            handle.get_task_cancel_event(task_id).set()
            job_id = handle.active_job_ids.get(task_id)
            if job_id is not None:
                await self.scheduler.cancel(job_id)

        now = utc_now_iso()
        with self.db.session() as session:
            task = session.get(Task, task_id)
            if task is not None and task.status not in {"completed", "failed", "cancelled"}:
                task.status = "cancelled"
                task.finished_at = now
                task.updated_at = now

            # Mark downstream dependents blocked
            deps = list(
                session.execute(
                    select(TaskDependency).where(TaskDependency.workflow_id == workflow_id)
                ).scalars()
            )
            tasks_map = {
                t.id: t
                for t in session.execute(
                    select(Task).where(Task.workflow_id == workflow_id)
                ).scalars()
            }
            newly_blocked_ids: list[str] = []
            blocked_ids = {task_id}
            changed = True
            while changed:
                changed = False
                for d in deps:
                    if d.depends_on_task_id in blocked_ids and d.task_id not in blocked_ids:
                        dep_t = tasks_map.get(d.task_id)
                        if dep_t is not None and dep_t.status not in {
                            "completed",
                            "failed",
                            "cancelled",
                            "blocked",
                        }:
                            dep_t.status = "blocked"
                            dep_t.updated_at = now
                            blocked_ids.add(d.task_id)
                            newly_blocked_ids.append(d.task_id)
                            changed = True
            session.commit()
            wf = session.get(Workflow, workflow_id)
            assert wf is not None
            detail = self.serialize_detail(session, wf)

        self.publish(
            workflow_id,
            "task_updated",
            {"workflow_id": workflow_id, "task_id": task_id, "status": "cancelled"},
        )
        for bid in newly_blocked_ids:
            self.publish(
                workflow_id,
                "task_updated",
                {"workflow_id": workflow_id, "task_id": bid, "status": "blocked"},
            )
        return detail

    async def retry_task(
        self, workflow_id: str, task_id: str, model_override: str | None = None
    ) -> WorkflowDetailOut:
        if workflow_id in self._runs:
            raise AppError(
                "CONFLICT",
                "Cannot retry a task while the workflow is currently running. Pause first.",
                409,
            )
        now = utc_now_iso()
        with self.db.session() as session:
            wf = session.get(Workflow, workflow_id)
            if wf is None:
                raise AppError("NOT_FOUND", f"Workflow {workflow_id} not found.", 404)
            self._check_snapshot(session, wf)
            task = session.get(Task, task_id)
            if task is None or task.workflow_id != workflow_id:
                raise AppError("NOT_FOUND", f"Task {task_id} not found in workflow.", 404)
            if task.status not in {"failed", "cancelled"}:
                raise AppError(
                    "CONFLICT",
                    f"Only failed or cancelled tasks can be retried (status: {task.status}).",
                    409,
                )

            all_tasks = {
                t.id: t
                for t in session.execute(
                    select(Task).where(Task.workflow_id == workflow_id)
                ).scalars()
            }
            all_deps = list(
                session.execute(
                    select(TaskDependency).where(TaskDependency.workflow_id == workflow_id)
                ).scalars()
            )
            deps_by_task: dict[str, list[str]] = {tid: [] for tid in all_tasks}
            for d in all_deps:
                deps_by_task.setdefault(d.task_id, []).append(d.depends_on_task_id)

            incomplete_deps = [
                all_tasks[did].task_key
                for did in deps_by_task.get(task.id, [])
                if did in all_tasks and all_tasks[did].status != "completed"
            ]
            if incomplete_deps:
                raise AppError(
                    "CONFLICT",
                    "Cannot retry task while dependencies are not completed: "
                    + ", ".join(incomplete_deps),
                    409,
                )

            task.status = "ready"
            task.retry_count += 1
            task.error_json = None
            task.output_summary = None
            task.output_message_id = None
            task.output_artifact_json = None
            task.started_at = None
            task.finished_at = None
            task.updated_at = now

            changed = True
            while changed:
                changed = False
                for t in all_tasks.values():
                    if t.status == "blocked":
                        dep_statuses = [
                            all_tasks[did].status for did in deps_by_task[t.id] if did in all_tasks
                        ]
                        if not any(st in {"failed", "cancelled", "blocked"} for st in dep_statuses):
                            t.status = "waiting_dependency"
                            t.updated_at = now
                            changed = True

            wf.status = "paused"
            wf.finished_at = None
            wf.error_json = None
            if wf.current_step >= wf.max_steps:
                wf.max_steps = wf.current_step + 4
            wf.updated_at = now
            session.commit()

        return await self.resume_workflow(workflow_id, model_override=model_override)

    def recover_interrupted_workflows(self) -> int:
        now = utc_now_iso()
        recovered = 0
        with self.db.session() as session:
            wfs = list(
                session.execute(
                    select(Workflow).where(Workflow.status.in_(["planning", "running"]))
                ).scalars()
            )
            for wf in wfs:
                wf.status = "paused"
                wf.updated_at = now
                recovered += 1
                for t in session.execute(
                    select(Task).where(
                        Task.workflow_id == wf.id,
                        Task.status.in_(["running", "queued"]),
                    )
                ).scalars():
                    t.status = "ready"
                    t.updated_at = now
            if recovered:
                session.commit()
        return recovered

    async def wait_for_workflow(self, workflow_id: str, timeout: float = 15.0) -> None:
        handle = self._runs.get(workflow_id)
        if handle is not None and handle.bg_task is not None:
            await asyncio.wait_for(asyncio.shield(handle.bg_task), timeout=timeout)

    async def shutdown(self) -> None:
        handles = list(self._runs.values())
        for h in handles:
            h.cancel_event.set()
            for job_id in list(h.active_job_ids.values()):
                await self.scheduler.cancel(job_id)
        tasks = [h.bg_task for h in handles if h.bg_task is not None]
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
