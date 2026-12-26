import asyncio
import json
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import select

from app.database.seed import seed_builtin_agents, seed_defaults
from app.database.session import DatabaseManager
from app.models.agent import Agent
from app.models.conversation import Conversation
from app.models.message import Message
from app.models.workflow import AgentMessage, Task, Workflow
from app.orchestration.mentions import resolve_mentions
from app.orchestration.orchestrator import WorkflowOrchestrator
from app.providers.base import BaseProvider, ModelInfo, ProviderStreamChunk
from app.routing.scheduler import LocalInferenceScheduler


class ScriptedProvider(BaseProvider):
    def __init__(self, handler) -> None:
        self._handler = handler
        self.active = 0
        self.max_observed_active = 0
        self.calls: list[list[dict[str, str]]] = []

    async def list_models(self, base_url: str) -> list[ModelInfo]:
        return []

    async def check_health(self, base_url: str, use_cache: bool = False) -> tuple[bool, str | None]:
        return True, None

    async def stream_chat(
        self,
        base_url: str,
        model_name: str,
        messages: list[dict[str, str]],
        temperature: float | None,
        cancel_event: asyncio.Event,
        num_ctx: int | None = None,
    ) -> AsyncIterator[ProviderStreamChunk]:
        self.calls.append(messages)
        self.active += 1
        self.max_observed_active = max(self.max_observed_active, self.active)
        try:
            async for chunk in self._handler(messages, cancel_event):
                yield chunk
        finally:
            self.active -= 1


def _init_db(tmp_path: Path) -> tuple[DatabaseManager, str]:
    db_path = tmp_path / "orch.db"
    backend_root = Path(__file__).resolve().parents[1]
    cfg = Config(str(backend_root / "alembic.ini"))
    cfg.set_main_option("script_location", str(backend_root / "migrations"))
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_path.as_posix()}")
    command.upgrade(cfg, "head")
    db = DatabaseManager(db_path)
    with db.session() as session:
        seed_defaults(session)
        seed_builtin_agents(session)
        conv = Conversation(title="Team Room", default_model_name="qwen3.5:2b")
        session.add(conv)
        session.commit()
        conv_id = conv.id
    return db, conv_id


@pytest.mark.asyncio
async def test_all_manager_orchestration_dag_order_and_final_report(tmp_path: Path) -> None:
    db, conv_id = _init_db(tmp_path)
    scheduler = LocalInferenceScheduler(max_concurrency=1)
    execution_order: list[str] = []

    plan_json = json.dumps(
        {
            "title": "Build Dashboard",
            "summary": "Backend first, then Frontend",
            "tasks": [
                {
                    "task_key": "t1",
                    "title": "Create API",
                    "description": "Design dashboard endpoint",
                    "assigned_agent_slug": "backend-developer",
                    "acceptance_criteria": ["Endpoint returns JSON"],
                    "depends_on": [],
                    "priority": 10,
                },
                {
                    "task_key": "t2",
                    "title": "Create UI",
                    "description": "Build dashboard view",
                    "assigned_agent_slug": "frontend-developer",
                    "acceptance_criteria": ["Renders API data"],
                    "depends_on": ["t1"],
                    "priority": 20,
                },
            ],
        }
    )

    async def handler(messages, cancel_event):
        user_content = messages[-1]["content"]
        if "produce a concise JSON execution plan" in user_content:
            yield ProviderStreamChunk(
                delta=plan_json, done=True, input_tokens=20, output_tokens=40, latency_ms=15
            )
        elif "Task [t1]" in user_content:
            execution_order.append("t1")
            yield ProviderStreamChunk(
                delta="API spec ready", done=True, input_tokens=15, output_tokens=10, latency_ms=10
            )
        elif "Task [t2]" in user_content:
            assert "API spec ready" in user_content
            execution_order.append("t2")
            yield ProviderStreamChunk(
                delta="UI component ready",
                done=True,
                input_tokens=18,
                output_tokens=12,
                latency_ms=10,
            )
        else:
            yield ProviderStreamChunk(
                delta="Final Report: t1 and t2 completed (unverified text only).",
                done=True,
                input_tokens=20,
                output_tokens=15,
                latency_ms=10,
            )

    provider = ScriptedProvider(handler)
    orchestrator = WorkflowOrchestrator(db=db, provider=provider, scheduler=scheduler)
    try:
        with db.session() as session:
            res = resolve_mentions(session, "@all build a dashboard")
        detail, _ = orchestrator.start_workflow(
            conversation_id=conv_id, content="@all build a dashboard", resolution=res
        )
        await orchestrator.wait_for_workflow(detail.id)

        assert execution_order == ["t1", "t2"]
        assert provider.max_observed_active == 1

        with db.session() as session:
            wf = session.get(Workflow, detail.id)
            assert wf is not None
            assert wf.status == "completed"
            assert wf.final_report_message_id is not None
            final_msg = session.get(Message, wf.final_report_message_id)
            assert final_msg is not None
            meta = json.loads(final_msg.metadata_json)
            assert meta["verification_status"] == "unverified_text_only"
            ams = list(
                session.execute(
                    select(AgentMessage).where(AgentMessage.workflow_id == detail.id)
                ).scalars()
            )
            assert {am.message_type for am in ams} == {"plan", "result", "final_report"}
    finally:
        await orchestrator.shutdown()
        await scheduler.shutdown()
        db.dispose()


