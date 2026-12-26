import json
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import inspect, select

from app.agents.builtins import BUILTIN_AGENTS
from app.database.seed import recover_interrupted_runs, seed_builtin_agents, seed_defaults
from app.database.session import DatabaseManager
from app.models.agent import Agent
from app.models.agent_run import AgentRun
from app.models.conversation import Conversation
from app.models.usage import ModelUsage


def _alembic_config(db_path: Path) -> Config:
    backend_dir = Path(__file__).resolve().parents[1]
    cfg = Config(str(backend_dir / "alembic.ini"))
    cfg.set_main_option("script_location", str(backend_dir / "migrations"))
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_path.as_posix()}")
    return cfg


def test_alembic_0002_upgrade_and_downgrade(tmp_path: Path) -> None:
    db_path = tmp_path / "mig3.db"
    cfg = _alembic_config(db_path)

    command.upgrade(cfg, "head")
    db = DatabaseManager(db_path)
    insp = inspect(db.engine)
    tables = set(insp.get_table_names())
    assert {"agents", "agent_model_preferences", "agent_runs"}.issubset(tables)

    usage_cols = {c["name"]: c for c in insp.get_columns("model_usage")}
    assert "agent_run_id" in usage_cols
    assert usage_cols["conversation_id"]["nullable"] is True

    conv_cols = {c["name"] for c in insp.get_columns("conversations")}
    assert "default_agent_id" in conv_cols
    db.dispose()

    command.downgrade(cfg, "0001_phase_1_2_foundation")
    db2 = DatabaseManager(db_path)
    tables_down = set(inspect(db2.engine).get_table_names())
    assert {"agents", "agent_model_preferences", "agent_runs"}.isdisjoint(tables_down)
    db2.dispose()

    command.upgrade(cfg, "head")
    db3 = DatabaseManager(db_path)
    assert {"agents", "agent_model_preferences", "agent_runs"}.issubset(
        set(inspect(db3.engine).get_table_names())
    )
    db3.dispose()


def test_seed_30_builtin_agents_idempotent_and_preserves_edits(tmp_path: Path) -> None:
    assert len(BUILTIN_AGENTS) == 30
    db_path = tmp_path / "seed3.db"
    command.upgrade(_alembic_config(db_path), "head")
    db = DatabaseManager(db_path)
    with db.session() as session:
        seed_defaults(session)
        inserted = seed_builtin_agents(session)
        assert inserted == 30

        mgr = session.get(Agent, "builtin-manager")
        assert mgr is not None
        mgr.system_prompt = "Custom edited manager prompt"
        mgr.enabled = False
        session.commit()

        inserted_again = seed_builtin_agents(session)
        assert inserted_again == 0
        all_agents = session.execute(select(Agent)).scalars().all()
        assert len(all_agents) == 30
        session.refresh(mgr)
        assert mgr.system_prompt == "Custom edited manager prompt"
        assert mgr.enabled is False
    db.dispose()


def test_recover_interrupted_agent_runs_on_startup(tmp_path: Path) -> None:
    db_path = tmp_path / "rec3.db"
    command.upgrade(_alembic_config(db_path), "head")
    db = DatabaseManager(db_path)
    with db.session() as session:
        seed_defaults(session)
        seed_builtin_agents(session)
        r1 = AgentRun(
            id="run-q",
            agent_id="builtin-manager",
            run_type="chat",
            status="queued",
        )
        r2 = AgentRun(
            id="run-w",
            agent_id="builtin-manager",
            run_type="test_prompt",
            status="working",
        )
        session.add_all([r1, r2])
        session.commit()

        recovered = recover_interrupted_runs(session)
        assert recovered == 2
        session.refresh(r1)
        session.refresh(r2)
        assert r1.status == "failed"
        assert r2.status == "failed"
        assert json.loads(r1.error_json or "{}").get("interrupted") is True
    db.dispose()


def test_deleting_custom_agent_sets_conversation_default_null(tmp_path: Path) -> None:
    db_path = tmp_path / "del3.db"
    command.upgrade(_alembic_config(db_path), "head")
    db = DatabaseManager(db_path)
    with db.session() as session:
        seed_defaults(session)
        custom = Agent(
            id="custom-1",
            name="custom-helper",
            display_name="Custom Helper",
            category="custom",
            role="Helper",
            avatar_key="CH",
            system_prompt="Help cleanly.",
            is_builtin=False,
            enabled=True,
        )
        session.add(custom)
        session.flush()
        conv = Conversation(
            id="conv-c1",
            title="With Custom Agent",
            default_agent_id=custom.id,
        )
        session.add(conv)
        usage = ModelUsage(
            id="use-null-conv",
            conversation_id=None,
            provider="ollama",
            model_name="qwen3.5:2b",
            status="completed",
        )
        session.add(usage)
        session.commit()

        session.delete(custom)
        session.commit()
        session.expire_all()
        conv_after = session.get(Conversation, "conv-c1")
        assert conv_after is not None
        assert conv_after.default_agent_id is None
        assert session.get(ModelUsage, "use-null-conv") is not None
    db.dispose()
