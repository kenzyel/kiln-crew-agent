import asyncio
import json
from collections.abc import AsyncIterator

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.deps import get_db
from app.core.errors import AppError
from app.core.security import verify_api_token
from app.models.conversation import Conversation
from app.models.usage import ModelUsage
from app.schemas.chat import (
    CancelJobOut,
    ChatStreamRequest,
    ConversationUsageOut,
    UsageRecordOut,
    UsageTotalsOut,
)
from app.services.chat_service import prepare_and_enqueue_chat

router = APIRouter(
    tags=["chat"],
    dependencies=[Depends(verify_api_token)],
)


def _format_sse(event_name: str, payload: dict[str, object]) -> str:
    return f"event: {event_name}\ndata: {json.dumps(payload)}\n\n"


@router.post("/conversations/{conversation_id}/chat/stream")
async def stream_chat(
    conversation_id: str,
    payload: ChatStreamRequest,
    request: Request,
) -> StreamingResponse:
    job = prepare_and_enqueue_chat(
        db=request.app.state.db,
        provider=request.app.state.provider,
        scheduler=request.app.state.scheduler,
        conversation_id=conversation_id,
        payload=payload,
        cloud_provider=request.app.state.cloud_provider,
        secret_store=request.app.state.secret_store,
    )
    queue = job.subscribe()

    async def event_generator() -> AsyncIterator[str]:
        try:
            while True:
                item = await queue.get()
                if item is None:
                    break
                event_name, data = item
                yield _format_sse(event_name, data)
        except asyncio.CancelledError:
            # Detach subscriber without cancelling the decoupled background job.
            return
        finally:
            job.unsubscribe(queue)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/chat/jobs/{job_id}/cancel", response_model=CancelJobOut)
async def cancel_chat_job(job_id: str, request: Request) -> CancelJobOut:
    cancelled = await request.app.state.scheduler.cancel(job_id)
    return CancelJobOut(job_id=job_id, cancelled=cancelled)


@router.get("/conversations/{conversation_id}/usage", response_model=ConversationUsageOut)
def get_conversation_usage(
    conversation_id: str,
    session: Session = Depends(get_db),
) -> ConversationUsageOut:
    if session.get(Conversation, conversation_id) is None:
        raise AppError("NOT_FOUND", f"Conversation {conversation_id} not found.", 404)
    rows = (
        session.execute(
            select(ModelUsage)
            .where(ModelUsage.conversation_id == conversation_id)
            .order_by(ModelUsage.created_at.desc())
        )
        .scalars()
        .all()
    )
    in_vals = [r.input_tokens for r in rows if r.input_tokens is not None]
    out_vals = [r.output_tokens for r in rows if r.output_tokens is not None]
    lat_vals = [r.latency_ms for r in rows if r.latency_ms is not None]

    return ConversationUsageOut(
        conversation_id=conversation_id,
        totals=UsageTotalsOut(
            input_tokens=sum(in_vals) if in_vals else None,
            output_tokens=sum(out_vals) if out_vals else None,
            latency_ms=sum(lat_vals) if lat_vals else None,
            request_count=len(rows),
        ),
        records=[UsageRecordOut.model_validate(r) for r in rows],
    )
