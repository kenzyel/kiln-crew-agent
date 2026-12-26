import asyncio
import json
from collections.abc import AsyncIterator
from typing import Any

from fastapi import APIRouter, Depends, Query, Request, status
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.deps import get_db
from app.core.errors import AppError
from app.core.security import verify_api_token
from app.models.conversation import Conversation
from app.models.workflow import Workflow
from app.orchestration.mentions import resolve_mentions
from app.orchestration.orchestrator import WorkflowOrchestrator
from app.schemas.message import MessageOut
from app.schemas.workflow import (
    MentionResolveOut,
    MentionResolveRequest,
    OrchestrateOut,
    OrchestrateRequest,
    ResolvedMentionOut,
    WorkflowDetailOut,
    WorkflowSummaryOut,
)

router = APIRouter(
    tags=["workflows"],
    dependencies=[Depends(verify_api_token)],
)

_TERMINAL_WORKFLOW_STATUSES = {"completed", "failed", "cancelled", "paused"}


def _format_sse(event_name: str, payload: dict[str, Any]) -> str:
    return f"event: {event_name}\ndata: {json.dumps(payload)}\n\n"


def _get_orchestrator(request: Request) -> WorkflowOrchestrator:
    return request.app.state.orchestrator


@router.post("/mentions/resolve", response_model=MentionResolveOut)
def resolve_mentions_endpoint(
    payload: MentionResolveRequest,
    session: Session = Depends(get_db),
) -> MentionResolveOut:
    res = resolve_mentions(session, payload.content)
    return MentionResolveOut(
        routing_mode=res.routing_mode,
        has_all=res.has_all,
        target_agent_ids=res.target_agent_ids,
        mentions=[
            ResolvedMentionOut(
                mention_text=m.mention_text,
                mention_type=m.mention_type,
                agent_id=m.agent_id,
                agent_name=m.agent_name,
                agent_display_name=m.agent_display_name,
            )
            for m in res.mentions
        ],
    )


@router.post(
    "/conversations/{conversation_id}/orchestrate",
    response_model=OrchestrateOut,
    status_code=status.HTTP_201_CREATED,
)
async def orchestrate_conversation(
    conversation_id: str,
    payload: OrchestrateRequest,
    request: Request,
    session: Session = Depends(get_db),
) -> OrchestrateOut:
    conversation = session.get(Conversation, conversation_id)
    if conversation is None:
        raise AppError("NOT_FOUND", "Conversation missing.", 404)
    conversation.require_active()
    res = resolve_mentions(session, payload.content, conversation.member_ids)
    from app.orchestration.team import is_order
    previous_goal=None
    if payload.client_mode and len(conversation.member_ids or [])>1:
        if payload.revise_run:
            previous=session.get(Workflow,payload.revise_run)
            if not previous or previous.conversation_id!=conversation_id or previous.status not in ("planning","running"):
                raise AppError("RUN_CHANGED","Proses telah berakhir. Kirim ulang sebagai pesan baru.",409)
            if conversation.policy.get("mode")=="cloud" or len(previous.goal)+len(payload.content)>15900:
                raise AppError("REVISION","Arahan terlalu panjang atau mode tidak lokal.",409)
            previous_goal=previous.goal
            session.rollback()
            await _get_orchestrator(request).cancel_workflow(payload.revise_run)
        if previous_goal or (res.routing_mode=="none" and is_order(payload.content)):
            from dataclasses import replace
            res=replace(resolve_mentions(session,"@all",conversation.member_ids), mentions=res.mentions, has_all=res.has_all)
    if res.routing_mode == "none":
        return OrchestrateOut(routing_mode="none")
    if res.routing_mode == "single_agent":
        return OrchestrateOut(
            routing_mode="single_agent",
            target_agent_id=res.target_agent_ids[0],
        )

    orchestrator = _get_orchestrator(request)
    detail, user_msg = orchestrator.start_workflow(
        conversation_id=conversation_id,
        content=payload.content,
        resolution=res,
        previous_goal=previous_goal,
        model_override=payload.model_name,
    )
    return OrchestrateOut(
        routing_mode=res.routing_mode,
        workflow=detail,
        user_message=MessageOut(
            id=user_msg.id,
            conversation_id=user_msg.conversation_id,
            sender_type=user_msg.sender_type,
            sender_id=user_msg.sender_id,
            content=user_msg.content,
            message_type=user_msg.message_type,
            status=user_msg.status,
            metadata=json.loads(user_msg.metadata_json or "{}"),
            created_at=user_msg.created_at,
        ),
    )


