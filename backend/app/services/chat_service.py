import asyncio
import json
import re
import sqlite3
import uuid
from contextlib import closing
from datetime import UTC, datetime, timedelta
from dataclasses import replace
from collections.abc import Callable
from contextlib import aclosing
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.agents.runtime import BaseAgent, load_enabled_agent, resolve_model_name
from app.core.errors import AppError
from app.core.logging import get_logger, redact_secrets
from app.core.secrets import BaseSecretStore, InMemorySecretStore
from app.database.base import utc_now_iso
from app.database.session import DatabaseManager
from app.models.agent import Agent
from app.models.agent_run import AgentRun
from app.models.cloud_provider import CloudProvider
from app.models.conversation import Conversation
from app.models.message import Message
from app.models.project import Project
from app.models.usage import ModelUsage
from app.models.workflow import MessageMention
from app.orchestration.mentions import resolve_mentions
from app.providers.base import BaseProvider
from app.providers.litellm_provider import LiteLLMCloudProvider
from app.routing.router import get_current_month_cloud_spend, resolve_route
from app.routing.scheduler import LocalInferenceScheduler, SchedulerJob
from app.schemas.chat import ChatStreamRequest
from app.services.settings_service import SettingsService

logger = get_logger("kiln.chat")

MAX_HISTORY_MESSAGES = 20


def repeated_prose(text: str) -> bool:
    """Detect three consecutive copies of a long sentence outside code blocks."""
    if len(text) < 150 or text.count("```") % 2:
        return False
    tail = text[-4096:].rsplit("```", 1)[-1]
    sentences = re.findall(r"[^.!?\n]+[.!?]", tail)
    if len(sentences) < 3:
        return False
    a, b, c = (" ".join(s.casefold().split()) for s in sentences[-3:])
    return len(a.split()) >= 10 and a == b == c


def _search_local_history(rows: list[Message], limit: int) -> list[Message]:
    """Keep the latest part of the exchange and rank older messages in memory."""
    if len(rows) <= limit or limit < 3:
        return rows[-limit:]
    terms = list(dict.fromkeys(re.findall(r"\w{3,64}", rows[-1].content[:2048].lower())))[:12]
    if not terms:
        return rows[-limit:]
    recent = (limit + 1) // 2
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("PRAGMA temp_store = MEMORY")
        db.execute("CREATE VIRTUAL TABLE history USING fts5(body)")
        db.executemany("INSERT INTO history(rowid, body) VALUES (?, ?)",
                       ((i, row.content[:4096]) for i, row in enumerate(rows[:-recent], 1)))
        matches = db.execute(
            "SELECT rowid FROM history WHERE history MATCH ? ORDER BY rank, rowid DESC LIMIT ?",
            (" OR ".join(f'"{word}"' for word in terms), limit - recent),
        )
        selected = {row_id - 1 for row_id, in matches}
    for index in range(len(rows) - 1, -1, -1):
        if len(selected) >= limit:
            break
        selected.add(index)
    return [rows[index] for index in sorted(selected)]


def build_prompt_history(
    session: Session,
    conversation_id: str,
    exclude_message_id: str,
    before_created_at: str | None = None,
    max_messages: int = MAX_HISTORY_MESSAGES,
    context_source: str = "recent",
    history_days: int = 0,
) -> list[dict[str, str]]:
    stmt = select(Message).where(
        Message.conversation_id == conversation_id,
        Message.id != exclude_message_id,
        Message.status == "completed",
        Message.message_type == "text",
        Message.sender_type.in_(["user", "assistant"]),
    )
    if before_created_at is not None:
        stmt = stmt.where(Message.created_at <= before_created_at)
    if history_days:
        anchor = datetime.fromisoformat(before_created_at) if before_created_at else datetime.now(UTC)
        stmt = stmt.where(Message.created_at >= (anchor - timedelta(days=history_days)).isoformat())
    limit = max(1, max_messages)
    count = max(limit, 500) if context_source == "fts5" else limit
    rows = list(session.scalars(stmt.order_by(Message.created_at.desc()).limit(count)))
    rows.reverse()
    trimmed = _search_local_history(rows, limit) if context_source == "fts5" else rows
    return [{"role": m.sender_type, "content": m.content} for m in trimmed
            if m.sender_type != "assistant" or not repeated_prose(m.content)]


