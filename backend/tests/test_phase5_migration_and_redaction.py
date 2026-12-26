from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import inspect

from app.core.logging import redact_secrets
from app.database.session import DatabaseManager
from app.models.project import Project
from app.models.tool import FileChange, ToolApproval, ToolCall
from app.models.workspace import Workspace


def _alembic_cfg(db_path: Path) -> Config:
    backend_root = Path(__file__).resolve().parents[1]
    cfg = Config(str(backend_root / "alembic.ini"))
    cfg.set_main_option("script_location", str(backend_root / "migrations"))
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_path.as_posix()}")
    return cfg


def test_phase5_migration_upgrade_downgrade_and_fks(tmp_path: Path) -> None:
    db_path = tmp_path / "phase5.db"
    cfg = _alembic_cfg(db_path)

    command.upgrade(cfg, "head")
    db = DatabaseManager(db_path)
    try:
        tables = set(inspect(db.engine).get_table_names())
        assert {"tool_calls", "tool_approvals", "file_changes"}.issubset(tables)

        with db.session() as session:
            ws = Workspace(name="Default")
            session.add(ws)
            session.flush()
            proj = Project(workspace_id=ws.id, name="Demo", root_path=str(tmp_path))
            session.add(proj)
            session.flush()

            tc = ToolCall(project_id=proj.id, tool_name="file_write", status="waiting_approval")
            session.add(tc)
            session.flush()
            ap = ToolApproval(
                tool_call_id=tc.id,
                project_id=proj.id,
                action_type="file_write",
                summary="Write app.py",
                preview_text="+print('hi')",
            )
            fc = FileChange(
                project_id=proj.id,
                tool_call_id=tc.id,
                relative_path="app.py",
                change_type="create",
                diff_text="+print('hi')",
                bytes_written=11,
            )
            session.add_all([ap, fc])
            session.commit()
            tc_id, ap_id, fc_id = tc.id, ap.id, fc.id

        # Deleting tool_call cascades approval and sets file_change.tool_call_id to NULL
        with db.session() as session:
            tc_row = session.get(ToolCall, tc_id)
            assert tc_row is not None
            session.delete(tc_row)
            session.commit()

        with db.session() as session:
            assert session.get(ToolApproval, ap_id) is None
            fc_row = session.get(FileChange, fc_id)
            assert fc_row is not None and fc_row.tool_call_id is None
    finally:
        db.dispose()

    command.downgrade(cfg, "0003_phase_4_orchestration")
    db2 = DatabaseManager(db_path)
    try:
        tables_after = set(inspect(db2.engine).get_table_names())
        assert "tool_calls" not in tables_after
        assert "tool_approvals" not in tables_after
        assert "file_changes" not in tables_after
    finally:
        db2.dispose()

    command.upgrade(cfg, "head")


def test_redact_secrets_covers_bearer_openai_github_and_google_keys() -> None:
    raw = (
        "token=Bearer eyJhbGciOiJIUzI1NiJ9 "
        "openai=sk-proj1234567890abcdef "
        "gh=ghp_1234567890abcdefghij "
        "g=AIzaSyA1234567890abcdef "
        "secret_key=mysecretvalue"
    )
    redacted = redact_secrets(raw)
    assert "eyJhbGciOiJIUzI1NiJ9" not in redacted
    assert "sk-proj1234567890abcdef" not in redacted
    assert "ghp_1234567890abcdefghij" not in redacted
    assert "AIzaSyA1234567890abcdef" not in redacted
    assert "mysecretvalue" not in redacted
    assert redacted.count("[REDACTED]") >= 5
