from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.v1.deps import get_db
from app.core.errors import AppError
from app.core.security import verify_api_token
from app.models.project import Project
from app.models.tool import FileChange, ToolApproval, ToolCall
from app.schemas.workspace_tools import (
    ApprovalDecisionRequest,
    ApprovalExecutionOut,
    DetectedTestRunnerOut,
    FileChangeOut,
    FileContentOut,
    FileSaveOut,
    FileSaveRequest,
    GitChangedFileOut,
    GitCheckpointProposeRequest,
    GitDiffOut,
    GitStatusOut,
    PatchProposeRequest,
    SearchMatchOut,
    TerminalProposeRequest,
    TestRunOut,
    TestRunRequest,
    ToolApprovalOut,
    ToolCallOut,
    TreeNodeOut,
)
from app.tools.engine import ToolExecutionEngine
from app.tools.fs_service import TreeNode, list_tree, read_text_file, search_files
from app.tools.git_service import get_git_diff, get_git_status
from app.tools.test_runner import detect_test_runners

router = APIRouter(
    tags=["workspace-tools"],
    dependencies=[Depends(verify_api_token)],
)


def _get_engine(request: Request) -> ToolExecutionEngine:
    return request.app.state.tool_engine


def _get_project_root(session: Session, project_id: str) -> str:
    proj = session.get(Project, project_id)
    if proj is None:
        raise AppError("NOT_FOUND", f"Project {project_id} not found.", 404)
    if not proj.read_enabled:
        raise AppError("PROJECT_BLOCKED", "Aktifkan akses di Ringkasan proyek.", 403)
    return proj.root_path


def _serialize_tree(nodes: list[TreeNode]) -> list[TreeNodeOut]:
    return [
        TreeNodeOut(
            name=n.name,
            relative_path=n.relative_path,
            kind="dir" if n.kind == "dir" else "file",
            size_bytes=n.size_bytes,
            children=_serialize_tree(n.children) if n.children is not None else None,
        )
        for n in nodes
    ]


@router.get("/projects/{project_id}/files/tree", response_model=list[TreeNodeOut])
def get_files_tree(
    project_id: str,
    path: str = Query(default=""),
    max_depth: int = Query(default=4, ge=1, le=8),
    session: Session = Depends(get_db),
) -> list[TreeNodeOut]:
    root = _get_project_root(session, project_id)
    return _serialize_tree(list_tree(root, path, max_depth=max_depth))


@router.get("/projects/{project_id}/files/content", response_model=FileContentOut)
def get_file_content(
    project_id: str,
    path: str = Query(..., min_length=1),
    session: Session = Depends(get_db),
) -> FileContentOut:
    root = _get_project_root(session, project_id)
    res = read_text_file(root, path)
    return FileContentOut(
        relative_path=res.relative_path,
        content=res.content,
        sha256=res.sha256,
        size_bytes=res.size_bytes,
        modified_at=res.modified_at,
    )


@router.put("/projects/{project_id}/files/content", response_model=FileSaveOut)
def save_file_content(
    project_id: str,
    payload: FileSaveRequest,
    request: Request,
) -> FileSaveOut:
    engine = _get_engine(request)
    return engine.save_editor_file(
        project_id=project_id,
        path=payload.path,
        content=payload.content,
        expected_sha256=payload.expected_sha256,
    )


@router.get("/projects/{project_id}/files/search", response_model=list[SearchMatchOut])
def search_project_files(
    project_id: str,
    q: str = Query(..., min_length=1, max_length=200),
    regex: bool = Query(default=False),
    limit: int = Query(default=100, ge=1, le=200),
    session: Session = Depends(get_db),
) -> list[SearchMatchOut]:
    root = _get_project_root(session, project_id)
    matches = search_files(root, q, is_regex=regex, limit=limit)
    return [
        SearchMatchOut(
            relative_path=m.relative_path,
            line_number=m.line_number,
            line_text=m.line_text,
        )
        for m in matches
    ]


@router.post(
    "/projects/{project_id}/patches/propose",
    response_model=ApprovalExecutionOut,
    status_code=status.HTTP_201_CREATED,
)
def propose_patch(
    project_id: str,
    payload: PatchProposeRequest,
    request: Request,
) -> ApprovalExecutionOut:
    engine = _get_engine(request)
    return engine.propose_patch(
        project_id=project_id,
        path=payload.path,
        change_type=payload.change_type,
        new_content=payload.new_content,
        expected_sha256=payload.expected_sha256,
        summary=payload.summary,
    )


@router.get("/projects/{project_id}/file-changes", response_model=list[FileChangeOut])
def list_file_changes(
    project_id: str,
    request: Request,
    limit: int = Query(default=50, ge=1, le=200),
    session: Session = Depends(get_db),
) -> list[FileChangeOut]:
    _get_project_root(session, project_id)
    engine = _get_engine(request)
    rows = list(
        session.execute(
            select(FileChange)
            .where(FileChange.project_id == project_id)
            .order_by(FileChange.created_at.desc())
            .limit(limit)
        ).scalars()
    )
    return [engine.serialize_file_change(r) for r in rows]


@router.get("/projects/{project_id}/git/status", response_model=GitStatusOut)
async def git_status(
    project_id: str,
    session: Session = Depends(get_db),
) -> GitStatusOut:
    root = _get_project_root(session, project_id)
    res = await get_git_status(root)
    return GitStatusOut(
        is_git_repo=res.is_git_repo,
        branch=res.branch,
        is_clean=res.is_clean,
        changed_files=[GitChangedFileOut(status=f.status, path=f.path) for f in res.changed_files],
    )