@pytest.mark.asyncio
async def test_manager_invalid_json_falls_back_cleanly(tmp_path: Path) -> None:
    db, conv_id = _init_db(tmp_path)
    scheduler = LocalInferenceScheduler(max_concurrency=1)

    async def handler(messages, cancel_event):
        user_content = messages[-1]["content"]
        if "produce a concise JSON execution plan" in user_content:
            yield ProviderStreamChunk(delta="not valid json at all", done=True)
        else:
            yield ProviderStreamChunk(delta="Fallback deliverable completed.", done=True)

    provider = ScriptedProvider(handler)
    orchestrator = WorkflowOrchestrator(db=db, provider=provider, scheduler=scheduler)
    try:
        with db.session() as session:
            res = resolve_mentions(session, "@all help me")
        detail, _ = orchestrator.start_workflow(
            conversation_id=conv_id, content="@all help me", resolution=res
        )
        await orchestrator.wait_for_workflow(detail.id)

        with db.session() as session:
            wf = session.get(Workflow, detail.id)
            assert wf is not None and wf.status == "completed"
            tasks = list(
                session.execute(select(Task).where(Task.workflow_id == detail.id)).scalars()
            )
            assert len(tasks) == 1
            assert tasks[0].status == "completed"
    finally:
        await orchestrator.shutdown()
        await scheduler.shutdown()
        db.dispose()


@pytest.mark.asyncio
async def test_multi_mention_pause_resume_and_concurrency_cap(tmp_path: Path) -> None:
    db, conv_id = _init_db(tmp_path)
    scheduler = LocalInferenceScheduler(max_concurrency=1)

    t1_started = asyncio.Event()
    t1_release = asyncio.Event()
    task_runs: list[str] = []

    async def handler(messages, cancel_event):
        user_content = messages[-1]["content"]
        if "Task [t1]" in user_content:
            task_runs.append("t1")
            t1_started.set()
            await t1_release.wait()
            yield ProviderStreamChunk(delta="Frontend done", done=True)
        elif "Task [t2]" in user_content:
            task_runs.append("t2")
            yield ProviderStreamChunk(delta="QA done", done=True)
        else:
            yield ProviderStreamChunk(delta="Summary done", done=True)

    provider = ScriptedProvider(handler)
    orchestrator = WorkflowOrchestrator(db=db, provider=provider, scheduler=scheduler)
    try:
        with db.session() as session:
            res = resolve_mentions(session, "@frontend-developer @qa-tester check login")
        detail, _ = orchestrator.start_workflow(
            conversation_id=conv_id,
            content="@frontend-developer @qa-tester check login",
            resolution=res,
        )
        await asyncio.wait_for(t1_started.wait(), timeout=5.0)
        # Pause while t1 is active and t2 is queued
        await orchestrator.pause_workflow(detail.id)
        t1_release.set()
        await orchestrator.wait_for_workflow(detail.id)

        assert provider.max_observed_active == 1
        assert task_runs == ["t1"]

        with db.session() as session:
            wf = session.get(Workflow, detail.id)
            assert wf is not None and wf.status == "paused"
            tasks = {
                t.task_key: t.status
                for t in session.execute(
                    select(Task).where(Task.workflow_id == detail.id)
                ).scalars()
            }
            assert tasks == {"t1": "completed", "t2": "ready"}

        # Resume must skip completed t1 and run only t2
        await orchestrator.resume_workflow(detail.id)
        await orchestrator.wait_for_workflow(detail.id)

        assert task_runs == ["t1", "t2"]
        with db.session() as session:
            wf = session.get(Workflow, detail.id)
            assert wf is not None and wf.status == "completed"
    finally:
        await orchestrator.shutdown()
        await scheduler.shutdown()
        db.dispose()


