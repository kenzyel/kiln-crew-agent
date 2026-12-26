import pytest
from sqlalchemy import select

from app.core.errors import AppError
from app.database.seed import seed_builtin_agents, seed_defaults
from app.database.session import DatabaseManager
from app.models.agent import Agent
from app.models.conversation import Conversation
from app.models.workflow import MessageMention
from app.orchestration.mentions import extract_raw_mentions, resolve_mentions
from app.providers.base import BaseProvider, ModelInfo, ProviderStreamChunk
from app.routing.scheduler import LocalInferenceScheduler
from app.schemas.chat import ChatStreamRequest
from app.services.chat_service import prepare_and_enqueue_chat


class _StubProvider(BaseProvider):
    async def list_models(self, base_url: str) -> list[ModelInfo]:
        return []

    async def check_health(
        self, base_url: str, use_cache: bool = False
    ) -> tuple[bool, str | None]:
        return True, None

    async def stream_chat(
        self,
        base_url: str,
        model_name: str,
        messages: list[dict[str, str]],
        temperature: float | None = None,
        cancel_event=None,
        num_ctx: int | None = None,
    ):
        yield ProviderStreamChunk(
            delta="ok", done=True, input_tokens=5, output_tokens=2, latency_ms=10
        )


def _setup_db(tmp_path) -> DatabaseManager:
    from pathlib import Path

    from alembic import command
    from alembic.config import Config

    db_path = tmp_path / "mentions.db"
    backend_root = Path(__file__).resolve().parents[1]
    cfg = Config(str(backend_root / "alembic.ini"))
    cfg.set_main_option("script_location", str(backend_root / "migrations"))
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_path.as_posix()}")
    command.upgrade(cfg, "head")
    db = DatabaseManager(db_path)
    with db.session() as session:
        seed_defaults(session)
        seed_builtin_agents(session)
    return db


def test_extract_raw_mentions_ignores_code_and_emails_and_trailing_punctuation() -> None:
    text = (
        "Email dev@example.com or `@ignored` and ```\n@codeblock\n``` "
        'then ask @qa-tester. and @"Frontend Developer"!'
    )
    mentions = extract_raw_mentions(text)
    assert [m.token for m in mentions] == ["qa-tester", "Frontend Developer"]


def test_resolve_mentions_modes_and_dedup(tmp_path) -> None:
    db = _setup_db(tmp_path)
    try:
        with db.session() as session:
            r_none = resolve_mentions(session, "Hello world without mentions")
            assert r_none.routing_mode == "none"

            r_single = resolve_mentions(session, "Hey @Frontend, please check layout.")
            assert r_single.routing_mode == "single_agent"
            assert len(r_single.target_agent_ids) == 1
            assert r_single.mentions[0].agent_name == "frontend-developer"

            r_dedup = resolve_mentions(session, "@qa @qa-tester check this")
            assert r_dedup.routing_mode == "single_agent"
            assert len(r_dedup.target_agent_ids) == 1

            r_multi = resolve_mentions(session, "@frontend-developer @backend-developer build API")
            assert r_multi.routing_mode == "direct_mentions"
            assert len(r_multi.target_agent_ids) == 2

            r_all = resolve_mentions(session, "@all @qa-tester build cashier app")
            assert r_all.routing_mode == "manager_orchestrated"
            assert r_all.has_all is True
            assert len(r_all.target_agent_ids) == 1
    finally:
        db.dispose()


def test_resolve_mentions_errors_ambiguous_disabled_unknown(tmp_path) -> None:
    db = _setup_db(tmp_path)
    try:
        with db.session() as session:
            # Ambiguous (@developer matches Frontend/Backend/Fullstack/Mobile Developer)
            with pytest.raises(AppError) as exc_amb:
                resolve_mentions(session, "@developer fix this")
            assert exc_amb.value.code == "MENTION_AMBIGUOUS"
            assert exc_amb.value.status_code == 409
            assert len(exc_amb.value.details["candidates"]) >= 2

            # Unknown
            with pytest.raises(AppError) as exc_unk:
                resolve_mentions(session, "@nonexistent-bot hello")
            assert exc_unk.value.code == "MENTION_NOT_FOUND"
            assert exc_unk.value.status_code == 422

            # Disabled agent
            qa = session.execute(select(Agent).where(Agent.name == "qa-tester")).scalar_one()
            qa.enabled = False
            session.commit()

            with pytest.raises(AppError) as exc_dis:
                resolve_mentions(session, "@qa-tester run tests")
            assert exc_dis.value.code == "AGENT_DISABLED"
            assert exc_dis.value.status_code == 409

            # Disabled manager with @all
            mgr = session.execute(select(Agent).where(Agent.name == "manager")).scalar_one()
            mgr.enabled = False
            session.commit()

            with pytest.raises(AppError) as exc_mgr:
                resolve_mentions(session, "@all plan sprint")
            assert exc_mgr.value.code == "AGENT_DISABLED"
            assert exc_mgr.value.status_code == 409
    finally:
        db.dispose()


@pytest.mark.asyncio
async def test_single_mention_chat_persists_mention_without_hijacking_default_agent(
    tmp_path,
) -> None:
    db = _setup_db(tmp_path)
    scheduler = LocalInferenceScheduler(max_concurrency=1)
    try:
        with db.session() as session:
            fe = session.execute(
                select(Agent).where(Agent.name == "frontend-developer")
            ).scalar_one()
            be = session.execute(
                select(Agent).where(Agent.name == "backend-developer")
            ).scalar_one()
            conv = Conversation(title="Mention Chat", default_agent_id=be.id)
            session.add(conv)
            session.commit()
            conv_id, fe_id, be_id = conv.id, fe.id, be.id

        job = prepare_and_enqueue_chat(
            db=db,
            provider=_StubProvider(),
            scheduler=scheduler,
            conversation_id=conv_id,
            payload=ChatStreamRequest(
                content="@frontend-developer inspect CSS",
                agent_id=fe_id,
                update_default_agent=False,
                model_name="qwen3.5:2b",
            ),
        )
        assert job.task is not None
        await job.task

        with db.session() as session:
            conv_after = session.get(Conversation, conv_id)
            assert conv_after is not None
            assert conv_after.default_agent_id == be_id
            mentions = session.execute(select(MessageMention)).scalars().all()
            assert len(mentions) == 1
            assert mentions[0].target_agent_id == fe_id
            assert mentions[0].mention_type == "agent"
    finally:
        await scheduler.shutdown()
        db.dispose()
