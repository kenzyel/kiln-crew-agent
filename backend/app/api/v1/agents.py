from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy.orm import Session

from app.agents.runtime import run_agent_test_prompt
from app.api.v1.deps import get_db
from app.core.security import verify_api_token
from app.schemas.agent import (
    AgentCreate,
    AgentOut,
    AgentRunOut,
    AgentTestOut,
    AgentTestRequest,
    AgentUpdate,
)
from app.services.agent_service import AgentService

router = APIRouter(
    prefix="/agents",
    tags=["agents"],
    dependencies=[Depends(verify_api_token)],
)


@router.get("", response_model=list[AgentOut])
def list_agents(
    category: str | None = Query(default=None),
    enabled: bool | None = Query(default=None),
    search: str | None = Query(default=None),
    session: Session = Depends(get_db),
) -> list[AgentOut]:
    return AgentService.list_agents(session, category=category, enabled=enabled, search=search)


@router.get("/{agent_id}", response_model=AgentOut)
def get_agent(agent_id: str, session: Session = Depends(get_db)) -> AgentOut:
    return AgentService.get_agent(session, agent_id)


@router.post("", response_model=AgentOut, status_code=201)
def create_agent(payload: AgentCreate, session: Session = Depends(get_db)) -> AgentOut:
    return AgentService.create_agent(session, payload)


@router.patch("/{agent_id}", response_model=AgentOut)
def update_agent(
    agent_id: str,
    payload: AgentUpdate,
    session: Session = Depends(get_db),
) -> AgentOut:
    return AgentService.update_agent(session, agent_id, payload)


@router.post("/{agent_id}/duplicate", response_model=AgentOut, status_code=201)
def duplicate_agent(agent_id: str, session: Session = Depends(get_db)) -> AgentOut:
    return AgentService.duplicate_agent(session, agent_id)


@router.post("/{agent_id}/reset", response_model=AgentOut)
def reset_agent(agent_id: str, session: Session = Depends(get_db)) -> AgentOut:
    return AgentService.reset_builtin_agent(session, agent_id)


@router.delete("/{agent_id}", status_code=204)
def delete_agent(agent_id: str, session: Session = Depends(get_db)) -> Response:
    AgentService.delete_agent(session, agent_id)
    return Response(status_code=204)


@router.get("/{agent_id}/runs", response_model=list[AgentRunOut])
def list_agent_runs(
    agent_id: str,
    limit: int = Query(default=30, ge=1, le=100),
    session: Session = Depends(get_db),
) -> list[AgentRunOut]:
    return AgentService.list_runs(session, agent_id, limit=limit)


@router.post("/{agent_id}/test", response_model=AgentTestOut)
async def test_agent_prompt(
    agent_id: str,
    payload: AgentTestRequest,
    request: Request,
) -> AgentTestOut:
    return await run_agent_test_prompt(
        db=request.app.state.db,
        provider=request.app.state.provider,
        scheduler=request.app.state.scheduler,
        agent_id=agent_id,
        payload=payload,
        is_disconnected=request.is_disconnected,
    )