@pytest.mark.asyncio
async def test_cancel_workflow_and_task_cancel_retry_and_auto_retry(tmp_path: Path) -> None:
    db, conv_id = _init_db(tmp_path)
    scheduler = LocalInferenceScheduler(max_concurrency=1)

    fail_once = {"t1": True}
    plan_json = json.dumps(
        {
            "title": "Retry Flow",
            "tasks": [
                {
                    "task_key": "t1",
                    "title": "Step 1",
                    "description": "First step",
                    "assigned_agent_slug": "backend-developer",
                    "depends_on": [],
                    "priority": 10,
                },
                {
                    "task_key": "t2",
                    "title": "Step 2",
                    "description": "Depends on t1",
                    "assigned_agent_slug": "qa-tester",
                    "depends_on": ["t1"],
                    "priority": 20,
                },
            ],
        }
    )

    async def handler(messages, cancel_event):
        user_content = messages[-1]["content"]
        if "produce a concise JSON execution plan" in user_content:
            yield ProviderStreamChunk(delta=plan_json, done=True)
        elif "Task [t1]" in user_content:
            if fail_once["t1"]:
                fail_once["t1"] = False
                raise RuntimeError("Transient Ollama glitch")
            yield ProviderStreamChunk(delta="t1 ok after retry", done=True)
        elif "Task [t2]" in user_content:
            yield ProviderStreamChunk(delta="t2 ok", done=True)
        else:
            yield ProviderStreamChunk(delta="All good", done=True)

    provider = ScriptedProvider(handler)
    orchestrator = WorkflowOrchestrator(db=db, provider=provider, scheduler=scheduler)
    try:
        with db.session() as session:
            res = resolve_mentions(session, "@all test retries")
        detail, _ = orchestrator.start_workflow(
            conversation_id=conv_id, content="@all test retries", resolution=res
        )
        await orchestrator.wait_for_workflow(detail.id)

        with db.session() as session:
            wf = session.get(Workflow, detail.id)
            assert wf is not None and wf.status == "completed"
            t1 = session.execute(
                select(Task).where(Task.workflow_id == detail.id, Task.task_key == "t1")
            ).scalar_one()
            assert t1.retry_count == 1
            assert t1.status == "completed"

        # Now simulate a cancelled t1 -> blocked t2 -> manual retry
        with db.session() as session:
            wf = session.get(Workflow, detail.id)
            assert wf is not None
            wf.status = "paused"
            t1 = session.execute(
                select(Task).where(Task.workflow_id == detail.id, Task.task_key == "t1")
            ).scalar_one()
            t2 = session.execute(
                select(Task).where(Task.workflow_id == detail.id, Task.task_key == "t2")
            ).scalar_one()
            t1.status = "ready"
            t2.status = "waiting_dependency"
            session.commit()
            t1_id, t2_id = t1.id, t2.id

        await orchestrator.cancel_task(detail.id, t1_id)
        with db.session() as session:
            assert session.get(Task, t1_id).status == "cancelled"
            assert session.get(Task, t2_id).status == "blocked"

        await orchestrator.retry_task(detail.id, t1_id)
        await orchestrator.wait_for_workflow(detail.id)
        with db.session() as session:
            assert session.get(Task, t1_id).status == "completed"
            assert session.get(Task, t2_id).status == "completed"
            assert session.get(Workflow, detail.id).status == "completed"
    finally:
        await orchestrator.shutdown()
        await scheduler.shutdown()
        db.dispose()


