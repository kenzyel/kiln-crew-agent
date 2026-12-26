import json
import uuid

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy import func, select, update, delete
from sqlalchemy.orm import Session

from app.api.v1.deps import get_db
from app.core.errors import AppError
from app.core.security import verify_api_token
from app.database.base import utc_now_iso
from app.models.agent import Agent
from app.models.conversation import Conversation
from app.models.message import Message
from app.models.project import Project
from app.models.workflow import Workflow
from app.models.usage import ModelUsage
from app.schemas.conversation import ConversationCreate, ConversationOut, ConversationUpdate
from app.schemas.message import MessageOut

router = APIRouter(
    prefix="/conversations",
    tags=["conversations"],
    dependencies=[Depends(verify_api_token)],
)


def _message_to_out(msg: Message) -> MessageOut:
    try:
        metadata = json.loads(msg.metadata_json or "{}")
        if not isinstance(metadata, dict):
            metadata = {}
    except json.JSONDecodeError:
        metadata = {}
    return MessageOut(
        id=msg.id,
        conversation_id=msg.conversation_id,
        sender_type=msg.sender_type,
        sender_id=msg.sender_id,
        content=msg.content,
        message_type=msg.message_type,
        status=msg.status,
        metadata=metadata,
        created_at=msg.created_at,
    )


@router.get("", response_model=list[ConversationOut])
def list_conversations(
    project_id: str | None = Query(default=None),
    session: Session = Depends(get_db),
) -> list[ConversationOut]:
    preview = (
        select(func.substr(Message.content, 1, 100))
        .where(Message.conversation_id == Conversation.id, Message.status == "completed")
        .order_by(Message.created_at.desc(), Message.id.desc())
        .limit(1)
        .scalar_subquery()
    )
    stmt = select(Conversation, preview).order_by(Conversation.updated_at.desc())
    if project_id is not None:
        stmt = stmt.where(Conversation.project_id == project_id)
    return [
        ConversationOut.model_validate(conversation).model_copy(update={"last_message": text})
        for conversation, text in session.execute(stmt)
    ]


def checked_policy(policy, members):
    if any(k not in (members or []) or not v.strip() or len(v)>256 for k,v in policy.models.items()):
        raise AppError("MODEL_ASSIGNMENT", "Invalid model or group member.", 422)
    return policy.model_dump()


def validate_members(session: Session, ids: list[str]) -> str:
    members = list(session.scalars(select(Agent).where(Agent.id.in_(ids), Agent.enabled.is_(True))))
    manager = next((a for a in members if a.name == "manager"), None)
    if len(members) != len(ids) or not manager:
        raise AppError("INVALID_ROSTER", "Choose unique enabled agents including Manager.", 422)
    return manager.id


@router.post("", response_model=ConversationOut, status_code=201)
def create_conversation(
    payload: ConversationCreate,
    session: Session = Depends(get_db),
) -> Conversation:
    if payload.project_id is not None and session.get(Project, payload.project_id) is None:
        raise AppError("NOT_FOUND", f"Project {payload.project_id} not found.", status_code=404)
    if (
        payload.default_agent_id is not None
        and session.get(Agent, payload.default_agent_id) is None
    ):
        raise AppError("NOT_FOUND", f"Agent {payload.default_agent_id} not found.", status_code=404)
    if not payload.title.strip():
        raise AppError("INVALID_TITLE", "Enter a name.", 422)
    if payload.member_ids is not None:
        manager_id = validate_members(session, payload.member_ids)
        payload.default_agent_id = payload.default_agent_id or manager_id
    now = utc_now_iso()
    conv = Conversation(
        id=str(uuid.uuid4()),
        project_id=payload.project_id,
        title=payload.title.strip(),
        memory_enabled=payload.memory_enabled,
        policy=checked_policy(payload.policy, payload.member_ids),
        context_limit=payload.context_limit,
        step_limit=payload.step_limit,
        initials=payload.initials.strip(),
        description=payload.description.strip(),
        conversation_type="group" if payload.member_ids else "direct",
        member_ids=payload.member_ids,
        default_model_provider=payload.default_model_provider,
        default_model_name=payload.default_model_name,
        default_agent_id=payload.default_agent_id,
        created_at=now,
        updated_at=now,
    )
    conv.require_member(conv.default_agent_id)
    session.add(conv)
    session.commit()
    session.refresh(conv)
    return conv


def _require_idle(session: Session, conv: Conversation) -> None:
    active = session.scalar(
        select(Workflow.id)
        .where(
            Workflow.conversation_id == conv.id,
            Workflow.status.in_(("running", "planning", "paused", "pausing", "cancelling")),
        )
        .limit(1)
    )
    streaming = session.scalar(
        select(Message.id)
        .where(Message.conversation_id == conv.id, Message.status.in_(("streaming", "queued")))
        .limit(1)
    )
    if active or streaming:
        raise AppError("GROUP_BUSY", "Selesaikan atau batalkan proses grup dahulu.", 409)


