from typing import Any, Literal

from pydantic import BaseModel, Field


class TreeNodeOut(BaseModel):
    name: str
    relative_path: str
    kind: Literal["dir", "file"]
    size_bytes: int | None = None
    children: list["TreeNodeOut"] | None = None


class FileContentOut(BaseModel):
    relative_path: str
    content: str
    sha256: str
    size_bytes: int
    modified_at: str


class FileSaveRequest(BaseModel):
    path: str = Field(..., min_length=1, max_length=1024)
    content: str = Field(..., max_length=512 * 1024)
    expected_sha256: str | None = None


class FileSaveOut(BaseModel):
    relative_path: str
    sha256: str
    bytes_written: int
    change_type: str
    file_change_id: str


class SearchMatchOut(BaseModel):
    relative_path: str
    line_number: int
    line_text: str


class PatchProposeRequest(BaseModel):
    path: str = Field(..., min_length=1, max_length=1024)
    change_type: Literal["create", "modify", "delete"] = "modify"
    new_content: str | None = Field(default=None, max_length=512 * 1024)
    expected_sha256: str | None = None
    summary: str | None = Field(default=None, max_length=240)


class TerminalProposeRequest(BaseModel):
    command: str = Field(..., min_length=1, max_length=2000)
    timeout_sec: int = Field(default=60, ge=1, le=300)


class GitCheckpointProposeRequest(BaseModel):
    message: str = Field(..., min_length=1, max_length=200)


class GitChangedFileOut(BaseModel):
    status: str
    path: str


class GitStatusOut(BaseModel):
    is_git_repo: bool
    branch: str | None
    is_clean: bool
    changed_files: list[GitChangedFileOut]


class GitDiffOut(BaseModel):
    diff: str


class DetectedTestRunnerOut(BaseModel):
    id: str
    framework: str
    label: str
    command: str
    cwd_rel: str


class TestRunRequest(BaseModel):
    runner_id: str = Field(..., min_length=1, max_length=120)
    timeout_sec: int = Field(default=120, ge=5, le=300)


class TestRunOut(BaseModel):
    tool_call_id: str
    runner_id: str
    command: str
    status: Literal["passed", "failed", "cancelled"]
    exit_code: int | None
    duration_ms: int
    stdout: str
    stderr: str
    truncated: bool


class ToolCallOut(BaseModel):
    id: str
    project_id: str | None
    workflow_id: str | None
    task_id: str | None
    agent_run_id: str | None
    agent_id: str | None
    tool_name: str
    status: str
    input: dict[str, Any]
    output: dict[str, Any] | None = None
    error: str | None = None
    exit_code: int | None
    duration_ms: int | None
    started_at: str | None
    finished_at: str | None
    created_at: str
    updated_at: str


class ToolApprovalOut(BaseModel):
    id: str
    tool_call_id: str
    project_id: str | None
    action_type: str
    summary: str
    preview_text: str
    risk_level: str
    status: str
    decision_note: str | None
    decided_at: str | None
    created_at: str


class ApprovalDecisionRequest(BaseModel):
    note: str | None = Field(default=None, max_length=500)


class ApprovalExecutionOut(BaseModel):
    approval: ToolApprovalOut
    tool_call: ToolCallOut


class FileChangeOut(BaseModel):
    id: str
    project_id: str
    tool_call_id: str | None
    relative_path: str
    change_type: str
    source: str
    diff_text: str
    before_sha256: str | None
    after_sha256: str | None
    bytes_written: int
    created_at: str