def test_startup_crash_recovery_pauses_running_workflows_and_resets_tasks(tmp_path: Path) -> None:
    db, conv_id = _init_db(tmp_path)
    scheduler = LocalInferenceScheduler(max_concurrency=1)
    orchestrator = WorkflowOrchestrator(db=db, provider=ScriptedProvider(None), scheduler=scheduler)
    try:
        with db.session() as session:
            ag = session.execute(select(Agent).where(Agent.name == "qa-tester")).scalar_one()
            wf = Workflow(
                conversation_id=conv_id,
                title="Interrupted",
                goal="Goal",
                status="running",
            )
            session.add(wf)
            session.flush()
            t1 = Task(
                workflow_id=wf.id,
                task_key="t1",
                title="Active",
                description="Active",
                assigned_agent_id=ag.id,
                status="running",
            )
            t2 = Task(
                workflow_id=wf.id,
                task_key="t2",
                title="Queued",
                description="Queued",
                assigned_agent_id=ag.id,
                status="queued",
            )
            session.add_all([t1, t2])
            session.commit()
            wf_id, t1_id, t2_id = wf.id, t1.id, t2.id

        recovered = orchestrator.recover_interrupted_workflows()
        assert recovered == 1

        with db.session() as session:
            assert session.get(Workflow, wf_id).status == "paused"
            assert session.get(Task, t1_id).status == "ready"
            assert session.get(Task, t2_id).status == "ready"
    finally:
        db.dispose()


@pytest.mark.asyncio
async def test_resume_reconstructs_direct_mention_hints_before_plan(tmp_path: Path) -> None:
    db, conv_id = _init_db(tmp_path)
    scheduler = LocalInferenceScheduler(max_concurrency=1)

    async def handler(messages, cancel_event):
        yield ProviderStreamChunk(delta="Resumed output ok", done=True)

    orchestrator = WorkflowOrchestrator(
        db=db, provider=ScriptedProvider(handler), scheduler=scheduler
    )
    try:
        from app.models.workflow import MessageMention

        with db.session() as session:
            fe = session.execute(
                select(Agent).where(Agent.name == "frontend-developer")
            ).scalar_one()
            qa = session.execute(select(Agent).where(Agent.name == "qa-tester")).scalar_one()
            msg = Message(
                conversation_id=conv_id,
                sender_type="user",
                content="@frontend-developer @qa-tester check",
            )
            session.add(msg)
            session.flush()
            session.add_all(
                [
                    MessageMention(
                        message_id=msg.id,
                        mention_text="@frontend-developer",
                        mention_type="agent",
                        target_agent_id=fe.id,
                    ),
                    MessageMention(
                        message_id=msg.id,
                        mention_text="@qa-tester",
                        mention_type="agent",
                        target_agent_id=qa.id,
                    ),
                ]
            )
            wf = Workflow(
                conversation_id=conv_id,
                trigger_message_id=msg.id,
                mode="direct_mentions",
                title="Interrupted before plan",
                goal="@frontend-developer @qa-tester check",
                status="paused",
                current_step=1,
            )
            session.add(wf)
            session.commit()
            wf_id = wf.id

        await orchestrator.resume_workflow(wf_id)
        await orchestrator.wait_for_workflow(wf_id)

        with db.session() as session:
            wf_after = session.get(Workflow, wf_id)
            assert wf_after is not None and wf_after.status == "completed"
            tasks = list(session.execute(select(Task).where(Task.workflow_id == wf_id)).scalars())
            assert len(tasks) == 2
            assert all(t.status == "completed" for t in tasks)
    finally:
        await orchestrator.shutdown()
        await scheduler.shutdown()
        db.dispose()
