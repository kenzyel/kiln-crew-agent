import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from alembic import command
from alembic.config import Config
from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1.router import api_v1_router
from app.api.v1.system import restore_pending
from app.core.config import AppConfig
from app.core.errors import register_exception_handlers
from app.core.logging import configure_logging, get_logger
from app.core.secrets import BaseSecretStore, OSKeyringSecretStore
from app.database.seed import (
    recover_interrupted_messages,
    recover_interrupted_runs,
    seed_builtin_agents,
    seed_defaults,
)
from app.database.session import DatabaseManager
from app.orchestration.orchestrator import WorkflowOrchestrator
from app.providers.base import BaseProvider
from app.providers.litellm_provider import LiteLLMCloudProvider
from app.providers.ollama import OllamaProvider
from app.routing.scheduler import LocalInferenceScheduler
from app.services.settings_service import SettingsService
from app.services.transfers import Transfers
from app.tools.engine import ToolExecutionEngine

logger = get_logger("kiln.main")


def run_migrations(db_path: Path) -> None:
    backend_dir = Path(__file__).resolve().parents[1]
    alembic_cfg = Config(str(backend_dir / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(backend_dir / "migrations"))
    alembic_cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_path.as_posix()}")
    command.upgrade(alembic_cfg, "head")


def create_app(
    settings: AppConfig | None = None,
    provider: BaseProvider | None = None,
    cloud_provider: LiteLLMCloudProvider | None = None,
    secret_store: BaseSecretStore | None = None,
) -> FastAPI:
    configure_logging()
    config = settings or AppConfig()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        db_path = config.resolved_db_path()
        db_path.parent.mkdir(parents=True, exist_ok=True)
        restore_pending(db_path)
        run_migrations(db_path)
        db_manager = DatabaseManager(db_path)
        app.state.db = db_manager
        app.state.transfers = Transfers(db_path.parent / 'model-transfers')
        with db_manager.session() as session:
            seed_defaults(session)
            seed_builtin_agents(session)
            recovered = recover_interrupted_messages(session)
            recovered_runs = recover_interrupted_runs(session)
            if recovered or recovered_runs:
                logger.info(
                    "Recovered %d interrupted messages and %d agent runs on startup",
                    recovered,
                    recovered_runs,
                )
            loaded_settings = SettingsService.get_all(session)
        scheduler = LocalInferenceScheduler(max_concurrency=loaded_settings.max_local_concurrency)
        app.state.scheduler = scheduler
        orchestrator = WorkflowOrchestrator(
            db=db_manager,
            provider=app.state.provider,
            scheduler=scheduler,
        )
        recovered_wfs = orchestrator.recover_interrupted_workflows()
        if recovered_wfs:
            logger.info("Recovered %d interrupted workflows to paused state", recovered_wfs)
        app.state.orchestrator = orchestrator
        tool_engine = ToolExecutionEngine(db=db_manager)
        recovered_tools = tool_engine.recover_interrupted_tool_calls()
        if recovered_tools:
            logger.info("Recovered %d interrupted tool calls on startup", recovered_tools)
        app.state.tool_engine = tool_engine
        try:
            yield
        finally:
            await app.state.transfers.close()
            await tool_engine.shutdown()
            await orchestrator.shutdown()
            await scheduler.shutdown()
            db_manager.dispose()

    app = FastAPI(
        title="Kiln Crew Agent Backend",
        version=config.app_version,
        lifespan=lifespan,
    )
    app.state.config = config
    app.state.provider = provider or OllamaProvider()
    app.state.cloud_provider = cloud_provider or LiteLLMCloudProvider()
    app.state.secret_store = secret_store or OSKeyringSecretStore()

    app.add_middleware(
        CORSMiddleware,
        allow_origins=config.cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "X-Kiln-Token", "X-Correlation-ID"],
    )

    @app.middleware("http")
    async def attach_correlation_id(request: Request, call_next) -> Response:
        cid = request.headers.get("X-Correlation-ID") or str(uuid.uuid4())
        request.state.correlation_id = cid
        response = await call_next(request)
        response.headers["X-Correlation-ID"] = cid
        return response

    register_exception_handlers(app)
    app.include_router(api_v1_router)
    return app


app = create_app()