def prepare_and_enqueue_chat(
    db: DatabaseManager,
    provider: BaseProvider,
    scheduler: LocalInferenceScheduler,
    conversation_id: str,
    payload: ChatStreamRequest,
    *,
    cloud_provider: LiteLLMCloudProvider | None = None,
    secret_store: BaseSecretStore | None = None,
) -> SchedulerJob:
    effective_secrets = secret_store or InMemorySecretStore()
    effective_cloud = cloud_provider or LiteLLMCloudProvider()
    with db.session() as session:
        conv = session.get(Conversation, conversation_id)
        if conv is None:
            raise AppError("NOT_FOUND", f"Conversation {conversation_id} not found.", 404)

        settings = SettingsService.get_all(session)
        mode = conv.policy.get("mode") or (settings.agent_mode if payload.agent_id else None)
        if mode and mode != "local" and settings.ai_mode == "local":
            raise AppError("LOCAL_ONLY", "Ubah mode global di Rute model atau pilih Lokal untuk grup ini.", 403)
        if mode:
            settings = settings.model_copy(update={"ai_mode": mode})
        ollama_base_url = settings.ollama_base_url
        now = utc_now_iso()
        history_cutoff: str | None = None
        effective_agent_id = payload.agent_id

        if payload.retry_assistant_message_id:
            assistant_msg = session.get(Message, payload.retry_assistant_message_id)
            if (
                assistant_msg is None
                or assistant_msg.conversation_id != conversation_id
                or assistant_msg.sender_type != "assistant"
            ):
                raise AppError(
                    "NOT_FOUND",
                    "Assistant message to retry was not found in this conversation.",
                    404,
                )
            if assistant_msg.status == "streaming":
                raise AppError(
                    "CONFLICT",
                    "This assistant message is already streaming.",
                    409,
                )
            if effective_agent_id is None and assistant_msg.sender_id:
                if session.get(Agent, assistant_msg.sender_id) is not None:
                    effective_agent_id = assistant_msg.sender_id
            history_cutoff = assistant_msg.created_at
        else:
            assistant_msg = None

        conv.require_member(effective_agent_id)
        agent: BaseAgent | None = (
            load_enabled_agent(session, effective_agent_id) if effective_agent_id else None
        )
        coding = agent and session.get(Agent, agent.id).category == "development"
        local_candidate: str | None = None
        try:
            local_candidate = resolve_model_name(
                explicit_model=conv.policy.get("models", {}).get(effective_agent_id)
                or (payload.model_name if payload.provider == "ollama" else None),
                agent=agent,
                conversation_default_model=conv.default_model_name,
                app_default_model=(settings.coding_model if coding else None) or settings.default_model,
            )
        except AppError:
            local_candidate = None

        route = resolve_route(
            session,
            settings=settings,
            secrets=effective_secrets,
            project_id=conv.project_id,
            requested_provider=payload.provider,
            local_model_name=local_candidate,
            explicit_model_name=payload.model_name if payload.provider != "ollama" else None,
        )
        target = route.cloud_target or route.fallback_cloud_target
        consent = payload.cloud_consent
        if target and not (
            consent and consent.provider_id == target.provider_id
            and consent.model_name == target.model_name and consent.api_base == target.api_base
            and consent.provider_type == target.provider_type
        ):
            if route.cloud_target:
                raise AppError("CLOUD_CONSENT_REQUIRED", "Tinjau tujuan cloud sebelum mengirim.", 403)
            route = replace(route, fallback_cloud_target=None, routing_reason="local_without_cloud_consent")
        conv_project_id = conv.project_id
        model_name = route.model_name
        active_provider_name = route.provider_name
        temperature = (
            payload.temperature
            if payload.temperature is not None
            else (agent.config.temperature if agent else None)
        )
        num_ctx = agent.config.context_policy.max_context_tokens if agent else None
        if conv.context_limit or settings.context_limit < 32768:
            num_ctx = min(num_ctx or 32768, conv.context_limit or 32768, settings.context_limit)
        max_hist = (
            agent.config.context_policy.max_history_messages if agent else MAX_HISTORY_MESSAGES
        )

        msg_meta: dict[str, Any] = {
            "model_name": model_name,
            "provider": active_provider_name,
            "routing_mode": route.routing_mode,
            "routing_reason": route.routing_reason,
            "fallback_used": False,
        }
        if agent is not None:
            msg_meta["agent_name"] = agent.display_name
            msg_meta["agent_role"] = agent.role
            msg_meta["agent_avatar"] = agent.avatar_key

        if assistant_msg is not None:
            assistant_msg.content = ""
            assistant_msg.status = "streaming"
            assistant_msg.message_type = "text"
            assistant_msg.sender_id = agent.id if agent else None
            assistant_msg.metadata_json = json.dumps(msg_meta)
            assistant_msg_id = assistant_msg.id
        else:
            assert payload.content is not None
            user_msg = Message(
                id=str(uuid.uuid4()),
                conversation_id=conversation_id,
                sender_type="user",
                content=payload.content,
                message_type="text",
                status="completed",
                metadata_json="{}",
                created_at=now,
            )
            session.add(user_msg)
            session.flush()

            try:
                mention_res = resolve_mentions(session, payload.content, conv.member_ids)
            except AppError:
                mention_res = None
            if mention_res is not None:
                for m in mention_res.mentions:
                    session.add(
                        MessageMention(
                            message_id=user_msg.id,
                            mention_text=m.mention_text,
                            mention_type=m.mention_type,
                            target_agent_id=m.agent_id,
                            created_at=now,
                        )
                    )
                session.flush()

            assistant_msg = Message(
                id=str(uuid.uuid4()),
                conversation_id=conversation_id,
                sender_type="assistant",
                sender_id=agent.id if agent else None,
                content="",
                message_type="text",
                status="streaming",
                metadata_json=json.dumps(msg_meta),
                created_at=utc_now_iso(),
            )
            session.add(assistant_msg)
            session.flush()
            assistant_msg_id = assistant_msg.id

        agent_run_id: str | None = None
        if agent is not None:
            agent_run_id = str(uuid.uuid4())
            session.add(
                AgentRun(
                    id=agent_run_id,
                    agent_id=agent.id,
                    conversation_id=conversation_id,
                    message_id=assistant_msg_id,
                    run_type="chat",
                    status="queued",
                    model_provider=active_provider_name,
                    model_name=model_name,
                    created_at=utc_now_iso(),
                )
            )

        if conv.conversation_type != "group":
            conv.default_model_provider = active_provider_name
            conv.default_model_name = model_name
        if not payload.retry_assistant_message_id and payload.update_default_agent:
            conv.default_agent_id = effective_agent_id
        conv.updated_at = utc_now_iso()
        session.commit()

        raw_history = build_prompt_history(
            session,
            conversation_id,
            assistant_msg_id,
            before_created_at=history_cutoff,
            max_messages=max_hist,
            context_source=(conv.policy.get("context_source", "recent")
                            if not (route.cloud_target or route.fallback_cloud_target) else "recent"),
            history_days=conv.policy.get("history_days", 0),
        )
        if conv.memory_enabled and conv.group_memory:
            raw_history.insert(0, {"role": "user", "content": "Catatan grup:\n" + conv.group_memory})
        history = agent.build_messages(raw_history) if agent else raw_history
        if agent and agent.name == "manager" and conv.member_ids:
            roster = session.scalars(select(Agent).where(Agent.id.in_(conv.member_ids), Agent.enabled.is_(True)))
            history[0]["content"] += "\nPengguna adalah klien. Anggota aktif grup ini saja: " + ", ".join(a.display_name for a in roster)

    def mark_run_working() -> None:
        if agent_run_id is None:
            return
        with db.session() as session:
            run = session.get(AgentRun, agent_run_id)
            if run is not None:
                run.status = "working"
                run.started_at = utc_now_iso()
                session.commit()

    def on_cancelled_queued() -> None:
        _finalize_message_and_usage(
            db=db,
            conversation_id=conversation_id,
            message_id=assistant_msg_id,
            agent_run_id=agent_run_id,
            base_meta=msg_meta,
            content="",
            status="cancelled",
            provider=active_provider_name,
            model_name=model_name,
            input_tokens=None,
            output_tokens=None,
            latency_ms=None,
            error_text=None,
            routing_mode=route.routing_mode,
            routing_reason=route.routing_reason,
            fallback_used=False,
        )

    async def runner(
        cancel_event: asyncio.Event,
        publish: Callable[[str, dict[str, Any]], None],
    ) -> None:
        chunks_acc: list[str] = []
        input_tokens: int | None = None
        output_tokens: int | None = None
        latency_ms: int | None = None
        cost_amount: float | None = None
        cost_currency: str | None = None
        cost_is_estimated = False
        used_provider = active_provider_name
        used_model = model_name
        used_reason = route.routing_reason
        fallback_used = False
        saw_done = False

        async def _consume_cloud(target, *, is_fallback: bool = False) -> None:
            nonlocal input_tokens, output_tokens, latency_ms, saw_done
            nonlocal cost_amount, cost_currency, cost_is_estimated
            # Just-in-time policy, budget, and secret check (prevents TOCTOU bypass)
            with db.session() as check_session:
                live_settings = SettingsService.get_all(check_session)
                if conv_project_id:
                    proj = check_session.get(Project, conv_project_id)
                    if proj is not None and proj.local_only:
                        raise RuntimeError("Cloud inference blocked: project is set to Local-Only.")
                live_group = check_session.get(Conversation, conversation_id)
                if not live_group or live_group.policy.get("mode") == "local":
                    raise RuntimeError("Grup tidak tersedia untuk cloud.")
                budget = live_group.policy.get("cloud_budget")
                if budget is not None:
                    amount = check_session.scalar(select(func.sum(ModelUsage.cost_amount)).where(
                        ModelUsage.conversation_id == conversation_id
                    )) or 0
                    if amount >= budget:
                        raise RuntimeError("Anggaran cloud grup tercapai.")
                if live_settings.ai_mode == "local":
                    raise RuntimeError("Cloud inference blocked: app AI Mode is Local.")
                if is_fallback and not live_settings.allow_cloud_fallback:
                    raise RuntimeError("Cloud fallback disabled in Settings.")
                if live_settings.monthly_budget_usd is not None:
                    spent = get_current_month_cloud_spend(check_session)
                    if spent >= live_settings.monthly_budget_usd:
                        raise RuntimeError(
                            f"Monthly cloud budget "
                            f"(${live_settings.monthly_budget_usd:.2f}) exceeded."
                        )
                cp_row = check_session.get(CloudProvider, target.provider_id)
                if cp_row is None or not cp_row.enabled:
                    raise RuntimeError("Cloud provider was disabled or deleted.")
                if cp_row.api_base != target.api_base or cp_row.provider_type != target.provider_type:
                    raise RuntimeError("Cloud destination changed. Review the provider again.")
                live_key = effective_secrets.get_secret(cp_row.secret_ref)
                if not live_key or not live_key.strip():
                    raise RuntimeError("Cloud provider API key is missing.")
                if is_fallback and agent_run_id is not None:
                    run_row = check_session.get(AgentRun, agent_run_id)
                    if run_row is not None:
                        run_row.model_provider = target.provider_name
                        run_row.model_name = target.model_name
                        check_session.commit()

            import re
            cloud_history = []
            for entry in history:
                content = redact_secrets(entry["content"]).replace(live_key, "[REDACTED]")
                if not live_settings.allow_cloud_code:
                    content = re.sub(r"```[\s\S]*?(?:```|$)", "[KODE DISARING]", content)
                    content = re.sub(r"(?s)\[Lampiran Kiln\].*", "[LAMPIRAN DISARING]", content)
                cloud_history.append({**entry, "content": content})
            async with aclosing(
                effective_cloud.stream_chat(
                    provider_type=target.provider_type,
                    model_name=target.model_name,
                    messages=cloud_history,
                    api_key=live_key.strip(),
                    api_base=target.api_base,
                    temperature=temperature,
                    cancel_event=cancel_event,
                )
            ) as cstream:
                async for chunk in cstream:
                    if cancel_event.is_set():
                        break
                    if chunk.delta:
                        chunks_acc.append(chunk.delta)
                        publish("token", {"delta": chunk.delta})
                    if chunk.done:
                        saw_done = True
                        input_tokens = chunk.input_tokens
                        output_tokens = chunk.output_tokens
                        latency_ms = chunk.latency_ms
                        cost_amount = chunk.cost_amount
                        cost_currency = chunk.cost_currency
                        cost_is_estimated = chunk.cost_is_estimated
                        break

        try:
            if route.target_kind == "cloud" and route.cloud_target is not None:
                await _consume_cloud(route.cloud_target)
            else:
                try:
                    async with aclosing(
                        provider.stream_chat(
                            base_url=ollama_base_url,
                            model_name=model_name,
                            messages=history,
                            temperature=temperature,
                            cancel_event=cancel_event,
                            num_ctx=num_ctx,
                        )
                    ) as stream:
                        async for chunk in stream:
                            if cancel_event.is_set():
                                break
                            if chunk.delta:
                                chunks_acc.append(chunk.delta)
                                if any(ch in chunk.delta for ch in ".!?") and repeated_prose("".join(chunks_acc)):
                                    raise AppError("REPEATED_OUTPUT", "Ollama mengulang kalimat. Respons dihentikan. Coba lagi dengan model lain.", 422)
                                publish("token", {"delta": chunk.delta})
                            if chunk.done:
                                saw_done = True
                                input_tokens = chunk.input_tokens
                                output_tokens = chunk.output_tokens
                                latency_ms = chunk.latency_ms
                                break
                except Exception:
                    if (
                        not cancel_event.is_set()
                        and not chunks_acc
                        and route.fallback_cloud_target is not None
                    ):
                        fb = route.fallback_cloud_target
                        used_provider = fb.provider_name
                        used_model = fb.model_name
                        used_reason = "local_failed_cloud_fallback"
                        fallback_used = True
                        msg_meta["provider"] = used_provider
                        msg_meta["model_name"] = used_model
                        msg_meta["routing_reason"] = used_reason
                        msg_meta["fallback_used"] = True
                        await _consume_cloud(fb, is_fallback=True)
                    else:
                        raise

            full_text = "".join(chunks_acc)

            if cancel_event.is_set():
                _finalize_message_and_usage(
                    db=db,
                    conversation_id=conversation_id,
                    message_id=assistant_msg_id,
                    agent_run_id=agent_run_id,
                    base_meta=msg_meta,
                    content=full_text,
                    status="cancelled",
                    provider=used_provider,
                    model_name=used_model,
                    input_tokens=input_tokens,
                    output_tokens=output_tokens,
                    latency_ms=latency_ms,
                    error_text=None,
                    cost_amount=cost_amount,
                    cost_currency=cost_currency,
                    cost_is_estimated=cost_is_estimated,
                    routing_mode=route.routing_mode,
                    routing_reason=used_reason,
                    fallback_used=fallback_used,
                )
                publish(
                    "cancelled",
                    {"message_id": assistant_msg_id, "partial_content": full_text},
                )
                return

            if not saw_done:
                err_msg = "Upstream stream ended unexpectedly before completion."
                _finalize_message_and_usage(
                    db=db,
                    conversation_id=conversation_id,
                    message_id=assistant_msg_id,
                    agent_run_id=agent_run_id,
                    base_meta=msg_meta,
                    content=full_text,
                    status="failed",
                    provider=used_provider,
                    model_name=used_model,
                    input_tokens=input_tokens,
                    output_tokens=output_tokens,
                    latency_ms=latency_ms,
                    error_text=err_msg,
                    cost_amount=cost_amount,
                    cost_currency=cost_currency,
                    cost_is_estimated=cost_is_estimated,
                    routing_mode=route.routing_mode,
                    routing_reason=used_reason,
                    fallback_used=fallback_used,
                )
                publish(
                    "error",
                    {
                        "code": "PROVIDER_UNAVAILABLE",
                        "message": err_msg,
                        "message_id": assistant_msg_id,
                    },
                )
                return

            _finalize_message_and_usage(
                db=db,
                conversation_id=conversation_id,
                message_id=assistant_msg_id,
                agent_run_id=agent_run_id,
                base_meta=msg_meta,
                content=full_text,
                status="completed",
                provider=used_provider,
                model_name=used_model,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                latency_ms=latency_ms,
                error_text=None,
                cost_amount=cost_amount,
                cost_currency=cost_currency,
                cost_is_estimated=cost_is_estimated,
                routing_mode=route.routing_mode,
                routing_reason=used_reason,
                fallback_used=fallback_used,
            )
            publish(
                "done",
                {
                    "message_id": assistant_msg_id,
                    "agent_id": agent.id if agent else None,
                    "agent_run_id": agent_run_id,
                    "content": full_text,
                    "provider": used_provider,
                    "model_name": used_model,
                    "routing_reason": used_reason,
                    "fallback_used": fallback_used,
                    "usage": {
                        "input_tokens": input_tokens,
                        "output_tokens": output_tokens,
                        "latency_ms": latency_ms,
                        "cost_amount": cost_amount,
                        "cost_currency": cost_currency,
                        "status": "completed",
                    },
                },
            )
        except asyncio.CancelledError:
            partial = "".join(chunks_acc)
            _finalize_message_and_usage(
                db=db,
                conversation_id=conversation_id,
                message_id=assistant_msg_id,
                agent_run_id=agent_run_id,
                base_meta=msg_meta,
                content=partial,
                status="cancelled",
                provider=used_provider,
                model_name=used_model,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                latency_ms=latency_ms,
                error_text=None,
                cost_amount=cost_amount,
                cost_currency=cost_currency,
                cost_is_estimated=cost_is_estimated,
                routing_mode=route.routing_mode,
                routing_reason=used_reason,
                fallback_used=fallback_used,
            )
            publish(
                "cancelled",
                {"message_id": assistant_msg_id, "partial_content": partial},
            )
            return
        except Exception as exc:
            partial = "".join(chunks_acc)
            err_msg = redact_secrets(str(exc) or "Provider streaming failed.")
            logger.warning("Chat stream failed conversation=%s error=%s", conversation_id, err_msg)
            _finalize_message_and_usage(
                db=db,
                conversation_id=conversation_id,
                message_id=assistant_msg_id,
                agent_run_id=agent_run_id,
                base_meta=msg_meta,
                content=partial,
                status="failed",
                provider=used_provider,
                model_name=used_model,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                latency_ms=latency_ms,
                error_text=err_msg,
                cost_amount=cost_amount,
                cost_currency=cost_currency,
                cost_is_estimated=cost_is_estimated,
                routing_mode=route.routing_mode,
                routing_reason=used_reason,
                fallback_used=fallback_used,
            )
            publish(
                "error",
                {
                    "code": "PROVIDER_UNAVAILABLE",
                    "message": err_msg,
                    "message_id": assistant_msg_id,
                },
            )

    return scheduler.enqueue(
        conversation_id=conversation_id,
        message_id=assistant_msg_id,
        model_name=model_name,
        runner=runner,
        agent_id=agent.id if agent else None,
        agent_name=agent.display_name if agent else None,
        agent_run_id=agent_run_id,
        on_started=mark_run_working,
        on_cancelled_queued=on_cancelled_queued,
    )


