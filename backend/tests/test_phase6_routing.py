from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config

from app.core.errors import AppError
from app.core.secrets import InMemorySecretStore
from app.database.base import utc_now_iso
from app.database.seed import seed_defaults
from app.database.session import DatabaseManager
from app.models.cloud_provider import CloudProvider
from app.models.project import Project
from app.models.usage import ModelUsage
from app.models.workspace import Workspace
from app.routing.router import resolve_route
from app.schemas.setting import SettingsPatch
from app.services.settings_service import SettingsService


def _setup_db(tmp_path: Path) -> DatabaseManager:
    db_path = tmp_path / "routing.db"
    backend_root = Path(__file__).resolve().parents[1]
    cfg = Config(str(backend_root / "alembic.ini"))
    cfg.set_main_option("script_location", str(backend_root / "migrations"))
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_path.as_posix()}")
    command.upgrade(cfg, "head")
    db = DatabaseManager(db_path)
    with db.session() as session:
        seed_defaults(session)
    return db


def test_router_enforces_local_only_project_and_ai_modes_and_budget(tmp_path: Path) -> None:
    db = _setup_db(tmp_path)
    secrets = InMemorySecretStore()
    secrets.set_secret("provider:openai", "sk-test-secret123456")

    try:
        with db.session() as session:
            ws = Workspace(name="W")
            session.add(ws)
            session.flush()
            priv = Project(
                workspace_id=ws.id, name="Priv", root_path=str(tmp_path), local_only=True
            )
            pub = Project(workspace_id=ws.id, name="Pub", root_path=str(tmp_path), local_only=False)
            cp = CloudProvider(
                name="openai",
                display_name="OpenAI",
                provider_type="openai",
                default_model="gpt-4o-mini",
                enabled=True,
                secret_ref="provider:openai",
                key_hint="...3456",
            )
            session.add_all([priv, pub, cp])
            session.commit()

            # 1. Default local mode blocks explicit cloud request
            settings = SettingsService.get_all(session)
            with pytest.raises(AppError) as exc_local:
                resolve_route(
                    session,
                    settings=settings,
                    secrets=secrets,
                    project_id=pub.id,
                    requested_provider="openai",
                    local_model_name="qwen3.5:2b",
                )
            assert exc_local.value.code == "CLOUD_DISABLED_IN_LOCAL_MODE"

            # 2. Switch to hybrid with cloud fallback enabled
            settings = SettingsService.update(
                session,
                SettingsPatch(ai_mode="hybrid", allow_cloud_fallback=True, monthly_budget_usd=5.0),
            )
            dec_hybrid = resolve_route(
                session,
                settings=settings,
                secrets=secrets,
                project_id=pub.id,
                requested_provider="ollama",
                local_model_name="qwen3.5:2b",
            )
            assert dec_hybrid.target_kind == "ollama"
            assert dec_hybrid.fallback_cloud_target is not None
            assert dec_hybrid.fallback_cloud_target.provider_name == "openai"

            # 3. Local-only project blocks cloud fallback AND explicit cloud even in hybrid mode
            dec_priv = resolve_route(
                session,
                settings=settings,
                secrets=secrets,
                project_id=priv.id,
                requested_provider="ollama",
                local_model_name="qwen3.5:2b",
            )
            assert dec_priv.target_kind == "ollama"
            assert dec_priv.fallback_cloud_target is None
            assert dec_priv.routing_reason == "project_local_only_policy"

            with pytest.raises(AppError) as exc_priv:
                resolve_route(
                    session,
                    settings=settings,
                    secrets=secrets,
                    project_id=priv.id,
                    requested_provider="openai",
                    local_model_name="qwen3.5:2b",
                )
            assert exc_priv.value.code == "CLOUD_BLOCKED_BY_PROJECT_POLICY"

            # 4. Budget cap blocks cloud once monthly spend >= budget
            session.add(
                ModelUsage(
                    provider="openai",
                    model_name="gpt-4o-mini",
                    cost_amount=5.25,
                    cost_currency="USD",
                    status="completed",
                    created_at=utc_now_iso(),
                )
            )
            session.commit()

            with pytest.raises(AppError) as exc_budget:
                resolve_route(
                    session,
                    settings=settings,
                    secrets=secrets,
                    project_id=pub.id,
                    requested_provider="openai",
                    local_model_name="qwen3.5:2b",
                )
            assert exc_budget.value.code == "BUDGET_EXCEEDED"
            assert exc_budget.value.status_code == 402
    finally:
        db.dispose()
