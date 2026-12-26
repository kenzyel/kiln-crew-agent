import asyncio
import json
import uuid
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.core.logging import redact_secrets
from app.database.base import utc_now_iso
from app.database.session import DatabaseManager
from app.models.project import Project
from app.models.tool import FileChange, ToolApproval, ToolCall
from app.schemas.workspace_tools import (
    ApprovalExecutionOut,
    FileChangeOut,
    FileSaveOut,
    TestRunOut,
    ToolApprovalOut,
    ToolCallOut,
)
from app.tools.diff_service import build_patch_preview, make_unified_diff
from app.tools.fs_service import (
    atomic_write_text_file,
    delete_project_file,
    read_text_file,
)
from app.tools.git_service import create_git_checkpoint, get_git_status
from app.tools.terminal_service import (
    execute_argv,
    kill_process_tree,
    parse_and_validate_command,
)
from app.tools.test_runner import find_runner_by_id


class ToolExecutionEngine:
    def __init__(self, db: DatabaseManager) -> None:
        self.db = db
        self._cancel_events: dict[str, asyncio.Event] = {}
        self._active_procs: dict[str, asyncio.subprocess.Process] = {}

    def _safe_json(self, raw: str | None) -> Any:
        if not raw:
            return None
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            return None

    def serialize_tool_call(self, row: ToolCall) -> ToolCallOut:
        err_obj = self._safe_json(row.error_json)
        err_msg = err_obj.get("message") if isinstance(err_obj, dict) else None
        return ToolCallOut(
            id=row.id,
            project_id=row.project_id,
            workflow_id=row.workflow_id,
            task_id=row.task_id,
            agent_run_id=row.agent_run_id,
            agent_id=row.agent_id,
            tool_name=row.tool_name,
            status=row.status,
            input=self._safe_json(row.input_json) or {},
            output=self._safe_json(row.output_json),
            error=err_msg,
            exit_code=row.exit_code,
            duration_ms=row.duration_ms,
            started_at=row.started_at,
            finished_at=row.finished_at,
            created_at=row.created_at,
            updated_at=row.updated_at,
        )

    def serialize_approval(self, row: ToolApproval) -> ToolApprovalOut:
        return ToolApprovalOut(
            id=row.id,
            tool_call_id=row.tool_call_id,
            project_id=row.project_id,
            action_type=row.action_type,
            summary=row.summary,
            preview_text=row.preview_text,
            risk_level=row.risk_level,
            status=row.status,
            decision_note=row.decision_note,
            decided_at=row.decided_at,
            created_at=row.created_at,
        )

    def serialize_file_change(self, row: FileChange) -> FileChangeOut:
        return FileChangeOut(
            id=row.id,
            project_id=row.project_id,
            tool_call_id=row.tool_call_id,
            relative_path=row.relative_path,
            change_type=row.change_type,
            source=row.source,
            diff_text=row.diff_text,
            before_sha256=row.before_sha256,
            after_sha256=row.after_sha256,
            bytes_written=row.bytes_written,
            created_at=row.created_at,
        )

    def _get_project(self, session: Session, project_id: str) -> Project:
        proj = session.get(Project, project_id)
        if proj is None:
            raise AppError("NOT_FOUND", f"Project {project_id} not found.", 404)
        if not proj.read_enabled:
            raise AppError("PROJECT_BLOCKED", "Aktifkan akses di Ringkasan proyek.", 403)
        return proj

    def save_editor_file(
        self,
        *,
        project_id: str,
        path: str,
        content: str,
        expected_sha256: str | None,
    ) -> FileSaveOut:
        with self.db.session() as session:
            proj = self._get_project(session, project_id)
            root_path = proj.root_path

        before_text = ""
        try:
            existing = read_text_file(root_path, path)
            before_text = existing.content
        except AppError as exc:
            if exc.code != "NOT_FOUND":
                raise
            before_text = ""

        rel_posix, before_sha, after_sha, nbytes, change_type = atomic_write_text_file(
            root_path, path, content, expected_sha256=expected_sha256
        )
        diff_text = make_unified_diff(
            rel_posix, before_text, content, is_create=change_type == "create"
        )
        now = utc_now_iso()
        fc_id = str(uuid.uuid4())
        with self.db.session() as session:
            session.add(
                FileChange(
                    id=fc_id,
                    project_id=project_id,
                    tool_call_id=None,
                    relative_path=rel_posix,
                    change_type=change_type,
                    source="editor",
                    diff_text=diff_text,
                    before_sha256=before_sha,
                    after_sha256=after_sha,
                    bytes_written=nbytes,
                    created_at=now,
                )
            )
            session.commit()

        return FileSaveOut(
            relative_path=rel_posix,
            sha256=after_sha,
            bytes_written=nbytes,
            change_type=change_type,
            file_change_id=fc_id,
        )

    def propose_patch(
        self,
        *,
        project_id: str,
        path: str,
        change_type: str,
        new_content: str | None,
        expected_sha256: str | None,
        summary: str | None,
    ) -> ApprovalExecutionOut:
        with self.db.session() as session:
            proj = self._get_project(session, project_id)
            root_path = proj.root_path

        preview = build_patch_preview(
            root_path,
            path,
            change_type=change_type,
            new_content=new_content,
            expected_sha256=expected_sha256,
        )
        action_type = "file_delete" if preview.change_type == "delete" else "file_write"
        risk_level = "high" if action_type == "file_delete" else "medium"
        default_summary = f"{preview.change_type.capitalize()} {preview.relative_path}"
        now = utc_now_iso()

        with self.db.session() as session:
            tc = ToolCall(
                id=str(uuid.uuid4()),
                project_id=project_id,
                tool_name=action_type,
                status="waiting_approval",
                input_json=json.dumps(
                    {
                        "path": preview.relative_path,
                        "change_type": preview.change_type,
                        "new_content": new_content,
                        "expected_sha256": preview.before_sha256,
                        "diff_text": preview.diff_text,
                    }
                ),
                created_at=now,
                updated_at=now,
            )
            session.add(tc)
            session.flush()
            ap = ToolApproval(
                id=str(uuid.uuid4()),
                tool_call_id=tc.id,
                project_id=project_id,
                action_type=action_type,
                summary=(summary or default_summary)[:240],
                preview_text=preview.diff_text
                or f"({preview.change_type} {preview.relative_path})",
                risk_level=risk_level,
                status="pending",
                created_at=now,
            )
            session.add(ap)
            session.commit()
            return ApprovalExecutionOut(
                approval=self.serialize_approval(ap),
                tool_call=self.serialize_tool_call(tc),
            )

    def propose_terminal_command(
        self,
        *,
        project_id: str,
        command: str,
        timeout_sec: int = 60,
    ) -> ApprovalExecutionOut:
        with self.db.session() as session:
            self._get_project(session, project_id)

        argv = parse_and_validate_command(command)
        now = utc_now_iso()
        with self.db.session() as session:
            tc = ToolCall(
                id=str(uuid.uuid4()),
                project_id=project_id,
                tool_name="terminal_exec",
                status="waiting_approval",
                input_json=json.dumps(
                    {
                        "command": command.strip(),
                        "argv": argv,
                        "timeout_sec": timeout_sec,
                    }
                ),
                created_at=now,
                updated_at=now,
            )
            session.add(tc)
            session.flush()
            ap = ToolApproval(
                id=str(uuid.uuid4()),
                tool_call_id=tc.id,
                project_id=project_id,
                action_type="terminal_exec",
                summary=f"Run terminal command: {argv[0]}",
                preview_text=command.strip(),
                risk_level="high",
                status="pending",
                created_at=now,
            )
            session.add(ap)
            session.commit()
            return ApprovalExecutionOut(
                approval=self.serialize_approval(ap),
                tool_call=self.serialize_tool_call(tc),
            )

    def propose_external(self, project_id: str, tool: str, payload: dict, summary: str, preview: str):
        now = utc_now_iso()
        with self.db.session() as session:
            self._get_project(session, project_id)
            tc = ToolCall(id=str(uuid.uuid4()), project_id=project_id, tool_name=tool,
                          status="waiting_approval", input_json=json.dumps(payload),
                          created_at=now, updated_at=now)
            session.add(tc)
            session.flush()
            ap = ToolApproval(id=str(uuid.uuid4()), tool_call_id=tc.id, project_id=project_id,
                              action_type=tool, summary=summary[:160], preview_text=preview,
                              risk_level="high", status="pending", created_at=now)
            session.add(ap)
            session.commit()
            return ApprovalExecutionOut(approval=self.serialize_approval(ap), tool_call=self.serialize_tool_call(tc))

    async def propose_git_checkpoint(
        self,
        *,
        project_id: str,
        message: str,
    ) -> ApprovalExecutionOut:
        with self.db.session() as session:
            proj = self._get_project(session, project_id)
            root_path = proj.root_path

        git_status = await get_git_status(root_path)
        if not git_status.is_git_repo:
            raise AppError("GIT_NOT_REPO", "Project directory is not a Git repository.", 422)
        if git_status.is_clean:
            raise AppError(
                "NOTHING_TO_COMMIT",
                "Working tree is clean. Nothing to checkpoint.",
                409,
            )

        files_preview = "\n".join(f"{f.status} {f.path}" for f in git_status.changed_files[:40])
        now = utc_now_iso()
        with self.db.session() as session:
            tc = ToolCall(
                id=str(uuid.uuid4()),
                project_id=project_id,
                tool_name="git_checkpoint",
                status="waiting_approval",
                input_json=json.dumps({"message": message.strip()}),
                created_at=now,
                updated_at=now,
            )
            session.add(tc)
            session.flush()
            ap = ToolApproval(
                id=str(uuid.uuid4()),
                tool_call_id=tc.id,
                project_id=project_id,
                action_type="git_checkpoint",
                summary=f"Git checkpoint: {message.strip()[:120]}",
                preview_text=f"Commit: kiln-checkpoint: {message.strip()}\n\n{files_preview}",
                risk_level="low",
                status="pending",
                created_at=now,
            )
            session.add(ap)
            session.commit()
            return ApprovalExecutionOut(
                approval=self.serialize_approval(ap),
                tool_call=self.serialize_tool_call(tc),
            )

    async def approve(
        self,
        approval_id: str,
        *,
        note: str | None = None,
    ) -> ApprovalExecutionOut:
        now = utc_now_iso()
        # Atomic UPDATE FIRST (no prior SELECT) to prevent SQLite WAL BUSY_SNAPSHOT
        with self.db.session() as session:
            res = session.execute(
                update(ToolApproval)
                .where(ToolApproval.id == approval_id, ToolApproval.status == "pending")
                .values(status="approved", decision_note=note, decided_at=now)
            )
            if res.rowcount != 1:
                existing = session.get(ToolApproval, approval_id)
                if existing is None:
                    raise AppError("NOT_FOUND", f"Approval {approval_id} not found.", 404)
                raise AppError(
                    "APPROVAL_ALREADY_DECIDED",
                    f"Approval {approval_id} was already decided.",
                    409,
                )
            ap = session.get(ToolApproval, approval_id)
            if ap is None:
                raise AppError("NOT_FOUND", f"Approval {approval_id} not found.", 404)
            tc = session.get(ToolCall, ap.tool_call_id)
            if tc is None:
                raise AppError("NOT_FOUND", "Associated tool call not found.", 404)
            proj = self._get_project(session, tc.project_id or "")
            root_path = proj.root_path
            tc.status = "running"
            tc.started_at = now
            tc.updated_at = now
            tc_id = tc.id
            tc_tool_name = tc.tool_name
            tc_project_id = proj.id
            tc_input = self._safe_json(tc.input_json) or {}
            session.commit()

        # Execute outside DB transaction so long subprocesses never hold SQLite locks
        try:
            if tc_tool_name == "file_write":
                rel_posix, before_sha, after_sha, nbytes, change_type = atomic_write_text_file(
                    root_path,
                    str(tc_input.get("path") or ""),
                    str(tc_input.get("new_content") or ""),
                    expected_sha256=tc_input.get("expected_sha256"),
                )
                diff_text = str(tc_input.get("diff_text") or "")
                now_done = utc_now_iso()
                with self.db.session() as session:
                    session.add(
                        FileChange(
                            id=str(uuid.uuid4()),
                            project_id=tc_project_id,
                            tool_call_id=tc_id,
                            relative_path=rel_posix,
                            change_type=change_type,
                            source="approval",
                            diff_text=diff_text,
                            before_sha256=before_sha,
                            after_sha256=after_sha,
                            bytes_written=nbytes,
                            created_at=now_done,
                        )
                    )
                    tc_row = session.get(ToolCall, tc_id)
                    if tc_row is not None:
                        tc_row.status = "completed"
                        tc_row.output_json = json.dumps(
                            {
                                "relative_path": rel_posix,
                                "change_type": change_type,
                                "after_sha256": after_sha,
                                "bytes_written": nbytes,
                            }
                        )
                        tc_row.finished_at = now_done
                        tc_row.updated_at = now_done
                    session.commit()

            elif tc_tool_name == "file_delete":
                rel_posix, before_sha = delete_project_file(
                    root_path,
                    str(tc_input.get("path") or ""),
                    expected_sha256=tc_input.get("expected_sha256"),
                )
                now_done = utc_now_iso()
                with self.db.session() as session:
                    session.add(
                        FileChange(
                            id=str(uuid.uuid4()),
                            project_id=tc_project_id,
                            tool_call_id=tc_id,
                            relative_path=rel_posix,
                            change_type="delete",
                            source="approval",
                            diff_text=str(tc_input.get("diff_text") or ""),
                            before_sha256=before_sha,
                            after_sha256=None,
                            bytes_written=0,
                            created_at=now_done,
                        )
                    )
                    tc_row = session.get(ToolCall, tc_id)
                    if tc_row is not None:
                        tc_row.status = "completed"
                        tc_row.output_json = json.dumps(
                            {"relative_path": rel_posix, "change_type": "delete"}
                        )
                        tc_row.finished_at = now_done
                        tc_row.updated_at = now_done
                    session.commit()

            elif tc_tool_name in ("git_push", "mcp_call"):
                if tc_tool_name == "git_push":
                    from app.tools.git_service import push_approved
                    await push_approved(root_path, tc_input)
                    result = {"commit": tc_input["commit"], "destination": tc_input["destination"]}
                else:
                    from app.api.v1.integrations import execute_approved
                    result = await execute_approved(self.db, tc_project_id, tc_input)
                with self.db.session() as session:
                    row = session.get(ToolCall, tc_id)
                    row.status = "completed"
                    row.output_json = json.dumps(result)
                    row.finished_at = row.updated_at = utc_now_iso()
                    session.commit()
            elif tc_tool_name == "git_checkpoint":
                cp = await create_git_checkpoint(
                    root_path, str(tc_input.get("message") or "checkpoint")
                )
                now_done = utc_now_iso()
                with self.db.session() as session:
                    tc_row = session.get(ToolCall, tc_id)
                    if tc_row is not None:
                        tc_row.status = "completed"
                        tc_row.exit_code = 0
                        tc_row.output_json = json.dumps(
                            {
                                "commit_hash": cp.commit_hash,
                                "message": cp.message,
                                "summary": cp.summary,
                            }
                        )
                        tc_row.finished_at = now_done
                        tc_row.updated_at = now_done
                    session.commit()

            elif tc_tool_name == "terminal_exec":
                argv = list(tc_input.get("argv") or [])
                timeout_sec = int(tc_input.get("timeout_sec") or 60)
                cancel_ev = asyncio.Event()
                self._cancel_events[tc_id] = cancel_ev
                try:
                    cmd_res = await execute_argv(
                        root_path=root_path,
                        argv=argv,
                        timeout_sec=timeout_sec,
                        cancel_event=cancel_ev,
                        on_spawned=lambda p: self._active_procs.__setitem__(tc_id, p),
                    )
                finally:
                    self._cancel_events.pop(tc_id, None)
                    self._active_procs.pop(tc_id, None)

                now_done = utc_now_iso()
                status = (
                    "cancelled"
                    if cmd_res.cancelled
                    else (
                        "completed"
                        if cmd_res.exit_code == 0 and not cmd_res.timed_out
                        else "failed"
                    )
                )
                with self.db.session() as session:
                    tc_row = session.get(ToolCall, tc_id)
                    if tc_row is not None:
                        if tc_row.status == "running":
                            tc_row.status = status
                        tc_row.exit_code = cmd_res.exit_code
                        tc_row.duration_ms = cmd_res.duration_ms
                        tc_row.output_json = json.dumps(
                            {
                                "stdout": cmd_res.stdout,
                                "stderr": cmd_res.stderr,
                                "timed_out": cmd_res.timed_out,
                                "cancelled": cmd_res.cancelled,
                                "truncated": cmd_res.truncated,
                            }
                        )
                        if cmd_res.timed_out:
                            tc_row.error_json = json.dumps(
                                {"message": f"Command timed out after {timeout_sec}s."}
                            )
                        tc_row.finished_at = now_done
                        tc_row.updated_at = now_done
                    session.commit()

        except AppError as exc:
            now_err = utc_now_iso()
            with self.db.session() as session:
                tc_row = session.get(ToolCall, tc_id)
                if tc_row is not None:
                    tc_row.status = "failed"
                    tc_row.error_json = json.dumps(
                        {"code": exc.code, "message": redact_secrets(exc.message)}
                    )
                    tc_row.finished_at = now_err
                    tc_row.updated_at = now_err
                    session.commit()
            raise
        except Exception as exc:
            now_err = utc_now_iso()
            safe_err = redact_secrets(str(exc) or "Tool execution failed.")
            with self.db.session() as session:
                tc_row = session.get(ToolCall, tc_id)
                if tc_row is not None:
                    tc_row.status = "failed"
                    tc_row.error_json = json.dumps({"message": safe_err})
                    tc_row.finished_at = now_err
                    tc_row.updated_at = now_err
                    session.commit()
            raise AppError("TOOL_EXECUTION_ERROR", safe_err, 500) from exc

        with self.db.session() as session:
            ap_final = session.get(ToolApproval, approval_id)
            tc_final = session.get(ToolCall, tc_id)
            assert ap_final is not None and tc_final is not None
            return ApprovalExecutionOut(
                approval=self.serialize_approval(ap_final),
                tool_call=self.serialize_tool_call(tc_final),
            )

    def reject(self, approval_id: str, *, note: str | None = None) -> ApprovalExecutionOut:
        now = utc_now_iso()
        with self.db.session() as session:
            res = session.execute(
                update(ToolApproval)
                .where(ToolApproval.id == approval_id, ToolApproval.status == "pending")
                .values(status="rejected", decision_note=note, decided_at=now)
            )
            if res.rowcount != 1:
                existing = session.get(ToolApproval, approval_id)
                if existing is None:
                    raise AppError("NOT_FOUND", f"Approval {approval_id} not found.", 404)
                raise AppError(
                    "APPROVAL_ALREADY_DECIDED",
                    f"Approval {approval_id} was already decided.",
                    409,
                )
            ap = session.get(ToolApproval, approval_id)
            if ap is None:
                raise AppError("NOT_FOUND", f"Approval {approval_id} not found.", 404)
            tc = session.get(ToolCall, ap.tool_call_id)
            if tc is not None:
                tc.status = "rejected"
                tc.finished_at = now
                tc.updated_at = now
            session.commit()
            session.refresh(ap)
            assert tc is not None
            session.refresh(tc)
            return ApprovalExecutionOut(
                approval=self.serialize_approval(ap),
                tool_call=self.serialize_tool_call(tc),
            )

    async def run_test_suite(
        self,
        *,
        project_id: str,
        runner_id: str,
        timeout_sec: int = 120,
    ) -> TestRunOut:
        with self.db.session() as session:
            proj = self._get_project(session, project_id)
            root_path = proj.root_path

        runner = find_runner_by_id(root_path, runner_id)
        if runner is None:
            raise AppError(
                "NOT_FOUND",
                f"Detected test runner '{runner_id}' was not found in this project.",
                404,
            )

        now = utc_now_iso()
        tc_id = str(uuid.uuid4())
        with self.db.session() as session:
            session.add(
                ToolCall(
                    id=tc_id,
                    project_id=project_id,
                    tool_name="test_run",
                    status="running",
                    input_json=json.dumps(
                        {
                            "runner_id": runner.id,
                            "command": runner.command,
                            "cwd_rel": runner.cwd_rel,
                        }
                    ),
                    started_at=now,
                    created_at=now,
                    updated_at=now,
                )
            )
            session.commit()

        cancel_ev = asyncio.Event()
        self._cancel_events[tc_id] = cancel_ev
        try:
            res = await execute_argv(
                root_path=root_path,
                argv=runner.argv,
                cwd_rel=runner.cwd_rel,
                timeout_sec=timeout_sec,
                cancel_event=cancel_ev,
                on_spawned=lambda p: self._active_procs.__setitem__(tc_id, p),
                allow_abs_exe=True,
            )
        finally:
            self._cancel_events.pop(tc_id, None)
            self._active_procs.pop(tc_id, None)

        honest_status: str = (
            "cancelled"
            if res.cancelled
            else ("passed" if res.exit_code == 0 and not res.timed_out else "failed")
        )
        tc_status = "completed" if honest_status == "passed" else honest_status
        now_end = utc_now_iso()
        with self.db.session() as session:
            tc_row = session.get(ToolCall, tc_id)
            if tc_row is not None:
                tc_row.status = tc_status
                tc_row.exit_code = res.exit_code
                tc_row.duration_ms = res.duration_ms
                tc_row.output_json = json.dumps(
                    {
                        "stdout": res.stdout,
                        "stderr": res.stderr,
                        "timed_out": res.timed_out,
                        "cancelled": res.cancelled,
                        "truncated": res.truncated,
                        "test_status": honest_status,
                    }
                )
                tc_row.finished_at = now_end
                tc_row.updated_at = now_end
                session.commit()

        return TestRunOut(
            tool_call_id=tc_id,
            runner_id=runner.id,
            command=runner.command,
            status=honest_status,  # type: ignore[arg-type]
            exit_code=res.exit_code,
            duration_ms=res.duration_ms,
            stdout=res.stdout,
            stderr=res.stderr,
            truncated=res.truncated,
        )

    async def cancel_tool_call(self, tool_call_id: str) -> ToolCallOut:
        ev = self._cancel_events.get(tool_call_id)
        if ev is not None:
            ev.set()
        proc = self._active_procs.get(tool_call_id)
        if proc is not None:
            await kill_process_tree(proc)

        with self.db.session() as session:
            tc = session.get(ToolCall, tool_call_id)
            if tc is None:
                raise AppError("NOT_FOUND", f"Tool call {tool_call_id} not found.", 404)
            if tc.status == "running":
                now = utc_now_iso()
                tc.status = "cancelled"
                tc.finished_at = now
                tc.updated_at = now
                session.commit()
            return self.serialize_tool_call(tc)

    def recover_interrupted_tool_calls(self) -> int:
        now = utc_now_iso()
        count = 0
        with self.db.session() as session:
            rows = list(
                session.execute(select(ToolCall).where(ToolCall.status == "running")).scalars()
            )
            for row in rows:
                row.status = "failed"
                row.error_json = json.dumps({"message": "Interrupted by backend restart."})
                row.finished_at = now
                row.updated_at = now
                count += 1
            if count:
                session.commit()
        return count

    async def shutdown(self) -> None:
        for ev in list(self._cancel_events.values()):
            ev.set()
        for proc in list(self._active_procs.values()):
            await kill_process_tree(proc)
