import json
import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.builtins import BUILTIN_AGENTS
from app.database.base import utc_now_iso
from app.models.agent import Agent, AgentModelPreference
from app.models.agent_run import AgentRun
from app.models.message import Message
from app.models.setting import AppSetting
from app.models.workspace import Workspace

DEFAULT_SETTINGS: dict[str, object] = {
    "ollama_base_url": "http://127.0.0.1:11434",
    "allow_remote_ollama": False,
    "default_model": None,
    "resource_mode": "conservative",
    "max_local_concurrency": 1,
    "ai_mode": "local",
    "allow_cloud_fallback": False,
    "monthly_budget_usd": None,
    "cloud_max_concurrency": 3,
}


def seed_defaults(session: Session) -> Workspace:
    now = utc_now_iso()
    workspace = session.execute(
        select(Workspace).order_by(Workspace.created_at.asc())
    ).scalars().first()
    if workspace is None:
        workspace = Workspace(
            id=str(uuid.uuid4()),
            name="Default Workspace",
            created_at=now,
            updated_at=now,
        )
        session.add(workspace)

    existing_keys = set(session.execute(select(AppSetting.key)).scalars().all())
    for key, value in DEFAULT_SETTINGS.items():
        if key not in existing_keys:
            session.add(
                AppSetting(
                    key=key,
                    value_json=json.dumps(value),
                    updated_at=now,
                )
            )
    session.commit()
    return workspace


def seed_builtin_agents(session: Session) -> int:
    existing_ids = set(session.execute(select(Agent.id)).scalars().all())
    now = utc_now_iso()
    inserted = 0
    for item in BUILTIN_AGENTS:
        if item.id in existing_ids:
            continue
        session.add(
            Agent(
                id=item.id,
                name=item.name,
                display_name=item.display_name,
                category=item.category,
                role=item.role,
                description=item.description,
                avatar_key=item.avatar_key,
                system_prompt=item.system_prompt,
                prompt_version=1,
                is_builtin=True,
                enabled=True,
                config_json=json.dumps(item.config),
                created_at=now,
                updated_at=now,
            )
        )
        session.flush()
        session.add(
            AgentModelPreference(
                id=str(uuid.uuid4()),
                agent_id=item.id,
                priority=1,
                provider="ollama",
                model_name=None,
                created_at=now,
                updated_at=now,
            )
        )
        inserted += 1
    if inserted:
        session.commit()
    return inserted


def recover_interrupted_messages(session: Session) -> int:
    stuck_messages = session.execute(
        select(Message).where(Message.status == "streaming")
    ).scalars().all()
    if not stuck_messages:
        return 0
    for msg in stuck_messages:
        try:
            meta = json.loads(msg.metadata_json or "{}")
            if not isinstance(meta, dict):
                meta = {}
        except json.JSONDecodeError:
            meta = {}
        meta["interrupted"] = True
        meta["error"] = "Generation was interrupted when the backend stopped."
        msg.status = "failed"
        msg.metadata_json = json.dumps(meta)
    session.commit()
    return len(stuck_messages)


def recover_interrupted_runs(session: Session) -> int:
    stuck_runs = session.execute(
        select(AgentRun).where(AgentRun.status.in_(["queued", "working"]))
    ).scalars().all()
    if not stuck_runs:
        return 0
    now = utc_now_iso()
    for run in stuck_runs:
        run.status = "failed"
        run.finished_at = now
        run.error_json = json.dumps(
            {"interrupted": True, "message": "Backend stopped during agent run."}
        )
    session.commit()
    return len(stuck_runs)
