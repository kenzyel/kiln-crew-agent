import json
import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.agents.builtins import BUILTIN_AGENTS_BY_ID
from app.core.errors import AppError
from app.database.base import utc_now_iso
from app.models.agent import Agent, AgentModelPreference
from app.models.agent_run import AgentRun
from app.models.usage import ModelUsage
from app.schemas.agent import (
    AgentConfigSchema,
    AgentCreate,
    AgentModelPrefIn,
    AgentModelPrefOut,
    AgentOut,
    AgentRunOut,
    AgentUpdate,
)


def _parse_config(raw_json: str) -> AgentConfigSchema:
    try:
        data = json.loads(raw_json or "{}")
    except json.JSONDecodeError:
        data = {}
    return AgentConfigSchema.model_validate(data)


def _replace_model_prefs(
    session: Session,
    agent_id: str,
    prefs: list[AgentModelPrefIn],
) -> None:
    existing = (
        session.execute(
            select(AgentModelPreference).where(AgentModelPreference.agent_id == agent_id)
        )
        .scalars()
        .all()
    )
    for row in existing:
        session.delete(row)
    session.flush()

    now = utc_now_iso()
    seen_priorities: set[int] = set()
    for p in prefs:
        if p.priority in seen_priorities:
            continue
        seen_priorities.add(p.priority)
        session.add(
            AgentModelPreference(
                id=str(uuid.uuid4()),
                agent_id=agent_id,
                priority=p.priority,
                provider=p.provider,
                model_name=p.model_name.strip() if p.model_name else None,
                created_at=now,
                updated_at=now,
            )
        )


def _unique_copy_slug(session: Session, base_name: str) -> str:
    candidate = f"{base_name}-copy"
    if session.execute(select(Agent.id).where(Agent.name == candidate)).scalar() is None:
        return candidate
    idx = 2
    while True:
        cand = f"{base_name}-copy-{idx}"
        if session.execute(select(Agent.id).where(Agent.name == cand)).scalar() is None:
            return cand
        idx += 1


