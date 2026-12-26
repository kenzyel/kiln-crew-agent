import uuid

from fastapi import APIRouter, Depends, Query, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.deps import get_db
from app.core.errors import AppError
from app.core.security import verify_api_token
from app.database.base import utc_now_iso
from app.models.project import Project
from app.models.workspace import Workspace
from app.schemas.project import ProjectCreate, ProjectOut, ProjectUpdate

router = APIRouter(
    prefix="/projects",
    tags=["projects"],
    dependencies=[Depends(verify_api_token)],
)


@router.get("", response_model=list[ProjectOut])
def list_projects(
    workspace_id: str | None = Query(default=None),
    session: Session = Depends(get_db),
) -> list[Project]:
    stmt = select(Project).order_by(Project.updated_at.desc())
    if workspace_id is not None:
        stmt = stmt.where(Project.workspace_id == workspace_id)
    return list(session.execute(stmt).scalars())


@router.post("", response_model=ProjectOut, status_code=201)
def create_project(payload: ProjectCreate, session: Session = Depends(get_db)) -> Project:
    ws_id = payload.workspace_id
    if ws_id is None:
        default_ws = session.execute(
            select(Workspace).order_by(Workspace.created_at.asc())
        ).scalars().first()
        if default_ws is None:
            raise AppError("NOT_FOUND", "No workspace exists.", status_code=404)
        ws_id = default_ws.id
    elif session.get(Workspace, ws_id) is None:
        raise AppError("NOT_FOUND", f"Workspace {ws_id} not found.", status_code=404)

    now = utc_now_iso()
    project = Project(
        id=str(uuid.uuid4()),
        workspace_id=ws_id,
        name=payload.name.strip(),
        root_path=payload.root_path.strip(),
        description=payload.description.strip() if payload.description else None,
        read_enabled=payload.read_enabled,
        local_only=payload.local_only,
        created_at=now,
        updated_at=now,
    )
    session.add(project)
    session.commit()
    session.refresh(project)
    return project


@router.patch("/{project_id}", response_model=ProjectOut)
def update_project(
    project_id: str,
    payload: ProjectUpdate,
    session: Session = Depends(get_db),
) -> Project:
    project = session.get(Project, project_id)
    if project is None:
        raise AppError("NOT_FOUND", f"Project {project_id} not found.", status_code=404)
    if payload.name is not None:
        project.name = payload.name.strip()
    if payload.root_path is not None:
        project.root_path = payload.root_path.strip()
    if "description" in payload.model_fields_set:
        project.description = payload.description.strip() if payload.description else None
    if payload.read_enabled is not None:
        project.read_enabled = payload.read_enabled
    if payload.local_only is not None:
        project.local_only = payload.local_only
    project.updated_at = utc_now_iso()
    session.commit()
    session.refresh(project)
    return project


@router.delete("/{project_id}", status_code=204)
def delete_project(project_id: str, session: Session = Depends(get_db)) -> Response:
    project = session.get(Project, project_id)
    if project is None:
        raise AppError("NOT_FOUND", f"Project {project_id} not found.", status_code=404)
    session.delete(project)
    session.commit()
    return Response(status_code=204)