@router.get("/projects/{project_id}/git/diff", response_model=GitDiffOut)
async def git_diff(
    project_id: str,
    path: str | None = Query(default=None),
    session: Session = Depends(get_db),
) -> GitDiffOut:
    root = _get_project_root(session, project_id)
    diff = await get_git_diff(root, path)
    return GitDiffOut(diff=diff)


@router.post(
    "/projects/{project_id}/git/checkpoint/propose",
    response_model=ApprovalExecutionOut,
    status_code=status.HTTP_201_CREATED,
)
async def propose_git_checkpoint(
    project_id: str,
    payload: GitCheckpointProposeRequest,
    request: Request,
) -> ApprovalExecutionOut:
    engine = _get_engine(request)
    return await engine.propose_git_checkpoint(project_id=project_id, message=payload.message)


@router.post(
    "/projects/{project_id}/terminal/propose",
    response_model=ApprovalExecutionOut,
    status_code=status.HTTP_201_CREATED,
)
def propose_terminal_command(
    project_id: str,
    payload: TerminalProposeRequest,
    request: Request,
) -> ApprovalExecutionOut:
    engine = _get_engine(request)
    return engine.propose_terminal_command(
        project_id=project_id,
        command=payload.command,
        timeout_sec=payload.timeout_sec,
    )


@router.get("/projects/{project_id}/tests/detect", response_model=list[DetectedTestRunnerOut])
def detect_tests(
    project_id: str,
    session: Session = Depends(get_db),
) -> list[DetectedTestRunnerOut]:
    root = _get_project_root(session, project_id)
    return [
        DetectedTestRunnerOut(
            id=r.id,
            framework=r.framework,
            label=r.label,
            command=r.command,
            cwd_rel=r.cwd_rel,
        )
        for r in detect_test_runners(root)
    ]


@router.post("/projects/{project_id}/tests/run", response_model=TestRunOut)
async def run_tests(
    project_id: str,
    payload: TestRunRequest,
    request: Request,
) -> TestRunOut:
    engine = _get_engine(request)
    return await engine.run_test_suite(
        project_id=project_id,
        runner_id=payload.runner_id,
        timeout_sec=payload.timeout_sec,
    )


@router.get("/approvals", response_model=list[ToolApprovalOut])
def list_approvals(
    request: Request,
    project_id: str | None = Query(default=None),
    approval_status: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=200),
    session: Session = Depends(get_db),
) -> list[ToolApprovalOut]:
    engine = _get_engine(request)
    stmt = select(ToolApproval)
    if project_id is not None:
        stmt = stmt.where(ToolApproval.project_id == project_id)
    if approval_status is not None:
        stmt = stmt.where(ToolApproval.status == approval_status)
    rows = list(
        session.execute(stmt.order_by(ToolApproval.created_at.desc()).limit(limit)).scalars()
    )
    return [engine.serialize_approval(r) for r in rows]


@router.post("/approvals/{approval_id}/approve", response_model=ApprovalExecutionOut)
async def approve_tool_action(
    approval_id: str,
    request: Request,
    payload: ApprovalDecisionRequest | None = None,
) -> ApprovalExecutionOut:
    engine = _get_engine(request)
    return await engine.approve(approval_id, note=payload.note if payload else None)


@router.post("/approvals/{approval_id}/reject", response_model=ApprovalExecutionOut)
def reject_tool_action(
    approval_id: str,
    request: Request,
    payload: ApprovalDecisionRequest | None = None,
) -> ApprovalExecutionOut:
    engine = _get_engine(request)
    return engine.reject(approval_id, note=payload.note if payload else None)


@router.get("/tools/calls", response_model=list[ToolCallOut])
def list_tool_calls(
    request: Request,
    project_id: str | None = Query(default=None),
    call_status: str | None = Query(default=None, alias="status"),
    limit: int = Query(default=50, ge=1, le=200),
    session: Session = Depends(get_db),
) -> list[ToolCallOut]:
    engine = _get_engine(request)
    stmt = select(ToolCall)
    if project_id is not None:
        stmt = stmt.where(ToolCall.project_id == project_id)
    if call_status is not None:
        stmt = stmt.where(ToolCall.status == call_status)
    rows = list(session.execute(stmt.order_by(ToolCall.created_at.desc()).limit(limit)).scalars())
    return [engine.serialize_tool_call(r) for r in rows]


@router.post("/tools/calls/{tool_call_id}/cancel", response_model=ToolCallOut)
async def cancel_tool_call(tool_call_id: str, request: Request) -> ToolCallOut:
    engine = _get_engine(request)
    return await engine.cancel_tool_call(tool_call_id)

@router.post("/projects/{project_id}/git/push/propose", status_code=201)
async def propose_push(project_id: str, destination: str, request: Request, session: Session = Depends(get_db)):
    from app.tools.git_service import push_target

    root = _get_project_root(session, project_id)
    target = await push_target(root, destination)
    return _get_engine(request).propose_external(
        project_id, "git_push", target, "Git push: " + destination,
        f"{root}\n{target['commit']} → {target['url']}\n{target['ref']}\n"
        "Riwayat commit akan dibagikan ke tujuan ini. Tanpa force push.",
    )