class AgentService:
    @staticmethod
    def to_out(session: Session, agent: Agent) -> AgentOut:
        prefs = (
            session.execute(
                select(AgentModelPreference)
                .where(AgentModelPreference.agent_id == agent.id)
                .order_by(AgentModelPreference.priority.asc())
            )
            .scalars()
            .all()
        )
        total_runs = (
            session.execute(
                select(func.count(AgentRun.id)).where(AgentRun.agent_id == agent.id)
            ).scalar()
            or 0
        )
        latest_run = (
            session.execute(
                select(AgentRun)
                .where(AgentRun.agent_id == agent.id)
                .order_by(AgentRun.created_at.desc())
                .limit(1)
            )
            .scalars()
            .first()
        )
        live_status = "idle"
        if latest_run is not None and latest_run.status in {"queued", "working"}:
            live_status = latest_run.status

        return AgentOut(
            id=agent.id,
            name=agent.name,
            display_name=agent.display_name,
            category=agent.category,
            role=agent.role,
            description=agent.description,
            avatar_key=agent.avatar_key,
            system_prompt=agent.system_prompt,
            prompt_version=agent.prompt_version,
            is_builtin=agent.is_builtin,
            enabled=agent.enabled,
            config=_parse_config(agent.config_json),
            model_preferences=[
                AgentModelPrefOut(
                    priority=p.priority,
                    provider=p.provider,
                    model_name=p.model_name,
                )
                for p in prefs
            ],
            live_status=live_status,
            total_runs=int(total_runs),
            last_run_at=latest_run.created_at if latest_run else None,
            created_at=agent.created_at,
            updated_at=agent.updated_at,
        )

    @staticmethod
    def list_agents(
        session: Session,
        category: str | None = None,
        enabled: bool | None = None,
        search: str | None = None,
    ) -> list[AgentOut]:
        stmt = select(Agent).order_by(Agent.is_builtin.desc(), Agent.display_name.asc())
        if category:
            stmt = stmt.where(Agent.category == category)
        if enabled is not None:
            stmt = stmt.where(Agent.enabled == enabled)
        rows = session.execute(stmt).scalars().all()
        if search:
            q = search.strip().lower()
            rows = [
                r
                for r in rows
                if q in r.name.lower()
                or q in r.display_name.lower()
                or q in r.role.lower()
                or q in (r.description or "").lower()
            ]
        return [AgentService.to_out(session, row) for row in rows]

    @staticmethod
    def get_agent(session: Session, agent_id: str) -> AgentOut:
        agent = session.get(Agent, agent_id)
        if agent is None:
            raise AppError("NOT_FOUND", f"Agent {agent_id} not found.", 404)
        return AgentService.to_out(session, agent)

    @staticmethod
    def create_agent(session: Session, payload: AgentCreate) -> AgentOut:
        exists = session.execute(select(Agent.id).where(Agent.name == payload.name)).scalar()
        if exists is not None:
            raise AppError("CONFLICT", f"Agent slug '{payload.name}' already exists.", 409)

        now = utc_now_iso()
        agent = Agent(
            id=str(uuid.uuid4()),
            name=payload.name.strip().lower(),
            display_name=payload.display_name.strip(),
            category=payload.category,
            role=payload.role.strip(),
            description=payload.description.strip() if payload.description else None,
            avatar_key=payload.avatar_key.strip().upper()[:4],
            system_prompt=payload.system_prompt.strip(),
            prompt_version=1,
            is_builtin=False,
            enabled=payload.enabled,
            config_json=payload.config.model_dump_json(),
            created_at=now,
            updated_at=now,
        )
        session.add(agent)
        session.flush()
        prefs = payload.model_preferences or [AgentModelPrefIn(priority=1, provider="ollama")]
        _replace_model_prefs(session, agent.id, prefs)
        session.commit()
        session.refresh(agent)
        return AgentService.to_out(session, agent)

    @staticmethod
    def update_agent(session: Session, agent_id: str, payload: AgentUpdate) -> AgentOut:
        agent = session.get(Agent, agent_id)
        if agent is None:
            raise AppError("NOT_FOUND", f"Agent {agent_id} not found.", 404)

        if payload.display_name is not None:
            agent.display_name = payload.display_name.strip()
        if payload.category is not None:
            agent.category = payload.category
        if payload.role is not None:
            agent.role = payload.role.strip()
        if "description" in payload.model_fields_set:
            agent.description = payload.description.strip() if payload.description else None
        if payload.avatar_key is not None:
            agent.avatar_key = payload.avatar_key.strip().upper()[:4]
        if payload.system_prompt is not None:
            next_prompt = payload.system_prompt.strip()
            if next_prompt != agent.system_prompt:
                agent.system_prompt = next_prompt
                agent.prompt_version += 1
        if payload.enabled is not None:
            agent.enabled = payload.enabled
        if payload.config is not None:
            agent.config_json = payload.config.model_dump_json()
        if payload.model_preferences is not None:
            _replace_model_prefs(session, agent.id, payload.model_preferences)

        agent.updated_at = utc_now_iso()
        session.commit()
        session.refresh(agent)
        return AgentService.to_out(session, agent)

    @staticmethod
    def duplicate_agent(session: Session, agent_id: str) -> AgentOut:
        source = session.get(Agent, agent_id)
        if source is None:
            raise AppError("NOT_FOUND", f"Agent {agent_id} not found.", 404)

        now = utc_now_iso()
        new_slug = _unique_copy_slug(session, source.name)
        copy = Agent(
            id=str(uuid.uuid4()),
            name=new_slug,
            display_name=f"{source.display_name} (Copy)",
            category="custom",
            role=source.role,
            description=source.description,
            avatar_key=source.avatar_key,
            system_prompt=source.system_prompt,
            prompt_version=1,
            is_builtin=False,
            enabled=True,
            config_json=source.config_json,
            created_at=now,
            updated_at=now,
        )
        session.add(copy)
        session.flush()
        src_prefs = (
            session.execute(
                select(AgentModelPreference)
                .where(AgentModelPreference.agent_id == source.id)
                .order_by(AgentModelPreference.priority.asc())
            )
            .scalars()
            .all()
        )
        _replace_model_prefs(
            session,
            copy.id,
            [
                AgentModelPrefIn(
                    priority=p.priority,
                    provider="ollama",
                    model_name=p.model_name,
                )
                for p in src_prefs
            ]
            or [AgentModelPrefIn(priority=1, provider="ollama")],
        )
        session.commit()
        session.refresh(copy)
        return AgentService.to_out(session, copy)

    @staticmethod
    def reset_builtin_agent(session: Session, agent_id: str) -> AgentOut:
        agent = session.get(Agent, agent_id)
        if agent is None:
            raise AppError("NOT_FOUND", f"Agent {agent_id} not found.", 404)
        if not agent.is_builtin or agent.id not in BUILTIN_AGENTS_BY_ID:
            raise AppError("VALIDATION_ERROR", "Only built-in agents can be reset to default.", 400)

        default_def = BUILTIN_AGENTS_BY_ID[agent.id]
        agent.display_name = default_def.display_name
        agent.category = default_def.category
        agent.role = default_def.role
        agent.description = default_def.description
        agent.avatar_key = default_def.avatar_key
        agent.system_prompt = default_def.system_prompt
        agent.prompt_version = 1
        agent.enabled = True
        agent.config_json = json.dumps(default_def.config)
        agent.updated_at = utc_now_iso()
        _replace_model_prefs(session, agent.id, [AgentModelPrefIn(priority=1, provider="ollama")])
        session.commit()
        session.refresh(agent)
        return AgentService.to_out(session, agent)

    @staticmethod
    def delete_agent(session: Session, agent_id: str) -> None:
        agent = session.get(Agent, agent_id)
        if agent is None:
            raise AppError("NOT_FOUND", f"Agent {agent_id} not found.", 404)
        if agent.is_builtin:
            raise AppError(
                "PERMISSION_DENIED",
                "Built-in agents cannot be deleted. Disable or reset them instead.",
                403,
            )
        session.delete(agent)
        session.commit()

    @staticmethod
    def list_runs(session: Session, agent_id: str, limit: int = 30) -> list[AgentRunOut]:
        if session.get(Agent, agent_id) is None:
            raise AppError("NOT_FOUND", f"Agent {agent_id} not found.", 404)
        runs = (
            session.execute(
                select(AgentRun)
                .where(AgentRun.agent_id == agent_id)
                .order_by(AgentRun.created_at.desc())
                .limit(limit)
            )
            .scalars()
            .all()
        )
        run_ids = [r.id for r in runs]
        usage_by_run: dict[str, ModelUsage] = {}
        if run_ids:
            usages = (
                session.execute(
                    select(ModelUsage).where(ModelUsage.agent_run_id.in_(run_ids))
                )
                .scalars()
                .all()
            )
            for u in usages:
                if u.agent_run_id:
                    usage_by_run[u.agent_run_id] = u

        result: list[AgentRunOut] = []
        for r in runs:
            u = usage_by_run.get(r.id)
            err = None
            if r.error_json:
                try:
                    err = json.loads(r.error_json)
                except json.JSONDecodeError:
                    err = {"message": r.error_json}
            result.append(
                AgentRunOut(
                    id=r.id,
                    agent_id=r.agent_id,
                    conversation_id=r.conversation_id,
                    message_id=r.message_id,
                    run_type=r.run_type,
                    status=r.status,
                    model_provider=r.model_provider,
                    model_name=r.model_name,
                    input_tokens=u.input_tokens if u else None,
                    output_tokens=u.output_tokens if u else None,
                    latency_ms=u.latency_ms if u else None,
                    error=err,
                    started_at=r.started_at,
                    finished_at=r.finished_at,
                    created_at=r.created_at,
                )
            )
        return result
