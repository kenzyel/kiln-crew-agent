import uuid

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.deps import get_db
from app.core.security import verify_api_token
from app.database.base import utc_now_iso
from app.models.workspace import Workspace
from app.schemas.workspace import WorkspaceCreate, WorkspaceOut

router = APIRouter(
    prefix="/workspaces",
    tags=["workspaces"],
    dependencies=[Depends(verify_api_token)],
)


@router.get("", response_model=list[WorkspaceOut])
def list_workspaces(session: Session = Depends(get_db)) -> list[Workspace]:
    return list(session.execute(select(Workspace).order_by(Workspace.created_at.asc())).scalars())


@router.post("", response_model=WorkspaceOut, status_code=201)
def create_workspace(payload: WorkspaceCreate, session: Session = Depends(get_db)) -> Workspace:
    now = utc_now_iso()
    ws = Workspace(
        id=str(uuid.uuid4()),
        name=payload.name.strip(),
        created_at=now,
        updated_at=now,
    )
    session.add(ws)
    session.commit()
    session.refresh(ws)
    return ws
