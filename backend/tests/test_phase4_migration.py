from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import inspect

from app.database.session import DatabaseManager
from app.models.conversation import Conversation
from app.models.message import Message
from app.models.workflow import (
    AgentMessage,
    MessageMention,
    Task,
    TaskDependency,
    Workflow,
    WorkflowCheckpoint,
)


def _alembic_cfg(db_path: Path) -> Config:
    backend_root = Path(__file__).resolve().parents[1]
    cfg = Config(str(backend_root / "alembic.ini"))
    cfg.set_main_option("script_location", str(backend_root / "migrations"))
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_path.as_posix()}")
    return cfg


def test_phase4_migration_upgrade_downgrade_and_nullable_project(tmp_path: Path) -> None:
    db_path = tmp_path / "phase4_mig.db"
    cfg = _alembic_cfg(db_path)

    command.upgrade(cfg, "head")
    db = DatabaseManager(db_path)
    try:
        tables = set(inspect(db.engine).get_table_names())
        assert {
            "workflows",
            "tasks",
            "task_dependencies",
            "message_mentions",
            "agent_messages",
            "workflow_checkpoints",
        }.issubset(tables)

        with db.session() as session:
            conv = Conversation(project_id=None, title="General")
            session.add(conv)
            session.flush()
            msg = Message(conversation_id=conv.id, sender_type="user", content="@all hi")
            session.add(msg)
            session.flush()
            wf = Workflow(
                project_id=None,
                conversation_id=conv.id,
                trigger_message_id=msg.id,
                title="Test WF",
                goal="Test goal",
            )
            session.add(wf)
            session.flush()
            t1 = Task(
                workflow_id=wf.id,
                project_id=None,
                task_key="t1",
                title="First",
                description="Do first",
            )
            t2 = Task(
                workflow_id=wf.id,
                project_id=None,
                task_key="t2",
                title="Second",
                description="Do second",
            )
            session.add_all([t1, t2])
            session.flush()
            session.add(TaskDependency(workflow_id=wf.id, task_id=t2.id, depends_on_task_id=t1.id))
            session.add(
                MessageMention(message_id=msg.id, mention_text="@all", mention_type="all")
            )
            session.add(
                AgentMessage(
                    workflow_id=wf.id,
                    conversation_id=conv.id,
                    task_id=t1.id,
                    message_type="plan",
                    payload_json="{}",
                )
            )
            session.add(
                WorkflowCheckpoint(
                    workflow_id=wf.id, step_number=1, node_name="intake", state_json="{}"
                )
            )
            session.commit()

            # Deleting conversation cascades workflow, tasks, deps, agent_messages, checkpoints
            wf_id = wf.id
            t1_id = t1.id
            session.delete(conv)
            session.commit()

        with db.session() as session2:
            assert session2.get(Workflow, wf_id) is None
            assert session2.get(Task, t1_id) is None
    finally:
        db.dispose()

    command.downgrade(cfg, "0002_phase_3_agents")
    db2 = DatabaseManager(db_path)
    try:
        tables_after = set(inspect(db2.engine).get_table_names())
        assert "workflows" not in tables_after
        assert "tasks" not in tables_after
        assert "agent_messages" not in tables_after
    finally:
        db2.dispose()

    command.upgrade(cfg, "head")
