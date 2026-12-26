import asyncio
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from pydantic import ValidationError

from app.database.session import DatabaseManager
from app.models.conversation import Conversation
from app.models.workflow import Workflow
from app.orchestration.checkpoint import load_latest_checkpoint, save_checkpoint
from app.orchestration.state import ManagerPlanSchema, PlannedTaskSchema
from app.routing.scheduler import LocalInferenceScheduler


@pytest.mark.asyncio
async def test_scheduler_cancel_queued_only_preserves_active_job() -> None:
    scheduler = LocalInferenceScheduler(max_concurrency=1)
    started = asyncio.Event()
    release = asyncio.Event()
    active_completed = False
    queued_cancelled = False

    async def runner_one(cancel_event, publish):
        nonlocal active_completed
        started.set()
        await release.wait()
        active_completed = not cancel_event.is_set()

    async def runner_two(cancel_event, publish):
        raise AssertionError("Queued job should never start after cancel_queued_only")

    def on_queued_cancelled() -> None:
        nonlocal queued_cancelled
        queued_cancelled = True

    try:
        j1 = scheduler.enqueue(None, None, "qwen", runner_one)
        await started.wait()
        j2 = scheduler.enqueue(
            None, None, "qwen", runner_two, on_cancelled_queued=on_queued_cancelled
        )

        # Must refuse to cancel active job
        assert await scheduler.cancel_queued_only(j1.job_id) is False
        # Must cancel queued job cleanly
        assert await scheduler.cancel_queued_only(j2.job_id) is True

        release.set()
        assert j1.task is not None and j2.task is not None
        await asyncio.gather(j1.task, j2.task)

        assert active_completed is True
        assert queued_cancelled is True
    finally:
        await scheduler.shutdown()


def test_manager_plan_dag_validation_accepts_acyclic_and_rejects_cycles() -> None:
    valid = ManagerPlanSchema(
        title="Build feature",
        tasks=[
            PlannedTaskSchema(
                task_key="t1",
                title="API",
                description="Build API",
                assigned_agent_slug="backend-developer",
            ),
            PlannedTaskSchema(
                task_key="t2",
                title="UI",
                description="Build UI",
                assigned_agent_slug="frontend-developer",
                depends_on=["t1"],
            ),
        ],
    )
    assert len(valid.tasks) == 2

    # Duplicate depends_on keys are deduplicated safely
    deduped = ManagerPlanSchema(
        title="Dedup",
        tasks=[
            PlannedTaskSchema(
                task_key="t1",
                title="API",
                description="API",
                assigned_agent_slug="backend-developer",
            ),
            PlannedTaskSchema(
                task_key="t2",
                title="UI",
                description="UI",
                assigned_agent_slug="frontend-developer",
                depends_on=["t1", "t1"],
            ),
        ],
    )
    assert deduped.tasks[1].depends_on == ["t1"]

    # Self-loop rejected
    with pytest.raises(ValidationError, match="depend on itself"):
        ManagerPlanSchema(
            title="Bad",
            tasks=[
                PlannedTaskSchema(
                    task_key="t1",
                    title="Loop",
                    description="Loop",
                    assigned_agent_slug="backend-developer",
                    depends_on=["t1"],
                )
            ],
        )

    # 2-node cycle rejected
    with pytest.raises(ValidationError, match="cycle"):
        ManagerPlanSchema(
            title="Cycle",
            tasks=[
                PlannedTaskSchema(
                    task_key="t1",
                    title="A",
                    description="A",
                    assigned_agent_slug="backend-developer",
                    depends_on=["t2"],
                ),
                PlannedTaskSchema(
                    task_key="t2",
                    title="B",
                    description="B",
                    assigned_agent_slug="frontend-developer",
                    depends_on=["t1"],
                ),
            ],
        )


def test_checkpoint_roundtrip(tmp_path: Path) -> None:
    db_path = tmp_path / "cp.db"
    backend_root = Path(__file__).resolve().parents[1]
    cfg = Config(str(backend_root / "alembic.ini"))
    cfg.set_main_option("script_location", str(backend_root / "migrations"))
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_path.as_posix()}")
    command.upgrade(cfg, "head")
    db = DatabaseManager(db_path)
    try:
        with db.session() as session:
            conv = Conversation(title="CP Test")
            session.add(conv)
            session.flush()
            wf = Workflow(conversation_id=conv.id, title="WF", goal="Goal")
            session.add(wf)
            session.flush()
            save_checkpoint(
                session,
                workflow_id=wf.id,
                step_number=1,
                node_name="intake",
                state={"current_step": 1},
            )
            save_checkpoint(
                session,
                workflow_id=wf.id,
                step_number=2,
                node_name="plan",
                state={"current_step": 2},
            )
            session.commit()
            latest = load_latest_checkpoint(session, wf.id)
            assert latest is not None
            assert latest.step_number == 2
            assert latest.node_name == "plan"
    finally:
        db.dispose()
