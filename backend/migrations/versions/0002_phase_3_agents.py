"""Phase 3 agents, model preferences, agent runs, and usage/conversation links.

Revision ID: 0002_phase_3_agents
Revises: 0001_phase_1_2_foundation
Create Date: 2026-12-19 19:45:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002_phase_3_agents"
down_revision: str | None = "0001_phase_1_2_foundation"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "agents",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("name", sa.String(), nullable=False, unique=True),
        sa.Column("display_name", sa.String(), nullable=False),
        sa.Column("category", sa.String(), nullable=False),
        sa.Column("role", sa.String(), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("avatar_key", sa.String(), nullable=False, server_default="AG"),
        sa.Column("system_prompt", sa.Text(), nullable=False),
        sa.Column("prompt_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("is_builtin", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("config_json", sa.Text(), nullable=False, server_default="{}"),
        sa.Column("created_at", sa.String(), nullable=False),
        sa.Column("updated_at", sa.String(), nullable=False),
    )
    op.create_index("ix_agents_name_unique", "agents", ["name"], unique=True)
    op.create_index("ix_agents_category_enabled", "agents", ["category", "enabled"])

    op.create_table(
        "agent_model_preferences",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column(
            "agent_id",
            sa.String(),
            sa.ForeignKey("agents.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("priority", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("provider", sa.String(), nullable=False, server_default="ollama"),
        sa.Column("model_name", sa.String(), nullable=True),
        sa.Column("created_at", sa.String(), nullable=False),
        sa.Column("updated_at", sa.String(), nullable=False),
    )
    op.create_index(
        "ix_agent_model_pref_agent_priority",
        "agent_model_preferences",
        ["agent_id", "priority"],
        unique=True,
    )

    op.create_table(
        "agent_runs",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column(
            "agent_id",
            sa.String(),
            sa.ForeignKey("agents.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "conversation_id",
            sa.String(),
            sa.ForeignKey("conversations.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column(
            "message_id",
            sa.String(),
            sa.ForeignKey("messages.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("task_id", sa.String(), nullable=True),
        sa.Column("run_type", sa.String(), nullable=False, server_default="chat"),
        sa.Column("status", sa.String(), nullable=False, server_default="queued"),
        sa.Column("model_provider", sa.String(), nullable=True),
        sa.Column("model_name", sa.String(), nullable=True),
        sa.Column("started_at", sa.String(), nullable=True),
        sa.Column("finished_at", sa.String(), nullable=True),
        sa.Column("error_json", sa.Text(), nullable=True),
        sa.Column("created_at", sa.String(), nullable=False),
    )
    op.create_index("ix_agent_runs_agent_created", "agent_runs", ["agent_id", "created_at"])
    op.create_index("ix_agent_runs_conv_created", "agent_runs", ["conversation_id", "created_at"])
    op.create_index("ix_agent_runs_status", "agent_runs", ["status"])

    with op.batch_alter_table("conversations") as batch_op:
        batch_op.add_column(sa.Column("default_agent_id", sa.String(), nullable=True))
        batch_op.create_foreign_key(
            "fk_conversations_default_agent_id",
            "agents",
            ["default_agent_id"],
            ["id"],
            ondelete="SET NULL",
        )

    with op.batch_alter_table("model_usage") as batch_op:
        batch_op.alter_column("conversation_id", existing_type=sa.String(), nullable=True)
        batch_op.add_column(sa.Column("agent_run_id", sa.String(), nullable=True))
        batch_op.create_foreign_key(
            "fk_model_usage_agent_run_id",
            "agent_runs",
            ["agent_run_id"],
            ["id"],
            ondelete="SET NULL",
        )
        batch_op.create_index("ix_model_usage_agent_run_id", ["agent_run_id"])


def downgrade() -> None:
    with op.batch_alter_table("model_usage") as batch_op:
        batch_op.drop_index("ix_model_usage_agent_run_id")
        batch_op.drop_constraint("fk_model_usage_agent_run_id", type_="foreignkey")
        batch_op.drop_column("agent_run_id")
        batch_op.alter_column("conversation_id", existing_type=sa.String(), nullable=False)

    with op.batch_alter_table("conversations") as batch_op:
        batch_op.drop_constraint("fk_conversations_default_agent_id", type_="foreignkey")
        batch_op.drop_column("default_agent_id")

    op.drop_index("ix_agent_runs_status", table_name="agent_runs")
    op.drop_index("ix_agent_runs_conv_created", table_name="agent_runs")
    op.drop_index("ix_agent_runs_agent_created", table_name="agent_runs")
    op.drop_table("agent_runs")

    op.drop_index("ix_agent_model_pref_agent_priority", table_name="agent_model_preferences")
    op.drop_table("agent_model_preferences")

    op.drop_index("ix_agents_category_enabled", table_name="agents")
    op.drop_index("ix_agents_name_unique", table_name="agents")
    op.drop_table("agents")
