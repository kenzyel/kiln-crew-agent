"""Phase 5 coding workspace: tool_calls, tool_approvals, and file_changes.

Revision ID: 0004_phase_5_coding_workspace
Revises: 0003_phase_4_orchestration
Create Date: 2026-12-19 20:50:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0004_phase_5_coding_workspace"
down_revision: str | None = "0003_phase_4_orchestration"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "tool_calls",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column(
            "project_id",
            sa.String(),
            sa.ForeignKey("projects.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "workflow_id",
            sa.String(),
            sa.ForeignKey("workflows.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "task_id",
            sa.String(),
            sa.ForeignKey("tasks.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "agent_run_id",
            sa.String(),
            sa.ForeignKey("agent_runs.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "agent_id",
            sa.String(),
            sa.ForeignKey("agents.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("tool_name", sa.String(), nullable=False),
        sa.Column("status", sa.String(), nullable=False, server_default="waiting_approval"),
        sa.Column("input_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("output_json", sa.Text(), nullable=True),
        sa.Column("error_json", sa.Text(), nullable=True),
        sa.Column("exit_code", sa.Integer(), nullable=True),
        sa.Column("duration_ms", sa.Integer(), nullable=True),
        sa.Column("started_at", sa.String(), nullable=True),
        sa.Column("finished_at", sa.String(), nullable=True),
        sa.Column("created_at", sa.String(), nullable=False),
        sa.Column("updated_at", sa.String(), nullable=False),
    )
    op.create_index("ix_tool_calls_project_created", "tool_calls", ["project_id", "created_at"])
    op.create_index("ix_tool_calls_status", "tool_calls", ["status"])

    op.create_table(
        "tool_approvals",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column(
            "tool_call_id",
            sa.String(),
            sa.ForeignKey("tool_calls.id", ondelete="CASCADE"),
            nullable=False,
            unique=True,
        ),
        sa.Column(
            "project_id",
            sa.String(),
            sa.ForeignKey("projects.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("action_type", sa.String(), nullable=False),
        sa.Column("summary", sa.String(), nullable=False),
        sa.Column("preview_text", sa.Text(), nullable=False, server_default=""),
        sa.Column("risk_level", sa.String(), nullable=False, server_default="medium"),
        sa.Column("status", sa.String(), nullable=False, server_default="pending"),
        sa.Column("decision_note", sa.Text(), nullable=True),
        sa.Column("decided_at", sa.String(), nullable=True),
        sa.Column("created_at", sa.String(), nullable=False),
    )
    op.create_index(
        "ix_tool_approvals_project_status", "tool_approvals", ["project_id", "status"]
    )
    op.create_index(
        "ix_tool_approvals_status_created", "tool_approvals", ["status", "created_at"]
    )

    op.create_table(
        "file_changes",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column(
            "project_id",
            sa.String(),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "tool_call_id",
            sa.String(),
            sa.ForeignKey("tool_calls.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("relative_path", sa.String(), nullable=False),
        sa.Column("change_type", sa.String(), nullable=False),
        sa.Column("source", sa.String(), nullable=False, server_default="approval"),
        sa.Column("diff_text", sa.Text(), nullable=False, server_default=""),
        sa.Column("before_sha256", sa.String(), nullable=True),
        sa.Column("after_sha256", sa.String(), nullable=True),
        sa.Column("bytes_written", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.String(), nullable=False),
    )
    op.create_index(
        "ix_file_changes_project_created", "file_changes", ["project_id", "created_at"]
    )


def downgrade() -> None:
    op.drop_index("ix_file_changes_project_created", table_name="file_changes")
    op.drop_table("file_changes")

    op.drop_index("ix_tool_approvals_status_created", table_name="tool_approvals")
    op.drop_index("ix_tool_approvals_project_status", table_name="tool_approvals")
    op.drop_table("tool_approvals")

    op.drop_index("ix_tool_calls_status", table_name="tool_calls")
    op.drop_index("ix_tool_calls_project_created", table_name="tool_calls")
    op.drop_table("tool_calls")
