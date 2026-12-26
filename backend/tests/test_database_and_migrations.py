import json
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import inspect, text

from app.database.seed import recover_interrupted_messages, seed_defaults
from app.database.session import DatabaseManager
from app.models.conversation import Conversation
from app.models.message import Message
from app.models.project import Project
from app.models.setting import AppSetting
from app.models.usage import ModelUsage


def _alembic_config(db_path: Path) -> Config:
    backend_dir = Path(__file__).resolve().parents[1]
    cfg = Config(str(backend_dir / "alembic.ini"))
    cfg.set_main_option("script_location", str(backend_dir / "migrations"))
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_path.as_posix()}")
    return cfg


def test_alembic_upgrade_and_downgrade(tmp_path: Path) -> None:
    db_path = tmp_path / "mig.db"
    cfg = _alembic_config(db_path)

    command.upgrade(cfg, "head")
    db = DatabaseManager(db_path)
    inspector = inspect(db.engine)
    tables = set(inspector.get_table_names())
    expected = {
        "workspaces",
        "projects",
        "conversations",
        "messages",
        "model_usage",
        "app_settings",
    }
    assert expected.issubset(tables)
    db.dispose()

    command.downgrade(cfg, "base")
    db2 = DatabaseManager(db_path)
    tables_after_down = set(inspect(db2.engine).get_table_names())
    assert expected.isdisjoint(tables_after_down)
    db2.dispose()

    command.upgrade(cfg, "head")
    db3 = DatabaseManager(db_path)
    assert expected.issubset(set(inspect(db3.engine).get_table_names()))
    db3.dispose()


def test_sqlite_pragmas_enabled(tmp_path: Path) -> None:
    db_path = tmp_path / "pragma.db"
    command.upgrade(_alembic_config(db_path), "head")
    db = DatabaseManager(db_path)
    with db.session() as session:
        fk = session.execute(text("PRAGMA foreign_keys")).scalar()
        jm = session.execute(text("PRAGMA journal_mode")).scalar()
        assert fk == 1
        assert str(jm).lower() == "wal"
    db.dispose()


def test_cascade_and_set_null_constraints(tmp_path: Path) -> None:
    db_path = tmp_path / "fk.db"
    command.upgrade(_alembic_config(db_path), "head")
    db = DatabaseManager(db_path)
    with db.session() as session:
        ws = seed_defaults(session)
        proj = Project(
            id="proj-1",
            workspace_id=ws.id,
            name="Demo",
            root_path="C:/dev/demo",
            description="",
        )
        session.add(proj)
        session.flush()
        conv = Conversation(id="conv-1", project_id=proj.id, title="Chat 1")
        session.add(conv)
        session.flush()
        msg = Message(
            id="msg-1",
            conversation_id=conv.id,
            sender_type="assistant",
            content="hello",
            status="completed",
        )
        session.add(msg)
        session.flush()
        usage = ModelUsage(
            id="use-1",
            message_id=msg.id,
            conversation_id=conv.id,
            provider="ollama",
            model_name="qwen3.5:2b",
            status="completed",
        )
        session.add(usage)
        session.commit()

        session.delete(proj)
        session.commit()
        session.expire_all()
        conv_after = session.get(Conversation, "conv-1")
        assert conv_after is not None
        assert conv_after.project_id is None

        session.delete(conv_after)
        session.commit()
        assert session.get(Message, "msg-1") is None
        assert session.get(ModelUsage, "use-1") is None
    db.dispose()


def test_seed_creates_default_workspace_idempotently(tmp_path: Path) -> None:
    db_path = tmp_path / "seed.db"
    command.upgrade(_alembic_config(db_path), "head")
    db = DatabaseManager(db_path)
    with db.session() as session:
        ws1 = seed_defaults(session)
        ws2 = seed_defaults(session)
        assert ws1.id == ws2.id
        assert ws1.name == "Default Workspace"
        settings_map = {
            row.key: json.loads(row.value_json)
            for row in session.query(AppSetting).all()
        }
        assert settings_map["ollama_base_url"] == "http://127.0.0.1:11434"
        assert settings_map["allow_remote_ollama"] is False
        assert settings_map["max_local_concurrency"] == 1
        assert settings_map["resource_mode"] == "conservative"
    db.dispose()


def test_recover_interrupted_messages_on_startup(tmp_path: Path) -> None:
    db_path = tmp_path / "recover.db"
    command.upgrade(_alembic_config(db_path), "head")
    db = DatabaseManager(db_path)
    with db.session() as session:
        seed_defaults(session)
        conv = Conversation(id="conv-rec", title="Interrupted")
        session.add(conv)
        msg = Message(
            id="msg-stuck",
            conversation_id=conv.id,
            sender_type="assistant",
            content="partial...",
            status="streaming",
        )
        session.add(msg)
        session.commit()

        count = recover_interrupted_messages(session)
        assert count == 1
        session.refresh(msg)
        assert msg.status == "failed"
        meta = json.loads(msg.metadata_json)
        assert meta.get("interrupted") is True
    db.dispose()


def test_upgrade_v6_group_and_recover_from_backup(tmp_path: Path) -> None:
    import sqlite3
    from contextlib import closing

    path = tmp_path / "groups.db"
    backup = tmp_path / "backup.db"
    cfg = _alembic_config(path)
    command.upgrade(cfg, "0006_groups")
    with closing(sqlite3.connect(path)) as original, closing(sqlite3.connect(backup)) as saved:
        original.execute(
            """INSERT INTO conversations
               (id, title, conversation_type, created_at, updated_at, member_ids, default_model_name)
               VALUES ('group-a', 'Alpha', 'group', '1', '1', ?, 'local-model')""",
            (json.dumps(["manager"]),),
        )
        original.execute(
            """INSERT INTO messages
               (id, conversation_id, sender_type, content, message_type, status, metadata_json, created_at)
               VALUES ('m1','group-a','user','hello','text','completed','{}','1')"""
        )
        original.commit()
        original.backup(saved)
    command.upgrade(cfg, "head")
    with closing(sqlite3.connect(path)) as upgraded:
        assert upgraded.execute("SELECT pinned, archived FROM conversations").fetchone() == (0, 0)
        upgraded.execute("UPDATE conversations SET title='Changed'")
        upgraded.commit()
        with closing(sqlite3.connect(backup)) as saved:
            saved.backup(upgraded)
    command.upgrade(cfg, "head")
    with closing(sqlite3.connect(path)) as restored:
        assert restored.execute("PRAGMA integrity_check").fetchone() == ("ok",)
        assert restored.execute("PRAGMA foreign_key_check").fetchall() == []
        assert restored.execute(
            """SELECT c.title, c.default_model_name, c.member_ids, m.content FROM conversations c
               JOIN messages m ON m.conversation_id=c.id"""
        ).fetchone() == ("Alpha", "local-model", json.dumps(["manager"]), "hello")
