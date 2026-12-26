"""Read models for the 65 Prism Studio routes."""
from pathlib import Path as Folder
from app.core.errors import AppError
from app.schemas.project import ProjectCreate, ProjectOut
from fastapi import APIRouter, Depends, Path, Request
from sqlalchemy.orm import Session

from app.api.v1 import agents, conversations, projects, workflows
from app.api.v1.deps import get_db
from app.core.security import verify_api_token
from app.services.settings_service import SettingsService

router = APIRouter(prefix="/studio", dependencies=[Depends(verify_api_token)])


@router.get("/{page}")
def studio_page(
    request: Request,
    page: int = Path(ge=0, le=64),
    group: str | None = None,
    project: str | None = None,
    session: Session = Depends(get_db),
) -> dict:
    threads = conversations.list_conversations(None, session)
    threads.sort(key=lambda c: not c.pinned)
    current = next((c for c in threads if c.id == group and (not c.archived or page in (13,14,26))), None)
    if not current:
        current = next((c for c in threads if not c.archived), None)
    folders = projects.list_projects(None, session)
    selected = project or (current.project_id if current else None)
    folder = next((p for p in folders if p.id == selected), folders[0] if folders else None)
    payload = {
        "page": page, "threads": threads, "selected": current.id if current else None,
        "projects": [{"id": p.id, "name": p.name, "root_path": p.root_path,
                      "local_only": p.local_only, "read_enabled": p.read_enabled, "description": p.description,
                      "groups": sum(c.project_id == p.id for c in threads)} for p in folders],
        "folder": folder.id if folder else None,
        "settings": SettingsService.get_all(session),
        "agents": agents.list_agents(None, None, None, session),
    }
    if page == 41:
        payload["storage"] = str(request.app.state.transfers.root)
    if page in (6, 50):
        from datetime import datetime, timedelta, timezone
        from sqlalchemy import func, select
        from app.models.usage import ModelUsage

        today = datetime.now(timezone.utc).date()
        days = [str(today - timedelta(days=d)) for d in range(6, -1, -1)]
        daily = {d: [0, 0] for d in days}
        groups = {}
        date = func.substr(ModelUsage.created_at, 1, 10)
        for day, gid, ins, outs, count in session.execute(
            select(date, ModelUsage.conversation_id, func.sum(ModelUsage.input_tokens),
                   func.sum(ModelUsage.output_tokens), func.count())
            .where(ModelUsage.created_at >= days[0]).group_by(date, ModelUsage.conversation_id)
        ):
            if day in daily:
                daily[day][0] += ins or 0
                daily[day][1] += outs or 0
                group_stats = groups.setdefault(gid or "", [0, 0])
                group_stats[0] += (ins or 0) + (outs or 0)
                group_stats[1] += count
        snap = request.app.state.scheduler.snapshot()
        payload["usage"] = {"daily": daily, "groups": groups, "active": int(bool(snap.active_job)),
                            "queued": len(snap.queued_jobs)}
    if page == 0:
        from app.models.tool import ToolApproval
        from sqlalchemy import select
        payload["patches"] = [row.summary for row in session.scalars(select(ToolApproval).where(
            ToolApproval.project_id == current.project_id, ToolApproval.status=="pending",
            ToolApproval.action_type.in_(("file_write","file_delete"))).limit(5))] if current and current.project_id else []
    if page in (0, 3, 13, 18, 19, 20) and current:
        from sqlalchemy import func, select
        from app.models.usage import ModelUsage
        payload["tokens"] = session.scalar(select(
            func.coalesce(ModelUsage.input_tokens, 0) + func.coalesce(ModelUsage.output_tokens, 0)
        ).where(ModelUsage.conversation_id == current.id, ModelUsage.input_tokens.is_not(None))
          .order_by(ModelUsage.created_at.desc()).limit(1)) or 0
    if page in (0, 30, 60):
        payload["messages"] = conversations.list_messages(current.id, session) if current else []
    if page in (0, 4, 21, 24, 28, 38, 47, 48, 58, 61):
        payload["runs"] = workflows.list_workflows(
            request, None, current.id if current and page in (0,38) else None, None, 50, session)
    return payload


class StudioFolder(ProjectCreate):
    create: bool = False


@router.post("/folders", response_model=ProjectOut)
def open_folder(payload: StudioFolder, session: Session = Depends(get_db)):
    folder = Folder(payload.root_path.strip())
    if not folder.is_absolute() or folder.drive.startswith(chr(92)) or not payload.name.strip():
        raise AppError("FOLDER", "Masukkan nama dan lokasi folder lokal absolut.", 422)
    try:
        if payload.create:
            folder.mkdir()
        if not folder.is_dir():
            raise AppError("FOLDER", "Folder tidak ditemukan.", 404)
        payload.root_path = str(folder.resolve())
    except OSError as error:
        raise AppError("FOLDER", "Folder tidak dapat dibuat atau sudah ada.", 409) from error
    payload.local_only = True
    return projects.create_project(payload, session)
