"""Phase 4 orchestration: workflows, tasks, dependencies, mentions, agent_messages, checkpoints.

Revision ID: 0003_phase_4_orchestration
Revises: 0002_phase_3_agents
Create Date: 2026-12-19 20:15:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003_phase_4_orchestration"
down_revision: str | None = "0002_phase_3_agents"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "workflows",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column(
            "project_id",
            sa.String(),
            sa.ForeignKey("projects.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "conversation_id",
            sa.String(),
            sa.ForeignKey("conversations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "trigger_message_id",
            sa.String(),
            sa.ForeignKey("messages.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "manager_agent_id",
            sa.String(),
            sa.ForeignKey("agents.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "mode", sa.String(), nullable=False, server_default="manager_orchestrated"
        ),
        sa.Column("title", sa.String(), nullable=False),
        sa.Column("goal", sa.Text(), nullable=False),
        sa.Column("status", sa.String(), nullable=False, server_default="planning"),
        sa.Column("plan_json", sa.Text(), nullable=True),
        sa.Column(
            "final_report_message_id",
            sa.String(),
            sa.ForeignKey("messages.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("max_steps", sa.Integer(), nullable=False, server_default="12"),
        sa.Column("current_step", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("error_json", sa.Text(), nullable=True),
        sa.Column("started_at", sa.String(), nullable=True),
        sa.Column("finished_at", sa.String(), nullable=True),
        sa.Column("created_at", sa.String(), nullable=False),
        sa.Column("updated_at", sa.String(), nullable=False),
    )
    op.create_index("ix_workflows_project_created", "workflows", ["project_id", "created_at"])
    op.create_index("ix_workflows_conv_created", "workflows", ["conversation_id", "created_at"])
    op.create_index("ix_workflows_status", "workflows", ["status"])

    op.create_table(
        "tasks",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column(
            "workflow_id",
            sa.String(),
            sa.ForeignKey("workflows.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "project_id",
            sa.String(),
            sa.ForeignKey("projects.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("task_key", sa.String(), nullable=False),
        sa.Column("title", sa.String(), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("acceptance_criteria_json", sa.Text(), nullable=False, server_default="[]"),
        sa.Column(
            "assigned_agent_id",
            sa.String(),
            sa.ForeignKey("agents.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("status", sa.String(), nullable=False, server_default="draft"),
        sa.Column("priority", sa.Integer(), nullable=False, server_default="100"),
        sa.Column("input_context_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("output_summary", sa.Text(), nullable=True),
        sa.Column(
            "output_message_id",
            sa.String(),
            sa.ForeignKey("messages.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("output_artifact_json", sa.Text(), nullable=True),
        sa.Column("retry_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("retry_limit", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("timeout_sec", sa.Integer(), nullable=False, server_default="120"),
        sa.Column("error_json", sa.Text(), nullable=True),
        sa.Column("started_at", sa.String(), nullable=True),
        sa.Column("finished_at", sa.String(), nullable=True),
        sa.Column("created_at", sa.String(), nullable=False),
        sa.Column("updated_at", sa.String(), nullable=False),
        sa.UniqueConstraint("workflow_id", "task_key", name="uq_tasks_workflow_key"),
    )
    op.create_index("ix_tasks_workflow_status", "tasks", ["workflow_id", "status"])
    op.create_index("ix_tasks_project_status", "tasks", ["project_id", "status"])

    op.create_table(
        "task_dependencies",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column(
            "workflow_id",
            sa.String(),
            sa.ForeignKey("workflows.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "task_id",
            sa.String(),
            sa.ForeignKey("tasks.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "depends_on_task_id",
            sa.String(),
            sa.ForeignKey("tasks.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("created_at", sa.String(), nullable=False),
        sa.UniqueConstraint("task_id", "depends_on_task_id", name="uq_task_dep_pair"),
    )
    op.create_index("ix_task_deps_workflow", "task_dependencies", ["workflow_id"])

    op.create_table(
        "message_mentions",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column(
            "message_id",
            sa.String(),
            sa.ForeignKey("messages.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("mention_text", sa.String(), nullable=False),
        sa.Column("mention_type", sa.String(), nullable=False),
        sa.Column(
            "target_agent_id",
            sa.String(),
            sa.ForeignKey("agents.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("created_at", sa.String(), nullable=False),
    )
    op.create_index("ix_message_mentions_message", "message_mentions", ["message_id"])

    op.create_table(
        "workflow_checkpoints",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column(
            "workflow_id",
            sa.String(),
            sa.ForeignKey("workflows.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("step_number", sa.Integer(), nullable=False),
        sa.Column("node_name", sa.String(), nullable=False),
        sa.Column("state_json", sa.Text(), nullable=False),
        sa.Column("created_at", sa.String(), nullable=False),
    )
    op.create_index(
        "ix_workflow_checkpoints_wf_step",
        "workflow_checkpoints",
        ["workflow_id", "step_number"],
    )

    op.execute(sa.text("PRAGMA foreign_keys=OFF"))
    try:
        with op.batch_alter_table("agent_runs", recreate="always") as batch_op:
            batch_op.create_foreign_key(
                "fk_agent_runs_task_id",
                "tasks",
                ["task_id"],
                ["id"],
                ondelete="SET NULL",
            )
            batch_op.create_index("ix_agent_runs_task_id", ["task_id"])
    finally:
        op.execute(sa.text("PRAGMA foreign_keys=ON"))

    op.create_table(
        "agent_messages",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column(
            "workflow_id",
            sa.String(),
            sa.ForeignKey("workflows.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "conversation_id",
            sa.String(),
            sa.ForeignKey("conversations.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "task_id",
            sa.String(),
            sa.ForeignKey("tasks.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "sender_agent_id",
            sa.String(),
            sa.ForeignKey("agents.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "sender_run_id",
            sa.String(),
            sa.ForeignKey("agent_runs.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "recipient_agent_id",
            sa.String(),
            sa.ForeignKey("agents.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("recipient_type", sa.String(), nullable=False, server_default="group"),
        sa.Column("message_type", sa.String(), nullable=False),
        sa.Column("payload_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("created_at", sa.String(), nullable=False),
    )
    op.create_index(
        "ix_agent_messages_workflow_created",
        "agent_messages",
        ["workflow_id", "created_at"],
    )


def downgrade() -> None:
    op.drop_index("ix_agent_messages_workflow_created", table_name="agent_messages")
    op.drop_table("agent_messages")

    op.execute(sa.text("PRAGMA foreign_keys=OFF"))
    try:
        with op.batch_alter_table("agent_runs", recreate="always") as batch_op:
            batch_op.drop_index("ix_agent_runs_task_id")
            batch_op.drop_constraint("fk_agent_runs_task_id", type_="foreignkey")
    finally:
        op.execute(sa.text("PRAGMA foreign_keys=ON"))

    op.drop_index("ix_workflow_checkpoints_wf_step", table_name="workflow_checkpoints")
    op.drop_table("workflow_checkpoints")

    op.drop_index("ix_message_mentions_message", table_name="message_mentions")
    op.drop_table("message_mentions")

    op.drop_index("ix_task_deps_workflow", table_name="task_dependencies")
    op.drop_table("task_dependencies")

    op.drop_index("ix_tasks_project_status", table_name="tasks")
    op.drop_index("ix_tasks_workflow_status", table_name="tasks")
    op.drop_table("tasks")

    op.drop_index("ix_workflows_status", table_name="workflows")
    op.drop_index("ix_workflows_conv_created", table_name="workflows")
    op.drop_index("ix_workflows_project_created", table_name="workflows")
    op.drop_table("workflows")