@router.get("/workflows", response_model=list[WorkflowSummaryOut])
def list_workflows(
    request: Request,
    project_id: str | None = Query(default=None),
    conversation_id: str | None = Query(default=None),
    wf_status: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=200),
    session: Session = Depends(get_db),
) -> list[WorkflowSummaryOut]:
    orchestrator = _get_orchestrator(request)
    stmt = select(Workflow)
    if project_id is not None:
        stmt = stmt.where(Workflow.project_id == project_id)
    if conversation_id is not None:
        stmt = stmt.where(Workflow.conversation_id == conversation_id)
    if wf_status is not None:
        stmt = stmt.where(Workflow.status == wf_status)
    rows = list(
        session.execute(stmt.order_by(Workflow.created_at.desc()).limit(limit)).scalars()
    )
    return [orchestrator.serialize_summary(session, wf) for wf in rows]


@router.get("/workflows/{workflow_id}", response_model=WorkflowDetailOut)
def get_workflow(
    workflow_id: str,
    request: Request,
    session: Session = Depends(get_db),
) -> WorkflowDetailOut:
    orchestrator = _get_orchestrator(request)
    wf = session.get(Workflow, workflow_id)
    if wf is None:
        raise AppError("NOT_FOUND", f"Workflow {workflow_id} not found.", 404)
    return orchestrator.serialize_detail(session, wf)


@router.get("/workflows/{workflow_id}/stream")
async def stream_workflow(
    workflow_id: str,
    request: Request,
) -> StreamingResponse:
    orchestrator = _get_orchestrator(request)
    with request.app.state.db.session() as session:
        wf = session.get(Workflow, workflow_id)
        if wf is None:
            raise AppError("NOT_FOUND", f"Workflow {workflow_id} not found.", 404)
        snapshot = orchestrator.serialize_detail(session, wf)

    queue = orchestrator.subscribe(workflow_id)

    async def event_generator() -> AsyncIterator[str]:
        try:
            yield _format_sse("workflow_snapshot", snapshot.model_dump())
            if snapshot.status in _TERMINAL_WORKFLOW_STATUSES:
                return
            while True:
                try:
                    item = await asyncio.wait_for(queue.get(), timeout=15.0)
                except TimeoutError:
                    yield ": keepalive\n\n"
                    continue
                if item is None:
                    break
                event_name, data = item
                yield _format_sse(event_name, data)
        except asyncio.CancelledError:
            return
        finally:
            orchestrator.unsubscribe(workflow_id, queue)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/workflows/{workflow_id}/pause", response_model=WorkflowDetailOut)
async def pause_workflow(workflow_id: str, request: Request) -> WorkflowDetailOut:
    orchestrator = _get_orchestrator(request)
    return await orchestrator.pause_workflow(workflow_id)


@router.post("/workflows/{workflow_id}/resume", response_model=WorkflowDetailOut)
async def resume_workflow(workflow_id: str, request: Request) -> WorkflowDetailOut:
    orchestrator = _get_orchestrator(request)
    return await orchestrator.resume_workflow(workflow_id)


@router.post("/workflows/{workflow_id}/cancel", response_model=WorkflowDetailOut)
async def cancel_workflow(workflow_id: str, request: Request) -> WorkflowDetailOut:
    orchestrator = _get_orchestrator(request)
    return await orchestrator.cancel_workflow(workflow_id)


@router.post(
    "/workflows/{workflow_id}/tasks/{task_id}/cancel",
    response_model=WorkflowDetailOut,
)
async def cancel_task(
    workflow_id: str, task_id: str, request: Request
) -> WorkflowDetailOut:
    orchestrator = _get_orchestrator(request)
    return await orchestrator.cancel_task(workflow_id, task_id)


@router.post(
    "/workflows/{workflow_id}/tasks/{task_id}/retry",
    response_model=WorkflowDetailOut,
)
async def retry_task(
    workflow_id: str, task_id: str, request: Request
) -> WorkflowDetailOut:
    orchestrator = _get_orchestrator(request)
    return await orchestrator.retry_task(workflow_id, task_id)