@router.patch("/{conversation_id}", response_model=ConversationOut)
def update_conversation(
    conversation_id: str,
    payload: ConversationUpdate,
    session: Session = Depends(get_db),
) -> Conversation:
    conv = session.get(Conversation, conversation_id)
    if conv is None:
        raise AppError("NOT_FOUND", f"Conversation {conversation_id} not found.", status_code=404)
    if payload.expected_updated_at and conv.updated_at != payload.expected_updated_at:
        raise AppError("STALE", "Data berubah. Muat ulang grup.", 409)
    if payload.pinned is not None:
        conv.pinned = payload.pinned
    if payload.member_ids is not None or payload.archived is not None or payload.group_memory is not None or payload.step_limit is not None:
        if conv.conversation_type != "group":
            raise AppError("GROUP_ONLY", "Pilih grup.", 422)
        _require_idle(session, conv)
        if payload.group_memory is not None:
            conv.group_memory = payload.group_memory.strip()
        if payload.step_limit is not None:
            conv.step_limit = payload.step_limit
        if payload.archived is not None:
            conv.archived = payload.archived
        if payload.member_ids is not None:
            manager_id = validate_members(session, payload.member_ids)
            conv.member_ids = payload.member_ids
            if conv.default_agent_id not in conv.member_ids:
                conv.default_agent_id = manager_id
    if conv.conversation_type == "group":
        if "project_id" in payload.model_fields_set and payload.project_id != conv.project_id:
            _require_idle(session, conv)
            if (conv.project_id or session.scalar(select(Message.id).where(Message.conversation_id == conv.id).limit(1))
                    or session.scalar(select(Workflow.id).where(Workflow.conversation_id == conv.id).limit(1))):
                raise AppError("GROUP_PROJECT_FIXED", "Hanya grup kosong tanpa proyek yang dapat ditautkan.", 409)
        if "default_agent_id" in payload.model_fields_set:
            conv.require_member(payload.default_agent_id)
    if payload.title is not None:
        if not payload.title.strip():
            raise AppError("INVALID_TITLE", "Nama wajib diisi.", 422)
        conv.title = payload.title.strip()
    if payload.policy is not None:
        _require_idle(session, conv)
        conv.policy = checked_policy(payload.policy, conv.member_ids)
    elif payload.member_ids is not None:
        valid = {k:v for k,v in conv.policy.get("models", {}).items() if k in payload.member_ids}
        conv.policy = {**conv.policy, "models": valid}
    if payload.memory_enabled is not None:
        conv.memory_enabled = payload.memory_enabled
    if "context_limit" in payload.model_fields_set:
        conv.context_limit = payload.context_limit
    if payload.initials is not None:
        conv.initials = payload.initials.strip()
    if payload.description is not None:
        conv.description = payload.description.strip()
    if "project_id" in payload.model_fields_set:
        if payload.project_id is not None and session.get(Project, payload.project_id) is None:
            raise AppError("NOT_FOUND", f"Project {payload.project_id} not found.", status_code=404)
        conv.project_id = payload.project_id
    if "default_model_provider" in payload.model_fields_set:
        conv.default_model_provider = payload.default_model_provider
    if "default_model_name" in payload.model_fields_set:
        conv.default_model_name = payload.default_model_name
    if "default_agent_id" in payload.model_fields_set:
        if (
            payload.default_agent_id is not None
            and session.get(Agent, payload.default_agent_id) is None
        ):
            raise AppError(
                "NOT_FOUND",
                f"Agent {payload.default_agent_id} not found.",
                status_code=404,
            )
        conv.default_agent_id = payload.default_agent_id
    conv.updated_at = utc_now_iso()
    session.commit()
    session.refresh(conv)
    return conv


@router.delete("/{conversation_id}", status_code=204)
def delete_conversation(
    conversation_id: str, expected_updated_at: str | None = None,
    session: Session = Depends(get_db),
) -> Response:
    conv = session.get(Conversation, conversation_id)
    if conv is None:
        raise AppError("NOT_FOUND", f"Conversation {conversation_id} not found.", status_code=404)
    if conv.conversation_type == "group":
        if not expected_updated_at or conv.updated_at != expected_updated_at:
            raise AppError("STALE", "Data grup berubah. Muat ulang sebelum menghapus.", 409)
    _require_idle(session, conv)
    # Revoke scoped access atomically while retaining editable server settings.
    from app.models.setting import AppSetting
    for row in session.scalars(select(AppSetting).where(AppSetting.key.like("mcp:%"))):
        config = json.loads(row.value_json)
        if config.get("group_id") == conversation_id:
            config.update(group_id=None, enabled=False, write=False)
            row.value_json = json.dumps(config)
            row.updated_at = utc_now_iso()
    # Keep the billing ledger even after the linked messages disappear.
    session.execute(update(ModelUsage).where(
        (ModelUsage.conversation_id == conversation_id) |
        ModelUsage.message_id.in_(select(Message.id).where(Message.conversation_id == conversation_id))
    ).values(conversation_id=None, message_id=None))
    result = session.execute(delete(Conversation).where(
        Conversation.id == conversation_id, Conversation.updated_at == conv.updated_at
    ))
    if not result.rowcount:
        session.rollback()
        raise AppError("STALE", "Data berubah. Muat ulang sebelum menghapus.", 409)
    session.commit()
    return Response(status_code=204)


@router.get("/{conversation_id}/messages", response_model=list[MessageOut])
def list_messages(conversation_id: str, session: Session = Depends(get_db)) -> list[MessageOut]:
    if session.get(Conversation, conversation_id) is None:
        raise AppError("NOT_FOUND", f"Conversation {conversation_id} not found.", status_code=404)
    rows = session.execute(
        select(Message)
        .where(Message.conversation_id == conversation_id)
        .order_by(Message.created_at.asc())
    ).scalars()
    return [_message_to_out(row) for row in rows]
