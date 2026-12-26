from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import inspect

from app.core.secrets import InMemorySecretStore, make_key_hint
from app.database.session import DatabaseManager
from app.models.cloud_provider import CloudProvider
from app.models.project import Project
from app.models.workspace import Workspace


def _alembic_cfg(db_path: Path) -> Config:
    backend_root = Path(__file__).resolve().parents[1]
    cfg = Config(str(backend_root / "alembic.ini"))
    cfg.set_main_option("script_location", str(backend_root / "migrations"))
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_path.as_posix()}")
    return cfg


def test_phase6_migration_upgrade_downgrade(tmp_path: Path) -> None:
    db_path = tmp_path / "phase6.db"
    cfg = _alembic_cfg(db_path)

    command.upgrade(cfg, "head")
    db = DatabaseManager(db_path)
    try:
        insp = inspect(db.engine)
        assert "cloud_providers" in insp.get_table_names()
        proj_cols = {c["name"] for c in insp.get_columns("projects")}
        assert "local_only" in proj_cols
        usage_cols = {c["name"] for c in insp.get_columns("model_usage")}
        assert {"routing_mode", "routing_reason", "fallback_used", "cost_is_estimated"}.issubset(
            usage_cols
        )

        with db.session() as session:
            ws = Workspace(name="Default")
            session.add(ws)
            session.flush()
            p = Project(
                workspace_id=ws.id, name="Private", root_path=str(tmp_path), local_only=True
            )
            cp = CloudProvider(
                name="openai",
                display_name="OpenAI",
                provider_type="openai",
                default_model="gpt-4o-mini",
                enabled=True,
                secret_ref="provider:openai",
                key_hint="...1234",
            )
            session.add_all([p, cp])
            session.commit()
    finally:
        db.dispose()

    command.downgrade(cfg, "0004_phase_5_coding_workspace")
    db2 = DatabaseManager(db_path)
    try:
        assert "cloud_providers" not in inspect(db2.engine).get_table_names()
    finally:
        db2.dispose()

    command.upgrade(cfg, "head")


def test_secret_store_never_exposes_plaintext_hint() -> None:
    store = InMemorySecretStore()
    store.set_secret("provider:openai", "sk-live-secret9876")
    assert store.has_secret("provider:openai") is True
    assert store.get_secret("provider:openai") == "sk-live-secret9876"
    assert make_key_hint("sk-live-secret9876") == "...9876"
    store.delete_secret("provider:openai")
    assert store.has_secret("provider:openai") is False