def _finalize_message_and_usage(
    db: DatabaseManager,
    conversation_id: str,
    message_id: str,
    agent_run_id: str | None,
    base_meta: dict[str, Any],
    content: str,
    status: str,
    provider: str,
    model_name: str,
    input_tokens: int | None,
    output_tokens: int | None,
    latency_ms: int | None,
    error_text: str | None,
    *,
    cost_amount: float | None = None,
    cost_currency: str | None = None,
    cost_is_estimated: bool = False,
    routing_mode: str | None = None,
    routing_reason: str | None = None,
    fallback_used: bool = False,
) -> None:
    with db.session() as session:
        now = utc_now_iso()
        if agent_run_id is not None:
            run = session.get(AgentRun, agent_run_id)
            if run is not None:
                run.status = status
                run.finished_at = now
                if error_text:
                    run.error_json = json.dumps({"message": error_text})

        conv = session.get(Conversation, conversation_id)
        if conv is None:
            session.commit()
            return

        msg = session.get(Message, message_id)
        if msg is not None:
            msg.content = content
            msg.status = status
            meta = dict(base_meta)
            if error_text:
                meta["error"] = error_text
            msg.metadata_json = json.dumps(meta)

        session.add(
            ModelUsage(
                id=str(uuid.uuid4()),
                message_id=message_id if msg is not None else None,
                conversation_id=conversation_id,
                agent_run_id=agent_run_id,
                provider=provider,
                model_name=model_name,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                cached_tokens=None,
                cost_amount=cost_amount,
                cost_currency=cost_currency,
                latency_ms=latency_ms,
                status=status,
                routing_mode=routing_mode,
                routing_reason=routing_reason,
                fallback_used=fallback_used,
                cost_is_estimated=cost_is_estimated,
                created_at=now,
            )
        )
        conv.updated_at = now
        session.commit()
